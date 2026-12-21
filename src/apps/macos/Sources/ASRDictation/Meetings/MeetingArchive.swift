import CryptoKit
import DictationCore
import Foundation

extension FileTranscription {
    struct Output {
        var file: URL?
        let document: MeetingDocument
        var recording: MeetingRecording?
        let correctionFallback: Bool
        var textFile: URL?
        var textExportFailed: Bool
        let taskID: String?
        var rawDraft: Data? = nil
        var savedDocumentID: String? = nil

        // MCP identifies the exact JSON snapshot, including whitespace and
        // source filename. Never hash a re-encoding or re-read a mutable path.
        private static func documentID(_ data: Data) -> String {
            SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        }

        mutating func export(to directory: URL) throws {
            let name = recording?.url.lastPathComponent
            let archive: Data
            if let rawDraft, let name, document.recordingName != name {
                // The task resolves symlinks. Reopen beside the user's chosen filename.
                guard var draft = try JSONSerialization.jsonObject(with: rawDraft) as? [String: Any],
                      var source = draft["source"] as? [String: Any] else {
                    throw CocoaError(.fileReadCorruptFile)
                }
                source["file_name"] = name
                draft["source"] = source
                archive = try JSONSerialization.data(withJSONObject: draft, options: [.prettyPrinted, .sortedKeys])
            } else if let rawDraft {
                // Re-exporting existing text needs no audio and must not invent a source.
                archive = rawDraft
            } else {
                guard let name else { throw MeetingPlaybackError.audioUnavailable }
                archive = try document.archiveData(recordingName: name, correctionFallback: correctionFallback)
            }
            let base = name ?? document.recordingName ?? file?.lastPathComponent ?? "转写稿"
            let destination = directory.appendingPathComponent(base)
            (file, textFile) = try MeetingExport.saveArchive(archive, text: document.text, beside: destination)
            savedDocumentID = document.hasParagraphIDs || rawDraft == nil ? Self.documentID(archive) : nil
            textExportFailed = textFile == nil
        }

        static func open(_ file: URL) throws -> Self {
            let data = try Data(contentsOf: file)
            let document = try MeetingDocument(data: data)
            let recording: MeetingRecording?
            if let name = document.recordingName, let sha256 = document.sourceSHA256 {
                let media = file.deletingLastPathComponent().appendingPathComponent(name)
                recording = FileManager.default.isReadableFile(atPath: media.path)
                    ? MeetingRecording(url: media, sha256: sha256, audioStartMS: document.audioStartMS) : nil
            } else {
                recording = nil
            }
            return Self(file: file, document: document, recording: recording,
                        correctionFallback: document.correctionFallback, textFile: nil,
                        textExportFailed: false, taskID: nil, rawDraft: data,
                        savedDocumentID: document.hasParagraphIDs ? documentID(data) : nil)
        }
    }
}
