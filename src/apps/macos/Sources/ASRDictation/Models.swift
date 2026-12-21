import AppKit

enum ModelResources {
    static let key: String? = {
        guard let file = Bundle.main.resourceURL?.appendingPathComponent("asr-resources/resource.key"),
              let value = try? String(contentsOf: file, encoding: .utf8),
              value.count == 64, value.allSatisfy(\.isHexDigit) else { return nil }
        return value
    }()

    static var bundled: Bool {
        #if arch(arm64)
        return key != nil
        #else
        return false
        #endif
    }

    static var view: URL {
        if let build = AppStorage.build {
            return build.appendingPathComponent("cache/views").appendingPathComponent(key ?? "unconfigured")
        }
        let configured = ProcessInfo.processInfo.environment["XDG_CACHE_HOME"] ?? ""
        let home = FileManager.default.homeDirectoryForCurrentUser
        let cache = configured.hasPrefix("/") ? URL(fileURLWithPath: configured) : home.appendingPathComponent(".cache")
        return cache.appendingPathComponent("asr-tool/views").appendingPathComponent(key ?? "unconfigured")
    }
}

@MainActor
final class ModelWindow: NSObject {
    private let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 540, height: 340),
                                  styleMask: [.titled, .closable], backing: .buffered, defer: false)
    private let chooser = NSPopUpButton()
    private let output = NSTextView()
    private let prepare = NSButton(title: "准备模型", target: nil, action: nil)
    private let refresh = NSButton(title: "刷新", target: nil, action: nil)
    private let profiles = ["transcription", "meeting", "dictation", "bilingual", "native-meeting", "english", "x-asr", "translation"]
    private var running: Process?

    override init() {
        super.init()
        window.title = "共享模型"
        window.isReleasedWhenClosed = false
        window.center()
        chooser.addItems(withTitles: ["文件转写", "中文会议", "实时听写", "双语听写", "Whisper 会议", "英文听写", "X-ASR", "双向翻译（命令行）"])
        prepare.target = self
        prepare.action = #selector(download)
        refresh.target = self
        refresh.action = #selector(status)
        let row = NSStackView(views: [chooser, prepare, refresh])
        let hint = NSTextField(wrappingLabelWithString: "首次使用自动下载缺失模型。各版本共享缓存，录音留在本机。")
        output.isEditable = false
        output.font = .monospacedSystemFont(ofSize: 12, weight: .regular)
        let scroll = NSScrollView()
        scroll.documentView = output
        scroll.hasVerticalScroller = true
        let stack = NSStackView(views: [hint, row, scroll])
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 14
        stack.frame = window.contentView!.bounds.insetBy(dx: 20, dy: 20)
        scroll.widthAnchor.constraint(equalToConstant: 500).isActive = true
        window.contentView?.addSubview(stack)
    }

    func show() {
        NSApp.activate(ignoringOtherApps: true)
        window.makeKeyAndOrderFront(nil)
        if running == nil { status() }
    }

    @objc private func status() { run(["status"]) }

    @objc private func download() {
        if let running {
            running.interrupt()
            return
        }
        run(["download", profiles[chooser.indexOfSelectedItem]])
    }

    private func run(_ arguments: [String]) {
        guard running == nil, let executable = Bundle.main.url(forAuxiliaryExecutable: "asr-tool") else { return }
        let child = Process()
        child.executableURL = executable
        child.arguments = ["models"] + arguments
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + (env["PATH"] ?? "")
        child.environment = env
        let pipe = Pipe()
        child.standardOutput = pipe
        child.standardError = pipe
        output.string = "正在检查模型…\n"
        do { try child.run() } catch { output.string = error.localizedDescription; return }
        running = child
        refresh.isEnabled = false
        prepare.title = "取消"
        DispatchQueue.global().async {
            while true {
                let data = pipe.fileHandleForReading.availableData
                if data.isEmpty { break }
                let message = String(decoding: data, as: UTF8.self)
                DispatchQueue.main.async { [weak self] in
                    guard let self else { return }
                    self.output.string = String((self.output.string + message).suffix(12000))
                    self.output.scrollToEndOfDocument(nil)
                }
            }
            child.waitUntilExit()
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                self.running = nil
                self.prepare.title = "准备模型"
                self.refresh.isEnabled = true
                self.output.string += child.terminationStatus == 0 ? "\n已完成" : "\n未完成，请检查网络或离线设置。"
            }
        }
    }
}
