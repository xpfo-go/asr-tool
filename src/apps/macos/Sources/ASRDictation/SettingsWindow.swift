import AppKit
import AVFoundation
import ApplicationServices

final class SettingsWindow: NSObject, NSWindowDelegate {
    let window: NSWindow
    private let permissions = NSTextField(labelWithString: "")
    private let authorize = NSButton(title: "启用语音输入", target: nil, action: nil)
    private let engineStatus = NSTextField(wrappingLabelWithString: "正在准备本地识别…")
    private let download = NSButton(title: "联网准备模型…", target: nil, action: nil)
    private let defaults: AppPreferences
    var prepareModels: (() -> Void)?
    var closed: (() -> Void)?
    init(defaults: AppPreferences = AppStorage.preferences) {
        self.defaults = defaults
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 402, height: 148),
            styleMask: [.titled, .closable], backing: .buffered, defer: false)
        super.init()
        window.title = "听写权限与模型"
        window.isReleasedWhenClosed = false
        window.delegate = self
        let root = NSStackView()
        root.orientation = .vertical; root.alignment = .leading; root.spacing = 14
        root.translatesAutoresizingMaskIntoConstraints = false
        window.contentView!.addSubview(root)
        NSLayoutConstraint.activate([
            root.leadingAnchor.constraint(equalTo: window.contentView!.leadingAnchor, constant: 24),
            root.trailingAnchor.constraint(equalTo: window.contentView!.trailingAnchor, constant: -24),
            root.topAnchor.constraint(equalTo: window.contentView!.topAnchor, constant: 22),
            root.bottomAnchor.constraint(lessThanOrEqualTo: window.contentView!.bottomAnchor, constant: -22)])
        func add(_ view: NSView) { root.addArrangedSubview(view); view.widthAnchor.constraint(equalTo: root.widthAnchor).isActive = true }
        engineStatus.font = .systemFont(ofSize: 12)
        engineStatus.textColor = .secondaryLabelColor
        download.target = self
        download.action = #selector(confirmModelDownload)
        download.isEnabled = false
        download.setContentCompressionResistancePriority(.required, for: .horizontal)
        engineStatus.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        add(NSStackView(views: [engineStatus, NSView(), download]))
        authorize.target = self; authorize.action = #selector(requestAuthorization)
        add(NSStackView(views: [permissions, NSView(), authorize]))
        refresh()
    }
    func refresh() {
        let microphone = AVCaptureDevice.authorizationStatus(for: .audio) == .authorized
        let accessibility = AXIsProcessTrusted()
        authorize.isHidden = microphone && accessibility
        if microphone && accessibility { permissions.stringValue = "语音输入已启用" }
        else if microphone { permissions.stringValue = GlobalShortcut.authorized ? "输入框写入待授权" : "快捷键与输入框写入待授权" }
        else { permissions.stringValue = "语音输入待授权" }
    }
    func show() { refresh(); window.center(); window.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true) }
    func update(status: String, canPrepareModels: Bool = false) {
        engineStatus.stringValue = status
        download.isEnabled = canPrepareModels
    }
    @objc private func confirmModelDownload() {
        guard download.isEnabled, window.attachedSheet == nil else { return }
        let alert = NSAlert()
        alert.messageText = "联网准备听写和会议模型？"
        alert.informativeText = "从 Hugging Face 和 GitHub 下载缺失的模型，首次约 1.2 GB。已有模型会复用。不会上传录音或文字。Qwen 和 X-ASR 需单独配置。"
        alert.addButton(withTitle: "下载缺失模型")
        alert.addButton(withTitle: "取消")
        alert.beginSheetModal(for: window) { [weak self] response in
            guard response == .alertFirstButtonReturn, let self, self.download.isEnabled else { return }
            self.prepareModels?()
        }
    }
    func windowWillClose(_ notification: Notification) { closed?() }
    func requestInitialAuthorization() {
        guard !defaults.bool(forKey: "initialAuthorizationRequested") else { return }
        defaults.set(true, forKey: "initialAuthorizationRequested")
        requestAuthorization()
    }
    @objc private func requestAuthorization() {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .audio) { [weak self] allowed in
                DispatchQueue.main.async {
                    self?.refresh()
                    if allowed { self?.requestAX() }
                }
            }
        case .authorized: requestAX()
        default:
            NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone")!)
        }
    }
    private func requestAX() {
        guard !AXIsProcessTrusted() else { refresh(); return }
        NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")!)
    }
}
