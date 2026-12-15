import Foundation

public struct MeetingParagraph {
    public let id: Int
    public let start: Double
    public var end: Double
    public let speaker: String?
    public let overlap: Bool
    public var text: String
}

public struct MeetingDocument {
    private struct Source: Decodable {
        struct Segment: Decodable {
            let text: String
            let start: Double
            let end: Double
            let speaker: String?
            let overlap: Bool?
        }
        let segments: [Segment]
        let speakers_available: Bool?
    }
    public var paragraphs: [MeetingParagraph]
    private let speakers: Bool
    public init(data: Data) throws {
        let source = try JSONDecoder().decode(Source.self, from: data)
        speakers = source.speakers_available ?? false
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
