import Foundation
import DictationCore

enum FileTaskProgress {
    private static let transcription = try! NSRegularExpression(
        pattern: #"^\[INFO\] 转写: ([0-9]+)/([0-9]+) \(([0-9]+)%\)(?: \[自动选优完成\])?$"#)
    private static let review = try! NSRegularExpression(
        pattern: #"^\[INFO\] 自动选优: ([0-9]+)/([0-9]+)$"#)

    static func message(from line: String) -> String? {
        let range = NSRange(line.startIndex..<line.endIndex, in: line)
        if let match = transcription.firstMatch(in: line, range: range),
           let completed = Int(Range(match.range(at: 1), in: line).map { String(line[$0]) } ?? ""),
           let total = Int(Range(match.range(at: 2), in: line).map { String(line[$0]) } ?? ""),
           let percent = Int(Range(match.range(at: 3), in: line).map { String(line[$0]) } ?? ""),
           total > 0, completed <= total, percent <= 100 {
            return "正在转写录音 \(percent)%"
        }
        if let match = review.firstMatch(in: line, range: range),
           let completed = Int(Range(match.range(at: 1), in: line).map { String(line[$0]) } ?? ""),
           let total = Int(Range(match.range(at: 2), in: line).map { String(line[$0]) } ?? ""),
           total > 0, completed <= total {
            return "正在复核录音 \(completed)/\(total)"
        }
        return nil
    }
}

@MainActor
final class FileTranscription {
    private struct TaskStatus: Decodable {
        let id: String
        let state: String
    }

    struct Output {
        let file: URL
        let document: MeetingDocument
        let recording: MeetingRecording?
        let correctionFallback: Bool
        let textFile: URL?
        let textExportFailed: Bool
        let taskID: String?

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
                let statusFile = folder.appendingPathComponent("task.jsonl")
                guard let binary = executable ?? Bundle.main.url(forAuxiliaryExecutable: "asr-tool") else {
                    throw ConfigurationError.unavailable
                }
                progress?("正在本地转写录音")
                var arguments = ["task", "run", file.path]
                if !terms.isEmpty { arguments += ["-p", terms] }
                try await execute(binary, arguments: arguments, output: statusFile)
                let states = try String(contentsOf: statusFile, encoding: .utf8).split(separator: "\n").map {
                    try JSONDecoder().decode(TaskStatus.self, from: Data($0.utf8))
                }
                guard let published = states.last, published.state == "succeeded",
                      states.first?.id == published.id else { throw CocoaError(.fileReadUnknown) }
                try await execute(binary, arguments: ["task", "result", published.id], output: source)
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
                let archiveData = try document.archiveData(recordingName: file.lastPathComponent,
                                                           correctionFallback: networkFailed)
                let archive = try MeetingExport.saveArchive(archiveData, beside: file)
                let textFile = try? MeetingExport.save(document.text, beside: file)
                completion?(.success(Output(file: archive, document: document, recording: recording,
                                            correctionFallback: networkFailed, textFile: textFile,
                                            textExportFailed: textFile == nil, taskID: published.id)))
            } catch { completion?(.failure(error)) }
        }
    }

    private func execute(_ binary: URL, arguments: [String], output: URL) async throws {
        try Task.checkCancellation()
        guard FileManager.default.createFile(atPath: output.path, contents: nil) else {
            throw CocoaError(.fileWriteUnknown)
        }
        let handle = try FileHandle(forWritingTo: output)
        defer { try? handle.close(); process = nil }
        let diagnostics = Pipe()
        let child = Process()
        child.executableURL = binary
        child.arguments = arguments
        child.standardOutput = handle
        child.standardError = diagnostics
        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + (environment["PATH"] ?? "")
        child.environment = environment
        process = child
        let diagnosticReader = Task { @MainActor [weak self, readHandle = diagnostics.fileHandleForReading] in
            do {
                for try await line in readHandle.bytes.lines {
                    if let message = FileTaskProgress.message(from: line) {
                        self?.progress?(message)
                    }
                }
            } catch {}
        }
        let status: Int32 = try await withCheckedThrowingContinuation { continuation in
            child.terminationHandler = { continuation.resume(returning: $0.terminationStatus) }
            do { try child.run() } catch { continuation.resume(throwing: error) }
        }
        await diagnosticReader.value
        try Task.checkCancellation()
        if status == 130 { throw CancellationError() }
        guard status == 0 else { throw CocoaError(.fileReadUnknown) }
    }

    func cancel() { task?.cancel(); if process?.isRunning == true { process?.terminate() } }
}
