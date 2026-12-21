import Foundation

/// Shared word times for unedited, fully aligned paragraphs. Never infer an
/// offset from a substring search: the same fact can occur twice.
public struct MeetingAlignment {
    // Read only window boundaries. A partial window can have no usable selection index.
    private struct Boundaries: Decodable {
        struct Window: Decodable { let end: Double }
        struct Playback: Decodable {
            struct Entry: Decodable {
                let window: Int
                let status: String
                let untimed_suffix: String?
            }
            let status: String
            let windows: [Entry]
        }
        let windows: [Window]
        let playback: Playback
    }

    public static func partialTimingIDs(document: MeetingDocument, archive: Data?) -> Set<Int> {
        guard let archive, let index = try? JSONDecoder().decode(Boundaries.self, from: archive),
              index.playback.status == "available",
              index.playback.windows.count == index.windows.count else { return [] }
        func spoken(_ text: String) -> String {
            text.lowercased().filter { $0.isLetter || $0.isNumber }
        }
        var tails = [Int64: String]()
        for (i, entry) in index.playback.windows.enumerated() where entry.status == "partial" {
            guard entry.window == i, let suffix = entry.untimed_suffix,
                  let end = Int64(exactly: (index.windows[i].end * 1000).rounded()) else { continue }
            tails[end] = spoken(suffix)
        }
        guard !tails.isEmpty else { return [] }
        return Set(document.paragraphs.compactMap { p in
            guard p.end > p.start, let end = Int64(exactly: (p.end * 1000).rounded()),
                  let suffix = tails[end], !suffix.isEmpty, spoken(p.text).hasSuffix(suffix) else { return nil }
            return p.id
        })
    }

    private struct Archive: Decodable {
        struct Playback: Decodable {
            struct Window: Decodable {
                let status: String
                let tokens: [Token]?
            }
            let status: String
            let windows: [Window]
        }
        let playback: Playback
    }

    struct Token: Decodable {
        let text: String
        var spoken: String { text.filter { $0.isLetter || $0.isNumber } }
        let start: Double
        let end: Double
    }

    struct Entry {
        let paragraph: MeetingParagraph
        let tokens: ArraySlice<Token>
    }

    private(set) var entries = [Int: Entry]()

    public init?(document: MeetingDocument, archive: Data?) {
        guard let archive, let playback = try? JSONDecoder().decode(Archive.self, from: archive).playback,
              playback.status == "available" else { return nil }
        var cursor = 0
        let paragraphs = document.paragraphs
        for window in playback.windows where window.status == "aligned" {
            guard let tokens = window.tokens, let first = tokens.first, let last = tokens.last,
                  first.start >= 0, last.end <= (document.duration ?? 0) + 0.001,
                  tokens.allSatisfy({ $0.start <= $0.end }),
                  zip(tokens, tokens.dropFirst()).allSatisfy({ $0.end <= $1.start }) else { continue }
            var token = 0
            while cursor < paragraphs.count, paragraphs[cursor].start < last.end {
                let p = paragraphs[cursor]
                defer { cursor += 1 }
                guard p.originalText == nil, p.end > first.start,
                      cursor == 0 || paragraphs[cursor - 1].end <= p.start,
                      cursor + 1 == paragraphs.count || p.end <= paragraphs[cursor + 1].start,
                      let start = Int64(exactly: (p.start * 1000).rounded()),
                      let end = Int64(exactly: (p.end * 1000).rounded()), end > start else { continue }
                while token < tokens.count, (tokens[token].start * 1000).rounded() < Double(start) { token += 1 }
                let begin = token
                while token < tokens.count, (tokens[token].start * 1000).rounded() < Double(end) { token += 1 }
                guard token > begin, (tokens[token - 1].end * 1000).rounded() <= Double(end) else { continue }
                let slice = tokens[begin..<token]
                let words = slice.map(\.spoken)
                guard !words.contains(""), words.joined() == p.text.filter({ $0.isLetter || $0.isNumber })
                    else { continue }
                entries[p.id] = Entry(paragraph: p, tokens: slice)
            }
        }
        if entries.isEmpty { return nil }
    }

    /// The range is relative to the paragraph body, in NSTextView UTF-16 units.
    /// Keep whole tokens and up to 1.5 seconds of context on either side.
    public func excerpt(paragraphID: Int, selection: NSRange) -> Range<Double>? {
        guard let entry = entries[paragraphID] else { return nil }
        let p = entry.paragraph
        guard !p.overlap, selection.location >= 0, selection.length > 0,
              selection.location <= p.text.utf16.count - selection.length,
              let range = Range(selection, in: p.text),
              range != p.text.startIndex..<p.text.endIndex else { return nil }
        let before = p.text[..<range.lowerBound].filter { $0.isLetter || $0.isNumber }.count
        let length = p.text[range].filter { $0.isLetter || $0.isNumber }.count
        guard length > 0 else { return nil }
        let selected = before..<(before + length)
        var offset = 0
        var first: Double?
        var last = 0.0
        for token in entry.tokens {
            let next = offset + token.spoken.count
            if selected.overlaps(offset..<next) {
                guard token.end > token.start else { return nil }
                if first == nil { first = token.start }
                last = token.end
            }
            offset = next
            if offset >= selected.upperBound { break }
        }
        guard let first, offset >= selected.upperBound else { return nil }
        // Convert on the archive's millisecond clock before applying context.
        let start = max(p.start, ((first * 1000).rounded() - 1500) / 1000)
        let end = min(p.end, ((last * 1000).rounded() + 1500) / 1000)
        guard start < end, start > p.start || end < p.end else { return nil }
        return start..<end
    }
}
