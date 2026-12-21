import CorrectionAdapters
import AppKit
import AVFoundation
import ApplicationServices
import DictationCore

final class SettingsWindow: NSObject, NSWindowDelegate, NSTextFieldDelegate {
    let window: NSWindow
    private let correction = NSPopUpButton()
    private let model = NSTextField(string: "")
    private let modelRow = NSStackView()
    private let terms = NSTextField(wrappingLabelWithString: "")
    private let service = NSTextField(wrappingLabelWithString: "")
    private let testResult = NSTextField(wrappingLabelWithString: "")
    private let permissions = NSTextField(labelWithString: "")
    private let authorize = NSButton(title: "启用语音输入", target: nil, action: nil)
    private let menuBar = NSButton(checkboxWithTitle: "在菜单栏中显示", target: nil, action: nil)
    private let engineStatus = NSTextField(wrappingLabelWithString: "正在准备本地识别…")
    private let download = NSButton(title: "联网准备模型…", target: nil, action: nil)
    private let defaults: AppPreferences
    private var connectionCheck: Task<Void, Never>?
    var menuBarChanged: ((Bool) -> Void)?
    var prepareModels: (() -> Void)?
    var closed: (() -> Void)?
    init(defaults: AppPreferences = AppStorage.preferences) {
        self.defaults = defaults
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 540, height: 510),
            styleMask: [.titled, .closable], backing: .buffered, defer: false)
        super.init()
        window.title = "ASR 听写设置"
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
        let heading = NSTextField(labelWithString: "语音输入")
        heading.font = .systemFont(ofSize: 18, weight: .semibold)
        add(heading)
        let shortcut = NSTextField(labelWithString: "快捷键    右 Option")
        add(shortcut)
        engineStatus.font = .systemFont(ofSize: 12)
        engineStatus.textColor = .secondaryLabelColor
        download.target = self
        download.action = #selector(confirmModelDownload)
        download.isEnabled = false
        download.setContentCompressionResistancePriority(.required, for: .horizontal)
        engineStatus.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        add(NSStackView(views: [engineStatus, NSView(), download]))
        menuBar.state = (defaults.object(forKey: "showInMenuBar") as? Bool ?? true) ? .on : .off
        menuBar.target = self; menuBar.action = #selector(changeMenuBar)
        add(menuBar)
        authorize.target = self; authorize.action = #selector(requestAuthorization)
        add(NSStackView(views: [permissions, NSView(), authorize]))
        add(NSBox.separator())
        correction.addItems(withTitles: ["关闭", "本机 · Ollama", "联网 · Codex"])
        for (index, mode) in CorrectionMode.allCases.enumerated() {
            correction.item(at: index)?.representedObject = mode.rawValue
        }
        correction.selectItem(withTitle: correction.itemArray.first {
            ($0.representedObject as? String) == CorrectionMode.selected(in: defaults).rawValue
        }?.title ?? "关闭")
        correction.target = self
        correction.action = #selector(changeCorrectionMode)
        let test = NSButton(title: "测试纠错", target: self, action: #selector(testConnection))
        add(NSStackView(views: [NSTextField(labelWithString: "文字纠错"), correction, test]))
        service.font = .systemFont(ofSize: 12); service.textColor = .secondaryLabelColor
        add(service)
        model.stringValue = defaults.string(forKey: "correctionModel") ?? "gpt-5.6-luna"
        model.placeholderString = "gpt-5.6-luna"
        model.delegate = self
        modelRow.addArrangedSubview(NSTextField(labelWithString: "Codex 模型"))
        modelRow.addArrangedSubview(model)
        add(modelRow)
        testResult.font = .systemFont(ofSize: 12)
        add(testResult)
        add(NSBox.separator())
        add(NSTextField(labelWithString: "行业术语（可选）"))
        terms.isEditable = true; terms.isSelectable = true; terms.isBezeled = true; terms.drawsBackground = true
        terms.delegate = self
        terms.stringValue = defaults.string(forKey: "terminology") ?? ""
        terms.placeholderString = "项目名、专业词、中英文缩写"
        terms.maximumNumberOfLines = 3
        terms.heightAnchor.constraint(equalToConstant: 56).isActive = true
        add(terms)
        refresh()
    }
    func refresh() {
        let microphone = AVCaptureDevice.authorizationStatus(for: .audio) == .authorized
        let accessibility = AXIsProcessTrusted()
        authorize.isHidden = microphone && accessibility
        if microphone && accessibility { permissions.stringValue = "语音输入已启用" }
        else if microphone { permissions.stringValue = GlobalShortcut.authorized ? "输入框写入待授权" : "快捷键与输入框写入待授权" }
        else { permissions.stringValue = "语音输入待授权" }
        let mode = CorrectionMode.selected(in: defaults)
        modelRow.isHidden = mode != .codex
        switch mode {
        case .off: service.stringValue = "交付本地识别原稿"
        case .local:
            let localModel = defaults.string(forKey: "localCorrectionModel")
                .flatMap { $0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : $0 }
                ?? CorrectionConfiguration.localModel
            service.stringValue = "使用本机 Ollama 中的 \(localModel)"
        case .codex:
            if let config = try? mode.resolve(in: defaults), let host = config.endpoint.host {
                service.stringValue = "发送本次转写文字及术语到 \(host)"
            } else { service.stringValue = "未找到 Codex API 配置，将使用本地识别" }
        }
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
    func controlTextDidChange(_ notification: Notification) { save() }
    func controlTextDidEndEditing(_ notification: Notification) { save() }
    func windowWillClose(_ notification: Notification) {
        window.makeFirstResponder(nil)
        save()
        closed?()
    }
    @objc private func changeMenuBar() {
        let visible = menuBar.state == .on
        defaults.set(visible, forKey: "showInMenuBar")
        menuBarChanged?(visible)
    }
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
    @objc private func save() {
        let selectedModel = (model.currentEditor()?.string ?? model.stringValue).trimmingCharacters(in: .whitespacesAndNewlines)
        defaults.set(selectedModel.isEmpty ? "gpt-5.6-luna" : selectedModel, forKey: "correctionModel")
        defaults.set(terms.currentEditor()?.string ?? terms.stringValue, forKey: "terminology")
    }
    @objc private func changeCorrectionMode() {
        connectionCheck?.cancel()
        testResult.stringValue = ""
        defaults.set(correction.selectedItem?.representedObject as? String, forKey: "correctionMode")
        refresh()
    }
    @objc private func testConnection() {
        connectionCheck?.cancel()
        guard CorrectionMode.selected(in: defaults) != .off else {
            testResult.stringValue = "文字纠错已关闭"
            return
        }
        testResult.stringValue = "正在测试…"
        let defaults = self.defaults
        connectionCheck = Task { @MainActor [weak self] in
            do {
                guard let config = try CorrectionMode.selected(in: defaults).resolve(in: defaults) else { return }
                _ = try await CorrectionClient().correct(text: "明天下午三点开会。", context: [], terms: "", configuration: config)
                if !Task.isCancelled { self?.testResult.stringValue = "纠错可用" }
            } catch {
                if !Task.isCancelled { self?.testResult.stringValue = "纠错不可用，听写仍会保留原稿" }
            }
        }
    }
}

extension CorrectionMode {
    static func selected(in defaults: AppPreferences = AppStorage.preferences) -> Self {
        defaults.string(forKey: "correctionMode").flatMap(Self.init(rawValue:)) ?? .off
    }

    func resolve(in defaults: AppPreferences = AppStorage.preferences) throws -> CorrectionConfiguration? {
        try configuration(localModel: defaults.string(forKey: "localCorrectionModel")
            ?? CorrectionConfiguration.localModel) {
            try CodexConfiguration.load(model: defaults.string(forKey: "correctionModel") ?? "gpt-5.6-luna")
        }
    }
}

private extension NSBox {
    static func separator() -> NSBox { let box = NSBox(); box.boxType = .separator; return box }
}
