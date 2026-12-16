import Foundation

public struct MeetingParagraph {
    public enum Timing: String, Decodable { case estimated, approximate }

    public let id: Int
    public let start: Double
    public var end: Double
    public let speaker: String?
    public let overlap: Bool
    public var text: String
    public internal(set) var timing: Timing = .approximate
}

public struct MeetingDocument {
    private struct Source: Decodable {
        struct Recording: Decodable {
            let sha256: String
        }

        struct Segment: Decodable {
            let text: String
            let start: Double
            let end: Double
            let speaker: String?
            let overlap: Bool?
        }
        struct Paragraph: Decodable {
            let id: Int
            let start_ms: Int64
            let end_ms: Int64
            let speaker: String?
            let overlap: Bool
            let timing: MeetingParagraph.Timing
            let text: String
        }
        let segments: [Segment]
        let paragraphs: [Paragraph]?
        let duration: Double?
        let speakers_available: Bool?
        let source: Recording?
    }
    public var paragraphs: [MeetingParagraph]
    public let sourceSHA256: String?
    private let speakers: Bool
    public init(data: Data) throws {
        let source = try JSONDecoder().decode(Source.self, from: data)
        sourceSHA256 = source.source?.sha256
        if let sourceSHA256 {
            guard sourceSHA256.utf8.count == 64,
                  sourceSHA256.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }) else {
                throw DecodingError.dataCorrupted(.init(codingPath: [], debugDescription: "Invalid source SHA-256"))
            }
        }
        speakers = source.speakers_available ?? false
        if let canonical = source.paragraphs {
            paragraphs = try canonical.enumerated().map { index, paragraph in
                guard let duration = source.duration, duration.isFinite,
                      paragraph.id == index, paragraph.start_ms >= 0,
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
        paragraphs = []
        for segment in source.segments {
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
    public var text: String {
        paragraphs.map { paragraph in
            guard speakers else { return paragraph.text }
            let seconds = max(0, Int(paragraph.start))
            let clock = String(format: "%02d:%02d:%02d", seconds / 3600, seconds / 60 % 60, seconds % 60)
            let speaker = paragraph.overlap ? "重叠发言" : paragraph.speaker.map { "说话人 " + $0.replacingOccurrences(of: "speaker_", with: "") } ?? "说话人不确定"
            return "[\(clock)] [\(speaker)] \(paragraph.text)"
        }.joined(separator: "\n") + "\n"
    }
    public static func isLightEdit(_ original: String, _ candidate: String) -> Bool {
        LightCorrection.allows(original, candidate)
    }
}
