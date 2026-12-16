import Foundation
import DictationCore

@MainActor
final class FileTranscription {
    struct Output {
        let file: URL
        let document: MeetingDocument
        let recording: MeetingRecording
        let correctionFallback: Bool
    }

    private var process: Process?
    private var task: Task<Void, Never>?
    var progress: ((String) -> Void)?
    var completion: ((Result<Output, Error>) -> Void)?
    func start(file: URL, terms: String, configuration: CorrectionConfiguration?) {
        task = Task { @MainActor in
            defer { self.process = nil }
            let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            do {
                try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
                defer { try? FileManager.default.removeItem(at: folder) }
                let source = folder.appendingPathComponent("meeting.json")
                guard let binary = Bundle.main.url(forAuxiliaryExecutable: "asr-tool") else { throw ConfigurationError.unavailable }
                let process = Process()
                process.executableURL = binary
                process.arguments = [file.path, "-p", terms, "-o", source.path]
                process.standardOutput = FileHandle.nullDevice; process.standardError = FileHandle.nullDevice
                var environment = ProcessInfo.processInfo.environment
                environment["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + (environment["PATH"] ?? "")
                process.environment = environment
                self.process = process
                progress?("正在本地转写录音")
                try Task.checkCancellation()
                let status: Int32 = try await withCheckedThrowingContinuation { continuation in
                    process.terminationHandler = { continuation.resume(returning: $0.terminationStatus) }
                    do { try process.run() } catch { continuation.resume(throwing: error) }
                }
                self.process = nil
                try Task.checkCancellation()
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
                let text = document.text
                let output = try MeetingExport.save(text, beside: file)
                completion?(.success(Output(file: output, document: document, recording: recording,
                                            correctionFallback: networkFailed)))
            } catch { completion?(.failure(error)) }
        }
    }
    func cancel() { task?.cancel(); if process?.isRunning == true { process?.terminate() } }
}
