import Foundation

/// Optional internal cuts only. The text and outer interval always come from the displayed paragraph.
public struct SubtitleAlignment {
    public typealias Cue = (start: Int64, end: Int64, text: String)

    private struct Boundary {
        let index: String.Index
        let time: Int64
        let width: Int
        let punctuation: Bool

        func readable(until next: Boundary) -> Bool {
            let duration = next.time - time
            // Keep at least one second on screen and at most 20 estimated
            // body columns per second. Never stretch a caption to fit.
            return duration >= 1000 && Double(next.width - width) * 1000 <= Double(duration) * 20
        }
    }

    private var splits = [Int: [Cue]]()
    public var splitCount: Int { splits.count }

    public func cues(for paragraph: MeetingParagraph) -> [Cue]? {
        guard let parts = splits[paragraph.id],
              parts.first?.start == Int64(exactly: (paragraph.start * 1000).rounded()),
              parts.last?.end == Int64(exactly: (paragraph.end * 1000).rounded()),
              parts.map(\.text).joined().utf8.elementsEqual(paragraph.text.utf8) else { return nil }
        return parts
    }

    public init?(document: MeetingDocument, archive: Data?) {
        self.init(alignment: MeetingAlignment(document: document, archive: archive))
    }

    public init?(alignment: MeetingAlignment?) {
        guard let alignment else { return nil }
        for (id, entry) in alignment.entries {
            let p = entry.paragraph
            guard let start = Int64(exactly: (p.start * 1000).rounded()),
                  let end = Int64(exactly: (p.end * 1000).rounded()), end - start >= 2000 else { continue }
            let cues = Self.split(p.text, start: start, end: end, tokens: entry.tokens)
            if cues.count > 1 { splits[id] = cues }
        }
        if splits.isEmpty { return nil }
    }

    private static func split(_ text: String, start: Int64, end: Int64, tokens: ArraySlice<MeetingAlignment.Token>) -> [Cue] {
        // One ASCII character counts as one column, other graphemes as two.
        // Avoid splitting long pauses on short text just to meet a time limit.
        let width = text.reduce(0) { $0 + ($1.isASCII ? 1 : 2) }
        func needsSplit(_ width: Int, _ duration: Int64) -> Bool {
            width > 84 || (width > 42 && duration > 7000)
        }
        guard needsSplit(width, end - start) else { return [] }

        var times = [Int: Int64]()
        var count = 0
        var previousTime: Int64?
        for token in tokens {
            guard let time = Int64(exactly: (token.start * 1000).rounded()) else { return [] }
            if time != previousTime { times[count] = time }
            previousTime = time
            count += token.spoken.count
        }

        let spans = text.split(whereSeparator: \.isWhitespace)
        let protected = spans.map(LightCorrection.protectsSubtitleWord)
        var spaces = Set<String.Index>()
        for i in spans.indices.dropFirst() where !protected[i - 1] && !protected[i] {
            spaces.insert(spans[i].startIndex)
        }
        var boundaries = [Boundary(index: text.startIndex, time: start, width: 0, punctuation: true)]
        var columns = 0
        count = 0
        var previous: Character?
        for i in text.indices {
            let c = text[i]
            if c.isLetter || c.isNumber {
                if let previous, let time = times[count], time > boundaries.last!.time, time < end {
                    // ASCII commas and colons also occur in amounts, URLs and clock times.
                    let punctuation = "，。！？；：、!?;".contains(previous) && !c.isNumber
                    if punctuation || (spaces.contains(i) && c.isLetter) {
                        boundaries.append(Boundary(index: i, time: time, width: columns, punctuation: punctuation))
                    }
                }
                count += 1
            }
            columns += c.isASCII ? 1 : 2
            previous = c
        }
        boundaries.append(Boundary(index: text.endIndex, time: end, width: width, punctuation: true))

        var output = [Cue]()
        func emit(_ left: Int, _ right: Int) {
            let a = boundaries[left], b = boundaries[right]
            let size = b.width - a.width
            let duration = b.time - a.time
            if needsSplit(size, duration) {
                // Prefer clauses near the middle. At a word boundary both sides
                // must have enough time to read and a substantial share of the text.
                var best: (index: Int, score: Double)?
                for i in (left + 1)..<right {
                    let cut = boundaries[i]
                    let fraction = Double(cut.width - a.width) / Double(size)
                    guard (0.2...0.8).contains(fraction), a.readable(until: cut),
                          cut.readable(until: b) else { continue }
                    let balance = abs(fraction - 0.5) + abs(Double(cut.time - a.time) / Double(duration) - 0.5)
                    let score = balance + (cut.punctuation ? 0 : 0.25)
                    if score < (best?.score ?? .infinity) { best = (i, score) }
                }
                if let best {
                    emit(left, best.index)
                    emit(best.index, right)
                    return
                }
            }
            output.append((start: a.time, end: b.time, text: String(text[a.index..<b.index])))
        }
        emit(0, boundaries.count - 1)
        return output
    }
}
