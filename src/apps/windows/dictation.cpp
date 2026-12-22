#define NOMINMAX
#include <windows.h>
#include <shellapi.h>

#include "src/adapters/platform/windows_microphone.hpp"
#include "src/adapters/platform/windows_focus.hpp"
#include "src/adapters/recognition/zipformer/streaming.hpp"
#include "src/domains/models/model_manager.hpp"

#include <atomic>
#include <future>
#include <map>
#include <mutex>
#include <thread>

namespace {
constexpr UINT tray = WM_APP + 1, changed = WM_APP + 2, finished = WM_APP + 3;
constexpr int toggle = 1, exit_app = 2, focus_input = 3;
asr::windows::FocusTarget target;
bool insert_enabled = true, failed = false;
NOTIFYICONDATAW icon{};
HWND output, button;
std::unique_ptr<StreamingModel> model;
std::future<std::unique_ptr<StreamingModel>> loading;
std::thread worker;
std::atomic<bool> stopping{false};
bool recording = false, quitting = false;
std::mutex lock;
std::wstring preview;

std::wstring wide(const std::string& text) {
    if (text.empty()) return {};
    const int size = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text.data(), int(text.size()), nullptr, 0);
    if (!size) throw std::runtime_error("Invalid recognition result");
    std::wstring result(size, L' ');
    MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text.data(), int(text.size()), result.data(), size);
    return result;
}

void listen(HWND window) {
    try {
        std::map<uint64_t, LiveEvent> parts;
        const auto emit = [&](const LiveEvent& event) {
            std::lock_guard<std::mutex> guard(lock);
            auto& part = parts[event.utterance_id];
            if (event.revision <= part.revision) return;
            part = event;
            std::string text;
            for (const auto& [id, line] : parts) {
                if (line.text.empty()) continue;
                if (!text.empty() && !line.join_previous) text += ' ';
                text += line.text;
            }
            preview = wide(text);
            PostMessageW(window, changed, 0, 0);
        };
        LiveReviewQueue queue([](const auto&) { return LiveReviewResult{"", false, "streaming_final"}; }, emit);
        StreamingTranscriber stream(*model, queue, emit, PreviewLevel::Original, EndpointMode::ContinuousBilingual);
        asr::windows::Microphone microphone;
        microphone.capture(stopping, [&](const float* pcm, size_t count) { stream.push(pcm, count); });
        stream.finish();
        queue.finish();
    } catch (...) {
        std::lock_guard<std::mutex> guard(lock);
        failed = true;
        preview = L"听写中断，请检查麦克风权限、设备和系统负载。";
    }
    PostMessageW(window, finished, 0, 0);
}

void show_preview() {
    std::lock_guard<std::mutex> guard(lock);
    SetWindowTextW(output, preview.c_str());
    SendMessageW(output, EM_SETSEL, preview.size(), preview.size());
    SendMessageW(output, EM_SCROLLCARET, 0, 0);
}

void set_recording(HWND window, bool hotkey = false) {
    if (!model || quitting) return;
    if (recording) {
        if (!hotkey) target = {};
        stopping = true;
        EnableWindow(button, FALSE);
        return;
    }
    failed = false;
    target = hotkey && insert_enabled ? asr::windows::FocusTarget::capture() : asr::windows::FocusTarget{};
    if (target.valid() && !SetTimer(window, 2, 100, nullptr)) target = {};
    ShowWindow(window, SW_SHOWNOACTIVATE);
    SetWindowTextW(output, L"正在听…");
    SetWindowTextW(button, L"停止听写");
    stopping = false;
    preview.clear();
    recording = true;
    try { worker = std::thread(listen, window); }
    catch (...) {
        recording = false;
        KillTimer(window, 2);
        SetWindowTextW(button, L"开始听写");
        SetWindowTextW(output, L"无法启动听写线程。");
    }
}

LRESULT CALLBACK messages(HWND window, UINT msg, WPARAM w, LPARAM l) {
    switch (msg) {
    case WM_TIMER: {
        if (w == 2) {
            if (!target.unchanged()) {
                target = {};
                KillTimer(window, 2);
            }
            return 0;
        }
        if (w != 1 || !loading.valid() ||
            loading.wait_for(std::chrono::seconds(0)) != std::future_status::ready) return 0;
        KillTimer(window, 1);
        try { model = loading.get(); }
        catch (...) {
            MessageBoxW(window, L"请安装 Python 3 并运行 asr-tool models download x-asr，再重新启动。",
                        L"无法加载听写模型", MB_ICONERROR);
            DestroyWindow(window);
            return 0;
        }
        const bool registered = RegisterHotKey(window, toggle, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_SPACE);
        SetWindowTextW(output, registered ? L"按 Ctrl + Alt + 空格听写。标准输入框可直接写入，其他应用请从这里复制。" :
                                         L"快捷键被占用，请用下方按钮。");
        EnableWindow(button, TRUE);
        return 0;
    }
    case WM_COMMAND:
        if (LOWORD(w) == toggle) set_recording(window);
        else if (LOWORD(w) == focus_input) {
            insert_enabled = !insert_enabled;
            target = {};
        }
        else if (LOWORD(w) == exit_app) {
            quitting = true;
            if (recording) stopping = true;
            else DestroyWindow(window);
        }
        return 0;
    case WM_HOTKEY:
        if (w == toggle) set_recording(window, true);
        return 0;
    case tray:
        if (l == WM_LBUTTONUP) { ShowWindow(window, SW_SHOW); SetForegroundWindow(window); }
        if (l == WM_RBUTTONUP) {
            POINT point{};
            GetCursorPos(&point);
            const auto menu = CreatePopupMenu();
            AppendMenuW(menu, model ? MF_STRING : MF_GRAYED, toggle, recording ? L"停止听写" : L"开始听写");
            AppendMenuW(menu, MF_STRING | (insert_enabled ? MF_CHECKED : MF_UNCHECKED),
                        focus_input, L"快捷键听写后写入标准输入框");
            AppendMenuW(menu, MF_STRING, exit_app, L"退出并卸载模型");
            SetForegroundWindow(window);
            TrackPopupMenu(menu, TPM_RIGHTBUTTON, point.x, point.y, 0, window, nullptr);
            DestroyMenu(menu);
        }
        return 0;
    case changed: show_preview(); return 0;
    case finished:
        worker.join();
        KillTimer(window, 2);
        recording = false;
        if (!quitting && !failed) target.insert(preview);
        target = {};
        if (quitting) { DestroyWindow(window); return 0; }
        show_preview();
        SetWindowTextW(button, L"开始听写");
        EnableWindow(button, TRUE);
        return 0;
    case WM_CLOSE:
        target = {};
        if (recording) stopping = true;
        ShowWindow(window, SW_HIDE);
        return 0;
    case WM_DESTROY:
        stopping = true;
        UnregisterHotKey(window, toggle);
        Shell_NotifyIconW(NIM_DELETE, &icon);
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(window, msg, w, l);
}
}  // namespace

int WINAPI WinMain(HINSTANCE instance, HINSTANCE, LPSTR, int) {
    WNDCLASSW type{};
    type.hInstance = instance;
    type.lpszClassName = L"AsrToolDictation";
    type.lpfnWndProc = messages;
    type.hbrBackground = reinterpret_cast<HBRUSH>(COLOR_WINDOW + 1);
    type.hCursor = LoadCursorW(nullptr, MAKEINTRESOURCEW(32512));
    if (!RegisterClassW(&type)) return 1;
    const auto window = CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_TOPMOST, type.lpszClassName,
        L"语音听写 · X-ASR", WS_CAPTION | WS_SYSMENU, CW_USEDEFAULT, CW_USEDEFAULT, 400, 155,
        nullptr, nullptr, instance, nullptr);
    if (!window) return 1;
    output = CreateWindowExW(0, L"EDIT", L"正在准备本地模型…", WS_CHILD | WS_VISIBLE | WS_VSCROLL |
        ES_READONLY | ES_MULTILINE | ES_AUTOVSCROLL, 10, 8, 370, 70, window, nullptr, instance, nullptr);
    button = CreateWindowExW(0, L"BUTTON", L"开始听写", WS_CHILD | WS_VISIBLE | WS_DISABLED,
        10, 85, 100, 28, window, reinterpret_cast<HMENU>(toggle), instance, nullptr);
    if (!button || !output) return 1;
    ShowWindow(window, SW_SHOW);
    UpdateWindow(window);
    icon.cbSize = sizeof(icon);
    icon.hWnd = window;
    icon.uID = 1;
    icon.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP;
    icon.uCallbackMessage = tray;
    icon.hIcon = LoadIconW(nullptr, MAKEINTRESOURCEW(32516));
    lstrcpyW(icon.szTip, L"语音听写 · 右键退出");
    if (!Shell_NotifyIconW(NIM_ADD, &icon)) return 1;
    try {
        if (!SetTimer(window, 1, 100, nullptr)) throw std::runtime_error("No timer");
        loading = std::async(std::launch::async, [] {
            if (!prepare_profile("x-asr")) throw std::runtime_error("Missing model");
            const auto* path = _wgetenv(L"ASR_X_ASR_HOME");
            if (!path || !*path) throw std::runtime_error("Missing model directory");
            return std::make_unique<StreamingModel>(std::filesystem::path(path), "", StreamingModelKind::XAsr480);
        });
    } catch (...) {
        DestroyWindow(window);
        return 1;
    }
    MSG message{};
    while (GetMessageW(&message, nullptr, 0, 0) > 0) {
        TranslateMessage(&message);
        DispatchMessageW(&message);
    }
    stopping = true;
    if (worker.joinable()) worker.join();
    model.reset();
    return 0;
}
