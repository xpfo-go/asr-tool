import Foundation

/// Only explicit assignments establish ownership. Hints never assign a speaker.
public struct SpeakerGroup {
    public enum Kind: Equatable {
        case unassigned, overlapping, speaker(String)
    }

    public let kind: Kind
    public let ids: [Int]

    public static func groups(in paragraphs: [MeetingParagraph]) -> [Self] {
        var unknown: [Int] = [], overlapping: [Int] = []
        var named: [String: [Int]] = [:]
        for paragraph in paragraphs {
            if let speaker = paragraph.speaker {
                named[speaker, default: []].append(paragraph.id)
            } else if paragraph.overlap {
                overlapping.append(paragraph.id)
            } else {
                unknown.append(paragraph.id)
            }
        }
        var groups: [Self] = []
        if !unknown.isEmpty { groups.append(Self(kind: .unassigned, ids: unknown)) }
        if !overlapping.isEmpty { groups.append(Self(kind: .overlapping, ids: overlapping)) }
        for (key, ids) in named.sorted(by: { $0.key.localizedStandardCompare($1.key) == .orderedAscending }) {
            groups.append(Self(kind: .speaker(key), ids: ids))
        }
        return groups
    }

    public func step(from index: Int, forward: Bool) -> Int {
        (index + (forward ? 1 : ids.count - 1)) % ids.count
    }
}
