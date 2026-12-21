import DictationCore
import Foundation

enum DraftComparison {
    static func installed(at root: URL) -> Bool {
        let files = FileManager.default
        return files.isExecutableFile(atPath: root.appendingPathComponent("venv/bin/python").path)
            && ["compare_drafts", "fact_review", "draft_archive"].allSatisfy {
                files.isReadableFile(atPath: root.appendingPathComponent("asr/\($0).py").path)
            }
    }

    static func run(root: URL, primary: Data, alternate: URL) async throws -> Data {
        // Use the exact open snapshot, even when its file was moved or changed.
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false,
                                               attributes: [.posixPermissions: 0o700])
        defer { try? FileManager.default.removeItem(at: folder) }
        let input = folder.appendingPathComponent("primary.json")
        let output = folder.appendingPathComponent("review.json")
        try primary.write(to: input)
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/sandbox-exec")
        process.arguments = ["-p", "(version 1)(allow default)(deny network*)",
            root.appendingPathComponent("venv/bin/python").path, "-E", "-s", "-B",
            root.appendingPathComponent("asr/compare_drafts.py").path,
            input.path, alternate.path, "-o", output.path]
        process.standardInput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        try Task.checkCancellation()
        try process.run()
        await withTaskCancellationHandler {
            await Task.detached { process.waitUntilExit() }.value
        } onCancel: {
            if process.isRunning { process.terminate() }
        }
        try Task.checkCancellation()
        guard process.terminationStatus == 0 else { throw CocoaError(.fileReadCorruptFile) }
        return try Data(contentsOf: output)
    }

    @MainActor
    static func review(_ source: FileTranscription.Output, alternate: URL, root: URL) async throws
        -> FileTranscription.Output {
        let primary = try source.rawDraft ?? source.document.archiveData(
            recordingName: source.recording?.url.lastPathComponent, correctionFallback: source.correctionFallback)
        let data = try await run(root: root, primary: primary, alternate: alternate)
        let document = try MeetingDocument(data: data)
        guard document.sourceSHA256 == source.document.sourceSHA256,
              document.text == source.document.text, document.comparisonCount != nil else {
            throw CocoaError(.fileReadCorruptFile)
        }
        return FileTranscription.Output(file: nil, document: document, recording: source.recording,
            correctionFallback: source.correctionFallback, textFile: nil, textExportFailed: false,
            taskID: nil, rawDraft: data)
    }
}
