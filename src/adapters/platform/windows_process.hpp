#pragma once

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <filesystem>
#include <memory>
#include <optional>
#include <stdexcept>
#include <system_error>
#include <vector>

namespace asr::windows {

struct Close {
    void operator()(HANDLE h) const { if (h != INVALID_HANDLE_VALUE) CloseHandle(h); }
};
using Handle = std::unique_ptr<void, Close>;

[[noreturn]] inline void fail(const char* operation) {
    throw std::system_error(GetLastError(), std::system_category(), operation);
}

inline std::wstring command_line(const std::vector<std::filesystem::path>& arguments) {
    std::wstring command;
    for (const auto& argument : arguments) {
        if (!command.empty()) command += L' ';
        command += L'"';
        size_t slashes = 0;
        for (wchar_t c : argument.native()) {
            if (c == L'\\') { ++slashes; continue; }
            command.append(slashes * (c == L'"' ? 2 : 1), L'\\');
            if (c == L'"') command += L'\\';
            command += c;
            slashes = 0;
        }
        command.append(slashes * 2, L'\\');
        command += L'"';
    }
    return command;
}

inline Handle stream(DWORD id, bool quiet = false) {
    HANDLE source = GetStdHandle(id);
    if (!quiet && source && source != INVALID_HANDLE_VALUE) {
        HANDLE copy = nullptr;
        if (!DuplicateHandle(GetCurrentProcess(), source, GetCurrentProcess(), &copy,
                             0, TRUE, DUPLICATE_SAME_ACCESS)) fail("Duplicate standard stream");
        return Handle(copy);
    }
    SECURITY_ATTRIBUTES security = {sizeof(security), nullptr, TRUE};
    Handle file(CreateFileW(L"NUL", id == STD_INPUT_HANDLE ? GENERIC_READ : GENERIC_WRITE,
                            FILE_SHARE_READ | FILE_SHARE_WRITE, &security, OPEN_EXISTING, 0, nullptr));
    if (file.get() == INVALID_HANDLE_VALUE) fail("Open null stream");
    return file;
}

// Start suspended so no grandchild (uv, Python, FFmpeg) can escape the job.
class Process {
    Handle job{CreateJobObjectW(nullptr, nullptr)};
    Handle process;
public:
    explicit Process(const std::vector<std::filesystem::path>& args, bool worker = false, bool quiet = false) {
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits{};
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if (!job || !SetInformationJobObject(job.get(), JobObjectExtendedLimitInformation,
                                             &limits, sizeof(limits))) fail("Configure child job");
        auto command = command_line(args);
        auto input = stream(STD_INPUT_HANDLE, worker || quiet);
        auto output = stream(worker ? STD_ERROR_HANDLE : STD_OUTPUT_HANDLE, quiet);
        auto error = stream(STD_ERROR_HANDLE, quiet);
        STARTUPINFOW startup{};
        startup.cb = sizeof(startup);
        startup.dwFlags = STARTF_USESTDHANDLES;
        startup.hStdInput = input.get();
        startup.hStdOutput = output.get();
        startup.hStdError = error.get();
        PROCESS_INFORMATION child{};
        if (!CreateProcessW(nullptr, command.data(), nullptr, nullptr, TRUE,
                            CREATE_SUSPENDED | (GetConsoleWindow() ? 0 : CREATE_NO_WINDOW),
                            nullptr, nullptr, &startup, &child)) fail("Start child process");
        process.reset(child.hProcess);
        Handle thread(child.hThread);
        if (!AssignProcessToJobObject(job.get(), process.get()) || ResumeThread(thread.get()) == DWORD(-1)) {
            const auto code = GetLastError();
            TerminateProcess(process.get(), 4);
            throw std::system_error(code, std::system_category(), "Start child job");
        }
    }

    std::optional<int> wait(DWORD timeout = INFINITE) const {
        DWORD status = 0;
        auto result = WaitForSingleObject(process.get(), timeout);
        if (result == WAIT_TIMEOUT) return {};
        if (result != WAIT_OBJECT_0 || !GetExitCodeProcess(process.get(), &status)) fail("Wait for child");
        return static_cast<int>(status);
    }

    void terminate() const {
        if (!TerminateJobObject(job.get(), 130)) fail("Cancel child job");
    }
};

}  // namespace asr::windows
