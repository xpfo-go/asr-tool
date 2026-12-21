import Darwin
import DictationCore
import Foundation

enum MeetingExport {
    enum SubtitleFormat: String, CaseIterable {
        case srt, vtt

        func timestamp(_ milliseconds: Int64) -> String {
            let clock = String(format: "%02lld:%02lld:%02lld", milliseconds / 3_600_000,
                               milliseconds / 60_000 % 60, milliseconds / 1_000 % 60)
            return clock + (self == .srt ? "," : ".") + String(format: "%03lld", milliseconds % 1_000)
        }
    }

    enum SubtitleError: LocalizedError {
        case empty, invalidParagraph(Int)

        var errorDescription: String? {
            switch self {
            case .empty: return "稿件没有可导出的正文"
            case .invalidParagraph(let id): return "段落 #\(id) 的时间或文字无效，未导出字幕"
            }
        }
    }

    // Export the displayed draft, even after a correction or an offline reopen.
    // Never substitute raw recognition segments or unconfirmed review candidates.
    static func saveSubtitles(_ document: MeetingDocument, format: SubtitleFormat,
                              beside source: URL, alignment: SubtitleAlignment? = nil) throws -> URL {
        guard !document.paragraphs.isEmpty else { throw SubtitleError.empty }
        let speakers = document.showsSpeakerLabels
        var contents = format == .vtt ? "WEBVTT\n\n" : ""
        var previousStart = document.audioStartMS ?? 0
        var number = 0
        for paragraph in document.paragraphs {
            guard let start = Int64(exactly: (paragraph.start * 1000).rounded()),
                  let end = Int64(exactly: (paragraph.end * 1000).rounded()),
                  start >= previousStart, end > start,
                  document.duration.map({ Double(end) <= ($0 * 1000).rounded() }) ?? true,
                  !paragraph.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
                throw SubtitleError.invalidParagraph(paragraph.id)
            }
            previousStart = start
            let prefix = speakers ? paragraph.speakerLabels.map { "[\($0)] " }.joined() : ""
            let cues = alignment?.cues(for: paragraph) ?? [(start: start, end: end, text: paragraph.text)]
            for cue in cues {
                number += 1
                var line = prefix + cue.text
                guard !line.utf8.contains(0) else { throw SubtitleError.invalidParagraph(paragraph.id) }
                // An empty line would terminate the cue early.
                line = line.components(separatedBy: .newlines).joined(separator: " ")
                if format == .srt {
                    contents += "\(number)\n"
                } else {
                    line = line.replacingOccurrences(of: "&", with: "&amp;")
                        .replacingOccurrences(of: "<", with: "&lt;")
                        .replacingOccurrences(of: ">", with: "&gt;")
                }
                contents += "\(format.timestamp(cue.start)) --> \(format.timestamp(cue.end))\n\(line)\n\n"
            }
        }
        return try save(Data(contents.utf8), fileExtension: format.rawValue, beside: source).file
    }

    static func save(_ text: String, beside audio: URL) throws -> URL {
        try save(Data(text.utf8), fileExtension: "txt", beside: audio).file
    }

    static func saveArchive(_ data: Data, text: String, beside audio: URL) throws -> (file: URL, textFile: URL?) {
        try save(data, fileExtension: "json", beside: audio, companion: text)
    }

    private static func save(_ data: Data, fileExtension: String, beside audio: URL,
                             companion: String? = nil) throws -> (file: URL, textFile: URL?) {
        let folder = audio.deletingLastPathComponent()
        let original = audio.deletingPathExtension().lastPathComponent
        var stem = original
        let staging = folder.appendingPathComponent(".asr-export-" + UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: staging, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        defer { try? FileManager.default.removeItem(at: staging) }
        let staged = staging.appendingPathComponent("transcript")
        try data.write(to: staged)

        var number = 1
        while true {
            let base = stem + (stem == original ? "" : "…") + ".asr"
            let suffix = number == 1 ? "" : "-\(number)"
            let output = folder.appendingPathComponent(base + suffix + "." + fileExtension)
            let textFile = folder.appendingPathComponent(base + suffix + ".txt")
            // Skip existing companions, including dangling symlinks. The archive
            // claims the suffix atomically when concurrent exports race.
            var info = stat()
            if companion != nil && lstat(textFile.path, &info) == 0 {
                number += 1
                continue
            }
            if renamex_np(staged.path, output.path, UInt32(RENAME_EXCL)) == 0 {
                guard let companion else { return (output, nil) }
                // A failed text export must never replace another file or lose the archive.
                do {
                    try Data(companion.utf8).write(to: staged)
                } catch {
                    return (output, nil)
                }
                let published = renamex_np(staged.path, textFile.path, UInt32(RENAME_EXCL)) == 0
                return (output, published ? textFile : nil)
            }
            let failure = errno
            if failure == ENAMETOOLONG, !stem.isEmpty {
                // Volume limits vary. Shorten only the export, at a grapheme boundary.
                // Reserve the same suffix for both files, including on numbered retries.
                stem = String(stem.prefix(stem.count / 2))
                number = 1
                continue
            }
            guard failure == EEXIST else {
                throw NSError(domain: NSPOSIXErrorDomain, code: Int(failure),
                              userInfo: [NSFilePathErrorKey: output.path])
            }
            number += 1
        }
    }
}
