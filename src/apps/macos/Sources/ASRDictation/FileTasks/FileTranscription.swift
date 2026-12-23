import CorrectionAdapters
import Foundation
import DictationCore

struct FileTaskProgress: Decodable {
    enum Phase: String, Decodable {
        case preparing
        case analyzingSpeakers = "analyzing_speakers"
        case transcribing
        case reviewing
        case checkingFacts = "checking_facts"
    }

    let phase: Phase
    let completed: Int
    let total: Int

    var message: String? {
        guard total > 0, completed >= 0, completed <= total else { return nil }
        switch phase {
        case .preparing:
            return "正在准备录音"
        case .analyzingSpeakers, .transcribing:
            let percent = Int((Double(completed) / Double(total) * 100).rounded(.down))
            let label = phase == .analyzingSpeakers ? "正在分析说话人" : "正在转写录音"
            return "\(label) \(percent)%"
        case .checkingFacts:
            return "正在核对数字、否定词和中英混说 \(completed)/\(total)"
        case .reviewing:
            return "正在复核录音 \(completed)/\(total)"
        }
    }
}

struct FileTaskFailure: LocalizedError {
    let code: String?

    var errorDescription: String? {
        switch code {
        case "ffmpeg_unavailable":
            return "缺少 FFmpeg，安装后重试"
        case "model_unavailable":
            return "缺少转写模型，请在菜单栏“模型管理…”中准备模型后重试"
        case "qwen_unavailable":
            return "本地 Qwen 未就绪，请检查 Qwen 模型和运行环境后重试"
        case "transcription_failed":
            return "录音转写失败，请检查文件后重试"
        case "multiple_audio_tracks":
            return "文件有多条音轨，请单独导出要转写的音轨后重试"
        case "unsupported_audio_timeline":
            return "无法核实音轨时间，请导出为 WAV 后重试"
        case "incomplete_audio":
            return "音轨未能完整解码，请检查录音是否完整及可用磁盘空间"
        case "result_storage_failed":
            return "稿件未保存，请检查可用磁盘空间和写入权限后从头重试"
        case "invalid_result_or_source_changed":
            return "原音有变化或稿件无效，请重试"
        case "worker_error", "interrupted":
            return "转写中断，请重新选取录音"
        default:
            return "转写失败，请检查录音与本地模型"
        }
    }
}

@MainActor
final class FileTranscription {
    enum DraftLanguage: String {
        case chinese = "zh"
        case automatic = "auto"
        case bilingual = "zh-en"
        case chineseMeeting

        var title: String {
            switch self {
            case .chinese: return "中文与混说"
            case .automatic: return "英文为主（自动识别语言）"
            case .bilingual: return "英文为主，复核漏掉的中文（较慢）"
            case .chineseMeeting: return "中文会议（区分说话人，试用）"
            }
        }

        static func availableModes(qwen: Bool, bilingual: Bool, meeting: Bool) -> [Self] {
            guard qwen else { return [] }
            var modes: [Self] = [.chinese, .automatic]
            if bilingual { modes.append(.bilingual) }
            if meeting { modes.append(.chineseMeeting) }
            return modes
        }

        var arguments: [String] {
            self == .chineseMeeting ? ["--qwen-meeting", "-l", "zh"] : ["--qwen", "-l", rawValue]
        }
    }
    private struct TaskStatus: Decodable {
        let id: String
        let previousID: String?
        let state: String
        let progress: FileTaskProgress?
        let errorCode: String?

        enum CodingKeys: String, CodingKey {
            case id, state, progress
            case previousID = "previous_id"
            case errorCode = "error_code"
        }
    }

    private var process: Process?
    private(set) var retryID: String?
    private var task: Task<Void, Never>?
    private let executable: URL?
    var progress: ((String) -> Void)?
    var completion: ((Result<Output, Error>) -> Void)?

    private let remote: RemoteEndpoint?

    init(executable: URL? = nil, remote: RemoteEndpoint? = nil) {
        self.remote = remote
        self.executable = executable
    }

    static var qwenRoot: URL {
        let configured = ProcessInfo.processInfo.environment["ASR_QWEN_HOME"] ?? ""
        return configured.isEmpty
            ? ModelResources.view.appendingPathComponent("qwen")
            : URL(fileURLWithPath: configured)
    }

    static var factReviewAvailable: Bool {
        if ModelResources.bundled { return true }
        return qwenAvailable && FileManager.default.isReadableFile(atPath: qwenRoot.appendingPathComponent("asr/fact_review.py").path)
    }

    static var bilingualAvailable: Bool {
        if ModelResources.bundled { return true }
        return qwenAvailable && FileManager.default.isReadableFile(atPath: qwenRoot.appendingPathComponent("asr/bilingual.py").path)
    }

    static var qwenMeetingAvailable: Bool {
        if ModelResources.bundled { return true }
        return qwenAvailable && ["asr/speaker_draft.py", "aligner/model.safetensors"].allSatisfy {
            FileManager.default.isReadableFile(atPath: qwenRoot.appendingPathComponent($0).path)
        }
    }

    static var qwenAvailable: Bool {
        if ModelResources.bundled { return true }
        let root = qwenRoot
        return FileManager.default.isExecutableFile(atPath: root.appendingPathComponent("venv/bin/python").path) &&
            ["asr/qwen_task.py", "model/model.safetensors"].allSatisfy {
                FileManager.default.isReadableFile(atPath: root.appendingPathComponent($0).path)
            }
    }

    func start(file: URL, terms: String, configuration: CorrectionConfiguration?, draftLanguage: DraftLanguage? = nil,
               checkFacts: Bool = false, retrying previousID: String? = nil) {
        retryID = nil
        task = Task { @MainActor in
            defer { self.process = nil }
            do {
                guard let binary = executable ?? Bundle.main.url(forAuxiliaryExecutable: "asr-tool") else {
                    throw ConfigurationError.unavailable
                }
                progress?(remote == nil ? "正在本地转写录音" : (previousID == nil ? "正在上传录音并等待服务器转写" : "正在服务器上重试"))
                var arguments = ["task", "run", file.path, "--progress"]
                if let previousID {
                    arguments = ["task", "retry", previousID, "--progress"]
                } else if let draftLanguage {
                    arguments += draftLanguage.arguments
                    if checkFacts { arguments.append("--check-facts") }
                }
                else if remote == nil {
                    // The dictation app's native import keeps its terms and correction workflow.
                    arguments.append("--whisper")
                    if !terms.isEmpty { arguments += ["-p", terms] }
                }
                let published = try await transcribe(binary, arguments: arguments, previousID: previousID)
                retryID = nil
                let data = try await readResult(binary, id: published.id)
                let document = try MeetingDocument(data: data)
                guard let sha256 = document.sourceSHA256 else { throw MeetingPlaybackError.audioUnavailable }
                let recording = MeetingRecording(url: file, sha256: sha256, audioStartMS: document.audioStartMS)
                // The task store resolves symbolic links. A user-selected alias
                // may now point elsewhere even if the original is unchanged.
                if previousID != nil || remote != nil { try await recording.verify() }
                var corrected = (document: document, fallback: document.correctionFallback)
                if previousID == nil, draftLanguage == nil, let configuration {
                    let client = CorrectionClient()
                    corrected = try await document.corrected(using: { paragraphs in
                        try await client.correctMeeting(paragraphs, terms: terms, configuration: configuration)
                    }, progress: { end in
                        self.progress?("正在轻度校对 \(end)/\(document.paragraphs.count) 段")
                    })
                }
                try Task.checkCancellation()
                var output = Output(file: nil, document: corrected.document, recording: recording,
                                    correctionFallback: corrected.fallback, textFile: nil,
                                    textExportFailed: false, taskID: published.id, rawDraft: draftLanguage == nil ? nil : data)
                try? output.export(to: AppStorage.automaticExportDirectory(executable: binary, audio: file))
                completion?(.success(output))
            } catch { completion?(.failure(error)) }
        }
    }

    private func transcribe(_ binary: URL, arguments: [String], previousID: String?) async throws -> TaskStatus {
        let pipe = Pipe()
        let reader = Task { @MainActor in
            let decoder = JSONDecoder()
            var first: TaskStatus?
            var last: TaskStatus?
            var malformed = false
            for try await line in pipe.fileHandleForReading.bytes.lines {
                // Keep the pipe draining even after a malformed event.
                guard !malformed, let status = try? decoder.decode(TaskStatus.self, from: Data(line.utf8)),
                      status.previousID == previousID, status.id != previousID,
                      first == nil || first?.id == status.id else {
                    malformed = true
                    self.retryID = nil
                    continue
                }
                if first == nil {
                    first = status
                    if status.state == "queued", status.id.range(of: "^[a-f0-9]{32}$", options: .regularExpression) != nil {
                        self.retryID = status.id
                    }
                }
                last = status
                if status.state == "running", self.task?.isCancelled == false, let message = status.progress?.message {
                    self.progress?(message)
                }
            }
            guard !malformed, let last else { throw CocoaError(.fileReadUnknown) }
            return last
        }
        defer {
            reader.cancel()
            try? pipe.fileHandleForWriting.close()
            try? pipe.fileHandleForReading.close()
        }
        let status = try await execute(binary, arguments: arguments, output: pipe)
        let final = try await reader.value
        try Task.checkCancellation()
        if status != 0, final.state == "failed" {
            throw FileTaskFailure(code: final.errorCode)
        }
        guard status == 0, final.state == "succeeded" else { throw CocoaError(.fileReadUnknown) }
        return final
    }

    private func readResult(_ binary: URL, id: String) async throws -> Data {
        // The store already holds the completed draft. Drain before waiting for
        // process exit so a long transcript cannot block on a full pipe.
        let pipe = Pipe()
        defer { try? pipe.fileHandleForWriting.close() }
        let reader = Task.detached { [handle = pipe.fileHandleForReading] in
            defer { try? handle.close() }
            return try handle.readToEnd()
        }
        let status = try await execute(binary, arguments: ["task", "result", id], output: pipe)
        guard status == 0, let data = try await reader.value else { throw CocoaError(.fileReadUnknown) }
        try Task.checkCancellation()
        return data
    }

    private func execute(_ binary: URL, arguments: [String], output: Pipe) async throws -> Int32 {
        try Task.checkCancellation()
        defer { process = nil }
        let child = Process()
        child.executableURL = binary
        child.arguments = arguments
        child.standardOutput = output
        child.standardError = FileHandle.nullDevice
        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + (environment["PATH"] ?? "")
        child.environment = RemoteEndpoint.environment(environment, for: remote)
        process = child
        let status: Int32 = try await withCheckedThrowingContinuation { continuation in
            child.terminationHandler = { continuation.resume(returning: $0.terminationStatus) }
            do { try child.run() } catch { continuation.resume(throwing: error) }
        }
        try Task.checkCancellation()
        if status == 130 { throw CancellationError() }
        return status
    }

    func cancel() { task?.cancel(); if process?.isRunning == true { process?.terminate() } }
}
