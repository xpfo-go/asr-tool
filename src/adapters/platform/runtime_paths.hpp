#pragma once

#include <cstdint>
#include <filesystem>
#include <vector>
#if defined(__APPLE__)
#include <mach-o/dyld.h>
#elif defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace asr::runtime {

inline std::filesystem::path executable_path() {
    namespace fs = std::filesystem;
#if defined(__APPLE__)
    std::uint32_t length = 0;
    _NSGetExecutablePath(nullptr, &length);
    std::vector<char> buffer(length);
    if (_NSGetExecutablePath(buffer.data(), &length) != 0) return {};
    const auto bin = fs::canonical(buffer.data());
#elif defined(_WIN32)
    std::vector<wchar_t> buffer(32768);
    const auto length = GetModuleFileNameW(nullptr, buffer.data(), static_cast<DWORD>(buffer.size()));
    if (!length || length == buffer.size()) return {};
    const auto bin = fs::path(buffer.data());
#else
    const auto bin = fs::canonical("/proc/self/exe");
#endif
    return bin;
}

inline std::filesystem::path executable_directory() {
    return executable_path().parent_path();
}

inline std::filesystem::path model_resources() {
    namespace fs = std::filesystem;
    const auto bin = executable_directory();
    if (bin.empty()) return {};
#ifdef __APPLE__
    if (bin.filename() == "MacOS") return bin.parent_path() / "Resources/asr-resources";
#endif
    if (fs::is_directory(bin / "asr-resources")) return bin / "asr-resources";
    return bin.parent_path() / "asr-resources";
}

// Resolve from the executable, never from the caller's working directory.
// A copied CLI or app outside this checkout must use the installed profile.
inline std::filesystem::path development_root() {
    namespace fs = std::filesystem;
    for (auto dir = executable_directory(); dir.has_relative_path(); dir = dir.parent_path()) {
        if (dir.filename() == "build" && fs::is_regular_file(dir.parent_path() / "tools/dev"))
            return dir.parent_path();
    }
    return {};
}

}  // namespace asr::runtime
