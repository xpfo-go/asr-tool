import Foundation
import Darwin
import DictationCore

enum DictationMode {
    case whisper, bilingual, english, xAsr

    var usesQwen: Bool { self == .bilingual || self == .english }

    static func selected(_ arguments: [String]) -> Self {
        if arguments.contains("--x-asr") { return .xAsr }
        if arguments.contains("--english-dictation") { return .english }
        return arguments.contains("--qwen-review") ? .bilingual : .whisper
    }
}

// Validate the stream before the UI can treat a preview as a completed dictation.
// Track only IDs and versions, independently of user edits and text correction.
private struct DictationDelivery {
    private var active = false
    private var pending: [UInt64: UInt32] = [:]
    private var finalized: Set<UInt64> = []

    mutating func accept(_ event: ASREvent) -> Bool {
        switch event.type {
        case "ready", "run_start":
            guard !active else { return false }
            active = event.type == "run_start"
        case "provisional", "revision", "final":
            guard let id = event.utterance_id, let revision = event.revision else { return false }
            active = true
            // Match Transcript.receive: stale versions and updates after final are ignored.
            if !finalized.contains(id), revision > (pending[id] ?? 0) {
                if event.type == "final" {
                    pending.removeValue(forKey: id)
                    finalized.insert(id)
                } else {
                    pending[id] = revision
                }
            }
        case "run_end":
            guard active, pending.isEmpty, event.status == nil || event.status == "completed" else { return false }
            // Legacy helpers lack a count. New helpers number turns from one, including silence.
            if let count = event.utterance_count {
                guard UInt64(finalized.count) == count, finalized.allSatisfy({ $0 <= count }) else { return false }
            }
            self = DictationDelivery()
        default: break
        }
        return true
    }
}

final class EngineService {
    var onEvent: ((ASREvent) -> Void)?
    var onFailure: ((String) -> Void)?
    private var process: Process?
    private var input: Pipe?
    private var generation = UUID()
    private var pendingStart: UUID?
    private let startTimeout: TimeInterval
    private var drainingAfterStopFailure = false
    private static let controlFailure = "听写控制通道已断开，请重试"
    private let executable: URL?
    private(set) var ready = false
    var running: Bool { process?.isRunning == true }

    init(executable: URL? = nil, startTimeout: TimeInterval = 10) {
        self.executable = executable
        self.startTimeout = startTimeout
    }

    static var qwenReviewInstalled: Bool {
        if ModelResources.bundled { return true }
        let configured = ProcessInfo.processInfo.environment["ASR_QWEN_LIVE_HOME"] ?? ""
        guard configured.isEmpty || configured.hasPrefix("/") else { return false }
        let root = configured.isEmpty
            ? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/asr-tool/qwen-live")
            : URL(fileURLWithPath: configured)
        return FileManager.default.isExecutableFile(atPath: root.appendingPathComponent("venv/bin/python").path)
            && ["asr/qwen_live.py", "model/model.safetensors"].allSatisfy {
                FileManager.default.isReadableFile(atPath: root.appendingPathComponent($0).path)
            }
    }

    static var xAsrInstalled: Bool {
        if ModelResources.bundled { return true }
        let configured = ProcessInfo.processInfo.environment["ASR_X_ASR_HOME"] ?? ""
        guard configured.isEmpty || configured.hasPrefix("/") else { return false }
        let root = configured.isEmpty
            ? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/asr-tool/x-asr")
            : URL(fileURLWithPath: configured)
        return ["encoder.int8.onnx", "decoder.onnx", "joiner.int8.onnx", "tokens.txt"].allSatisfy {
            FileManager.default.isReadableFile(atPath: root.appendingPathComponent($0).path)
        }
    }

    func launch(terms: String, replay: String? = nil, realtime: Bool = false,
                mode: DictationMode = .whisper, boostQuiet: Bool = false, continuousSpeech: Bool = false,
                adaptive: Bool = false) {
        shutdown()
        let token = UUID()
        generation = token
        guard let executable = executable ?? Bundle.main.url(forAuxiliaryExecutable: "asr-engine") else {
            onFailure?("找不到本地识别引擎，请重新构建应用")
            return
        }
        let process = Process(), output = Pipe(), errors = Pipe(), input = Pipe()
        // The helper can close stdin between isRunning and a control write.
        // Turn SIGPIPE into a write error for this descriptor only.
        guard fcntl(input.fileHandleForWriting.fileDescriptor, F_SETNOSIGPIPE, 1) != -1 else {
            onFailure?("无法建立听写控制通道")
            return
        }
        process.executableURL = executable
        process.arguments = ["-p", mode == .xAsr ? "" : terms] + (replay.map { ["--replay", $0] } ?? [])
        if replay != nil, realtime { process.arguments?.append("--replay-realtime") }
        if adaptive && mode == .whisper && !boostQuiet { process.arguments?.append("--adaptive") }
        if mode.usesQwen { process.arguments?.append("--qwen-review") }
        if mode == .english { process.arguments?.append("--english-dictation") }
        if mode == .xAsr {
            process.arguments?.append("--x-asr")
            if CommandLine.arguments.contains("--sentence-endpoints") { process.arguments?.append("--sentence-endpoints") }
        }
        if mode == .bilingual && continuousSpeech { process.arguments?.append("--continuous-speech") }
        if boostQuiet { process.arguments?.append("--boost-quiet") }
        process.standardInput = input
        process.standardOutput = output
        process.standardError = errors
        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:"
            + (environment["PATH"] ?? "")
        process.environment = environment
        do { try process.run() }
        catch { onFailure?("无法启动本地识别引擎"); return }
        self.process = process
        self.input = input
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            var pending = Data()
            var delivery = DictationDelivery()
            // Post a failure on the same queue as valid events. A termination
            // handler can run before the last buffered transcript is delivered.
            let stopped = "本地识别引擎已停止，请重试听写"
            var problem = stopped
            if mode == .xAsr {
                problem = "请检查 X-ASR 模型，或关闭中英混说原稿听写后重试"
            } else if mode == .english {
                problem = "请检查英文流式模型和新版 Qwen 复核配置，或关闭“纯英文听写”后重试"
            } else if continuousSpeech && mode == .bilingual {
                problem = "连续听写引擎已停止，请检查双语模型或关闭“中文连续听写”后重试"
            }
            readLoop: while true {
                let data = output.fileHandleForReading.availableData
                if data.isEmpty { break }
                pending.append(data)
                while let newline = pending.firstIndex(of: 10) {
                    let line = Data(pending[..<newline])
                    pending.removeSubrange(...newline)
                    guard line.count <= 131_072, let event = try? JSONDecoder().decode(ASREvent.self, from: line),
                          Self.validEvent(event), delivery.accept(event) else {
                        problem = "听写数据异常，本次结果可能不完整"
                        break readLoop
                    }
                    // Once loaded, an unexpected exit is not evidence of a missing model.
                    if event.type == "ready" { problem = stopped }
                    DispatchQueue.main.async {
                        guard let self, self.generation == token else { return }
                        if self.drainingAfterStopFailure {
                            if ["provisional", "revision", "final"].contains(event.type) {
                                self.onEvent?(event)
                            }
                            return
                        }
                        if event.type == "ready" { self.ready = true }
                        if event.type == "run_start" {
                            self.pendingStart = nil
                            self.ready = false
                        }
                        if event.type == "error" { self.shutdown(immediately: true) }
                        self.onEvent?(event)
                    }
                }
                if pending.count > 131_072 {
                    problem = "听写数据异常，本次结果可能不完整"
                    break
                }
            }
            DispatchQueue.main.async { [weak self, problem] in
                guard let self, self.generation == token else { return }
                self.fail(self.drainingAfterStopFailure ? Self.controlFailure : problem)
            }
        }
        // Always drain stderr to prevent the helper blocking. Never persist audio/text logs.
        DispatchQueue.global(qos: .utility).async {
            while !errors.fileHandleForReading.availableData.isEmpty {}
        }
    }
    private static func validEvent(_ event: ASREvent) -> Bool {
        switch event.type {
        case "ready", "run_start", "capture_stopped", "run_end", "error": return true
        case "provisional", "revision", "final":
            guard let text = event.text, text.utf8.count <= 65_536 else { return false }
            return (event.utterance_id ?? 0) > 0 && (event.revision ?? 0) > 0
        default: return false
        }
    }
    private func fail(_ problem: String) {
        shutdown(immediately: true)
        onFailure?(problem)
    }
    func start() {
        guard send("START") else { fail(Self.controlFailure); return }
        // The helper is already ready. This deadline covers opening the input,
        // never the model download, warmup, or the length of a recording.
        let token = UUID()
        pendingStart = token
        ready = false
        DispatchQueue.main.asyncAfter(deadline: .now() + startTimeout) { [weak self] in
            guard let self, self.pendingStart == token else { return }
            self.fail("听写启动超时，请重试")
        }
    }
    // A false result requires the caller to suspend input writes immediately.
    // Keep the output reader alive until it has delivered any buffered text.
    func stop() -> Bool {
        guard !drainingAfterStopFailure else { return false }
        if send("STOP") { return true }
        pendingStart = nil
        drainingAfterStopFailure = true
        ready = false
        if process?.isRunning == true { process?.terminate() }
        let token = generation
        // Bound the wait if a descendant still holds the output pipe open.
        DispatchQueue.main.asyncAfter(deadline: .now() + 1) { [weak self] in
            guard let self, self.generation == token else { return }
            self.fail(Self.controlFailure)
        }
        return false
    }
    private func send(_ command: String) -> Bool {
        guard process?.isRunning == true, let input else { return false }
        do {
            try input.fileHandleForWriting.write(contentsOf: Data((command + "\n").utf8))
            return true
        } catch { return false }
    }
    func shutdown(immediately: Bool = false) {
        generation = UUID()
        pendingStart = nil
        ready = false
        drainingAfterStopFailure = false
        if !immediately { _ = send("QUIT") }
        try? input?.fileHandleForWriting.close()
        let old = process
        if immediately, old?.isRunning == true { old?.terminate() }
        DispatchQueue.global().asyncAfter(deadline: .now() + 3) {
            if old?.isRunning == true { old?.terminate() }
        }
        process = nil
        input = nil
    }
}
