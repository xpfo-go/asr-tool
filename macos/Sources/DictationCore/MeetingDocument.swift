import Foundation

public struct MeetingParagraph {
    public enum Timing: String, Codable { case estimated, approximate }

    public let id: Int
    public let start: Double
    public var end: Double
    public let speaker: String?
    public let overlap: Bool
    public var text: String
    public internal(set) var timing: Timing = .approximate

    public var speakerLabels: [String] {
        var labels = speaker.map { ["说话人 " + $0.replacingOccurrences(of: "speaker_", with: "")] } ?? []
        if overlap { labels.append("重叠发言") }
        return labels.isEmpty ? ["说话人不确定"] : labels
    }
}

public struct MeetingDocument {
    private struct Source: Codable {
        struct Recording: Codable {
            let sha256: String
            let file_name: String?
        }

        struct Segment: Codable {
            let text: String
            let start: Double
            let end: Double
            let speaker: String?
            let overlap: Bool?
        }
        struct Paragraph: Codable {
            let id: Int
            let start_ms: Int64
            let end_ms: Int64
            let speaker: String?
            let overlap: Bool
            let timing: MeetingParagraph.Timing
            let text: String
        }
        let segments: [Segment]?
        let paragraphs: [Paragraph]?
        let duration: Double?
        let speakers_available: Bool?
        let source: Recording?
        let correction_fallback: Bool?
        let text: String?
    }
    public var paragraphs: [MeetingParagraph]
    public let sourceSHA256: String?
    public let recordingName: String?
    public let correctionFallback: Bool
    private let speakers: Bool
    private let duration: Double?
    public init(data: Data) throws {
        let source = try JSONDecoder().decode(Source.self, from: data)
        sourceSHA256 = source.source?.sha256
        recordingName = source.source?.file_name
        correctionFallback = source.correction_fallback ?? false
        duration = source.duration
        if let recordingName, !Self.isRecordingName(recordingName) {
            throw DecodingError.dataCorrupted(.init(codingPath: [], debugDescription: "Invalid recording name"))
        }
        if let sourceSHA256 {
            guard sourceSHA256.utf8.count == 64,
                  sourceSHA256.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }) else {
                throw DecodingError.dataCorrupted(.init(codingPath: [], debugDescription: "Invalid source SHA-256"))
            }
        }
        speakers = source.speakers_available ?? false
        if let canonical = source.paragraphs {
            guard let duration, duration.isFinite, duration >= 0 else {
                throw DecodingError.dataCorrupted(.init(codingPath: [], debugDescription: "Invalid transcript duration"))
            }
            paragraphs = try canonical.enumerated().map { index, paragraph in
                guard paragraph.id == index, paragraph.start_ms >= 0,
                      paragraph.end_ms >= paragraph.start_ms,
                      Double(paragraph.end_ms) <= (duration * 1_000).rounded(),
                      !paragraph.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
                    throw DecodingError.dataCorrupted(.init(codingPath: [],
                        debugDescription: "Invalid transcript paragraph at index \(index)"))
                }
                return MeetingParagraph(id: paragraph.id, start: Double(paragraph.start_ms) / 1_000,
                                        end: Double(paragraph.end_ms) / 1_000, speaker: paragraph.speaker,
                                        overlap: paragraph.overlap, text: paragraph.text, timing: paragraph.timing)
            }
            return
        }
        guard let segments = source.segments else {
            throw DecodingError.dataCorrupted(.init(codingPath: [], debugDescription: "Missing transcript paragraphs"))
        }
        paragraphs = []
        for segment in segments {
            guard segment.start >= 0, segment.end >= segment.start,
                  Int64(exactly: (segment.end * 1_000).rounded()) != nil else {
                throw DecodingError.dataCorrupted(.init(codingPath: [], debugDescription: "Invalid transcript segment time"))
            }
            let text = segment.text.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !text.isEmpty else { continue }
            if let last = paragraphs.last, last.speaker == segment.speaker,
               last.overlap == (segment.overlap ?? false), segment.start >= last.end,
               segment.start - last.end <= 1.5, segment.end - last.start <= 30,
               last.text.count + text.count < 1400 {
                let space = last.text.last?.isASCII == true && text.first?.isASCII == true ? " " : ""
                paragraphs[paragraphs.count - 1].text += space + text
                paragraphs[paragraphs.count - 1].end = segment.end
            } else {
                paragraphs.append(MeetingParagraph(id: paragraphs.count, start: segment.start, end: segment.end,
                    speaker: segment.speaker, overlap: segment.overlap ?? false, text: text))
            }
        }
    }

    public func corrected(
        using correct: (([MeetingParagraph]) async throws -> [MeetingParagraph])?,
        progress: (Int) -> Void = { _ in }
    ) async throws -> (document: Self, fallback: Bool) {
        guard let correct else { return (self, correctionFallback) }
        var document = self
        var fallback = correctionFallback
        var offset = 0
        while offset < paragraphs.count {
            try Task.checkCancellation()
            var end = offset
            var characters = 0
            while end < paragraphs.count &&
                (end == offset || characters + paragraphs[end].text.count <= 4500) {
                characters += paragraphs[end].text.count
                end += 1
            }
            progress(end)
            do {
                let edits = try await correct(Array(paragraphs[offset..<end]))
                guard edits.map(\.id) == paragraphs[offset..<end].map(\.id) else {
                    throw CorrectionError.invalidResponse
                }
                for (index, edit) in zip(offset..<end, edits) {
                    document.paragraphs[index].text = edit.text
                }
            } catch is CancellationError {
                throw CancellationError()
            } catch {
                try Task.checkCancellation()
                fallback = true
            }
            offset = end
        }
        try Task.checkCancellation()
        return (document, fallback)
    }

    public func archiveData(recordingName: String? = nil, correctionFallback: Bool) throws -> Data {
        let recordingName = recordingName ?? self.recordingName
        guard recordingName.map(Self.isRecordingName) ?? true, let sourceSHA256, let duration,
              duration.isFinite, duration >= 0 else { throw CocoaError(.fileWriteInvalidFileName) }
        let published = try paragraphs.enumerated().map { index, paragraph in
            guard let start = Int64(exactly: (paragraph.start * 1_000).rounded()),
                  let end = Int64(exactly: (paragraph.end * 1_000).rounded()),
                  paragraph.id == index, start >= 0, end >= start,
                  Double(end) <= (duration * 1_000).rounded(),
                  !paragraph.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
                throw CocoaError(.fileWriteUnknown)
            }
            return Source.Paragraph(id: paragraph.id, start_ms: start, end_ms: end, speaker: paragraph.speaker,
                                    overlap: paragraph.overlap, timing: paragraph.timing, text: paragraph.text)
        }
        let archive = Source(segments: nil, paragraphs: published, duration: duration, speakers_available: speakers,
                             source: .init(sha256: sourceSHA256, file_name: recordingName),
                             correction_fallback: correctionFallback, text: published.map(\.text).joined(separator: "\n"))
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        return try encoder.encode(archive)
    }

    private static func isRecordingName(_ name: String) -> Bool {
        !name.isEmpty && name != "." && name != ".." && !name.contains("/") && !name.utf8.contains(0)
    }
    public var text: String {
        paragraphs.map { paragraph in
            guard speakers else { return paragraph.text }
            let seconds = max(0, Int(paragraph.start))
            let clock = String(format: "%02d:%02d:%02d", seconds / 3600, seconds / 60 % 60, seconds % 60)
            let speaker = paragraph.speakerLabels.map { "[\($0)]" }.joined(separator: " ")
            return "[\(clock)] \(speaker) \(paragraph.text)"
        }.joined(separator: "\n") + "\n"
    }
    public static func isLightEdit(_ original: String, _ candidate: String) -> Bool {
        LightCorrection.allows(original, candidate)
    }
}
