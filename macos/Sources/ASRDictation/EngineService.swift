import Foundation
import DictationCore

final class EngineService {
    var onEvent: ((ASREvent) -> Void)?
    var onFailure: ((String) -> Void)?
    private var process: Process?
    private var input: Pipe?
    private var generation = UUID()
    private let executable: URL?
    private(set) var ready = false
    var running: Bool { process?.isRunning == true }

    init(executable: URL? = nil) {
        self.executable = executable
    }

    func launch(terms: String, replay: String? = nil, realtime: Bool = false) {
        shutdown()
        let token = UUID()
        generation = token
        guard let executable = executable ?? Bundle.main.url(forAuxiliaryExecutable: "asr-engine") else {
            onFailure?("找不到本地识别引擎，请重新构建应用")
            return
        }
        let process = Process(), output = Pipe(), errors = Pipe(), input = Pipe()
        process.executableURL = executable
        process.arguments = ["-p", terms] + (replay.map { ["--replay", $0] } ?? [])
        if replay != nil, realtime { process.arguments?.append("--replay-realtime") }
        process.standardInput = input
        process.standardOutput = output
        process.standardError = errors
        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:"
            + (environment["PATH"] ?? "")
        process.environment = environment
        process.terminationHandler = { [weak self] process in
            DispatchQueue.main.async {
                guard let self, self.generation == token else { return }
                self.ready = false
                self.onFailure?("本地识别引擎已停止，请重新打开应用")
            }
        }
        do { try process.run() }
        catch { onFailure?("无法启动本地识别引擎"); return }
        self.process = process
        self.input = input
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            var pending = Data()
            while true {
                let data = output.fileHandleForReading.availableData
                if data.isEmpty { break }
                pending.append(data)
                while let newline = pending.firstIndex(of: 10) {
                    let line = Data(pending[..<newline])
                    pending.removeSubrange(...newline)
                    guard line.count <= 131_072, let event = try? JSONDecoder().decode(ASREvent.self, from: line) else { continue }
                    DispatchQueue.main.async {
                        guard let self, self.generation == token else { return }
                        if event.type == "ready" { self.ready = true }
                        if event.type == "run_start" { self.ready = false }
                        if event.type == "error" { self.shutdown(immediately: true) }
                        self.onEvent?(event)
                    }
                }
                if pending.count > 131_072 { pending.removeAll() }
            }
        }
        // Always drain stderr to prevent the helper blocking. Never persist audio/text logs.
        DispatchQueue.global(qos: .utility).async {
            while !errors.fileHandleForReading.availableData.isEmpty {}
        }
    }
    func start() { send("START") }
    func stop() { send("STOP") }
    private func send(_ command: String) {
        guard process?.isRunning == true else { return }
        try? input?.fileHandleForWriting.write(contentsOf: Data((command + "\n").utf8))
    }
    func shutdown(immediately: Bool = false) {
        generation = UUID()
        ready = false
        send("QUIT")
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
