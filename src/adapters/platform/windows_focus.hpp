#pragma once

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <string>

namespace asr::windows {

// Target a specific standard Unicode edit control. Never send keystrokes to the
// foreground window or copy dictated text to the global clipboard.
class FocusTarget {
    HWND edit = nullptr;
    DWORD thread = 0, process = 0;
    DWORD start = 0;
    LRESULT length = 0;

    static bool query(HWND handle, UINT message, DWORD_PTR& value) {
        return SendMessageTimeoutW(handle, message, 0, 0, SMTO_ABORTIFHUNG | SMTO_BLOCK,
                                   150, &value) != 0;
    }

public:
    static FocusTarget capture() {
        FocusTarget target;
        GUITHREADINFO info{};
        info.cbSize = sizeof(info);
        if (!GetGUIThreadInfo(0, &info) || !info.hwndFocus || info.hwndActive != GetForegroundWindow()) return {};
        HWND handle = info.hwndFocus;
        wchar_t name[64]{};
        if (!GetClassNameW(handle, name, 64) || lstrcmpiW(name, L"Edit") != 0 ||
            !IsWindowUnicode(handle) || !IsWindowEnabled(handle) || !IsWindowVisible(handle) ||
            (GetWindowLongPtrW(handle, GWL_STYLE) & (ES_PASSWORD | ES_READONLY | ES_NUMBER))) return {};
        target.thread = GetWindowThreadProcessId(handle, &target.process);
        if (!target.thread || target.process == GetCurrentProcessId()) return {};
        DWORD_PTR password = 0, selection = 0, length = 0;
        if (!query(handle, EM_GETPASSWORDCHAR, password) || password ||
            !query(handle, EM_GETSEL, selection) || selection == DWORD_PTR(-1) ||
            !query(handle, WM_GETTEXTLENGTH, length) || length > 65534 ||
            LOWORD(selection) != HIWORD(selection)) return {};
        target.edit = handle;
        target.start = LOWORD(selection);
        target.length = static_cast<LRESULT>(length);
        return target;
    }

    bool valid() const { return edit != nullptr; }

    bool unchanged() const {
        const auto current = capture();
        return edit && edit == current.edit && thread == current.thread && process == current.process &&
               start == current.start && length == current.length;
    }

    void insert(const std::wstring& text) const {
        DWORD_PTR limit = 0;
        if (text.empty() || !valid() || !query(edit, EM_GETLIMITTEXT, limit) ||
            text.size() + length > limit || !unchanged()) return;
        SendMessageTimeoutW(edit, EM_REPLACESEL, TRUE, reinterpret_cast<LPARAM>(text.c_str()),
                            SMTO_ABORTIFHUNG | SMTO_BLOCK, 500, nullptr);
    }
};

}  // namespace asr::windows
