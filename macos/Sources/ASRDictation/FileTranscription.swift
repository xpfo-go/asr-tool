import Foundation
import DictationCore

struct FileTaskProgress: Decodable {
    enum Phase: String, Decodable {
        case transcribing
        case reviewing
    }

    let phase: Phase
    let completed: Int
    let total: Int

    var message: String? {
        guard total > 0, completed >= 0, completed <= total else { return nil }
        switch phase {
        case .transcribing:
            let percent = Int((Double(completed) / Double(total) * 100).rounded(.down))
            return "正在转写录音 \(percent)%"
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
            return "缺少转写模型，请重新打开应用"
        case "transcription_failed":
            return "录音转写失败，请检查文件后重试"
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
    private struct TaskStatus: Decodable {
        let id: String
        let state: String
        let progress: FileTaskProgress?
        let errorCode: String?

        enum CodingKeys: String, CodingKey {
            case id, state, progress
            case errorCode = "error_code"
        }
    }

    struct Output {
        var file: URL?
        let document: MeetingDocument
        let recording: MeetingRecording?
        let correctionFallback: Bool
        var textFile: URL?
        var textExportFailed: Bool
        let taskID: String?

        mutating func export(to directory: URL) throws {
            guard let recording else { throw MeetingPlaybackError.audioUnavailable }
            let name = recording.url.lastPathComponent
            let archive = try document.archiveData(recordingName: name, correctionFallback: correctionFallback)
            let destination = directory.appendingPathComponent(name)
            file = try MeetingExport.saveArchive(archive, beside: destination)
            textFile = try? MeetingExport.save(document.text, beside: destination)
            textExportFailed = textFile == nil
        }

        static func open(_ file: URL) throws -> Self {
            let document = try MeetingDocument(data: Data(contentsOf: file))
            let recording: MeetingRecording?
            if let name = document.recordingName, let sha256 = document.sourceSHA256 {
                let media = file.deletingLastPathComponent().appendingPathComponent(name)
                recording = MeetingRecording(url: media, sha256: sha256)
            } else {
                recording = nil
            }
            return Self(file: file, document: document, recording: recording,
                        correctionFallback: document.correctionFallback, textFile: nil,
                        textExportFailed: false, taskID: nil)
        }
    }

    private var process: Process?
    private var task: Task<Void, Never>?
    private let executable: URL?
    var progress: ((String) -> Void)?
    var completion: ((Result<Output, Error>) -> Void)?

    init(executable: URL? = nil) {
        self.executable = executable
    }

    func start(file: URL, terms: String, configuration: CorrectionConfiguration?) {
        task = Task { @MainActor in
            defer { self.process = nil }
            let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            do {
                try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
                defer { try? FileManager.default.removeItem(at: folder) }
                let source = folder.appendingPathComponent("meeting.json")
                guard let binary = executable ?? Bundle.main.url(forAuxiliaryExecutable: "asr-tool") else {
                    throw ConfigurationError.unavailable
                }
                progress?("正在本地转写录音")
                var arguments = ["task", "run", file.path, "--progress"]
                if !terms.isEmpty { arguments += ["-p", terms] }
                let published = try await transcribe(binary, arguments: arguments)
                guard FileManager.default.createFile(atPath: source.path, contents: nil) else {
                    throw CocoaError(.fileWriteUnknown)
                }
                let resultHandle = try FileHandle(forWritingTo: source)
                defer { try? resultHandle.close() }
                let status = try await execute(binary, arguments: ["task", "result", published.id], output: resultHandle)
                guard status == 0 else { throw CocoaError(.fileReadUnknown) }
                var document = try MeetingDocument(data: Data(contentsOf: source))
                guard let sha256 = document.sourceSHA256 else { throw MeetingPlaybackError.audioUnavailable }
                let recording = MeetingRecording(url: file, sha256: sha256)
                var networkFailed = false
                if let configuration {
                    var offset = 0
                    while offset < document.paragraphs.count {
                        try Task.checkCancellation()
                        var end = offset, characters = 0
                        while end < document.paragraphs.count && (end == offset || characters + document.paragraphs[end].text.count <= 4500) {
                            characters += document.paragraphs[end].text.count
                            end += 1
                        }
                        progress?("正在轻度校对 \(end)/\(document.paragraphs.count) 段")
                        do {
                            let corrected = try await CorrectionClient().correctMeeting(Array(document.paragraphs[offset..<end]),
                                terms: terms, configuration: configuration)
                            document.paragraphs.replaceSubrange(offset..<end, with: corrected)
                        } catch is CancellationError { throw CancellationError() }
                        catch { networkFailed = true }
                        offset = end
                    }
                }
                try Task.checkCancellation()
                var output = Output(file: nil, document: document, recording: recording,
                                    correctionFallback: networkFailed, textFile: nil,
                                    textExportFailed: false, taskID: published.id)
                try? output.export(to: file.deletingLastPathComponent())
                completion?(.success(output))
            } catch { completion?(.failure(error)) }
        }
    }

    private func transcribe(_ binary: URL, arguments: [String]) async throws -> TaskStatus {
        let pipe = Pipe()
        let reader = Task { @MainActor in
            let decoder = JSONDecoder()
            var first: TaskStatus?
            var last: TaskStatus?
            var malformed = false
            for try await line in pipe.fileHandleForReading.bytes.lines {
                // Keep the pipe draining even after a malformed event.
                guard !malformed, let status = try? decoder.decode(TaskStatus.self, from: Data(line.utf8)),
                      first == nil || first?.id == status.id else {
                    malformed = true
                    continue
                }
                if first == nil { first = status }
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

    private func execute(_ binary: URL, arguments: [String], output: Any) async throws -> Int32 {
        try Task.checkCancellation()
        defer { process = nil }
        let child = Process()
        child.executableURL = binary
        child.arguments = arguments
        child.standardOutput = output
        child.standardError = FileHandle.nullDevice
        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + (environment["PATH"] ?? "")
        child.environment = environment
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
