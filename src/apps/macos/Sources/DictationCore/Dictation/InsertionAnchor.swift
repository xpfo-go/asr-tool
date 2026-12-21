import Foundation

// The entire document is checked locally, but only our selected range is written.
// The surrounding text never enters a remote request.
public struct InsertionAnchor {
    public private(set) var expectedValue: String
    public private(set) var expectedSelection: NSRange
    public private(set) var ownedRange: NSRange
    public init?(value: String, selection: NSRange) {
        guard let range = Range(selection, in: value),
              (range.lowerBound == value.endIndex || value.indices.contains(range.lowerBound)),
              (range.upperBound == value.endIndex || value.indices.contains(range.upperBound)) else { return nil }
        expectedValue = value
        expectedSelection = selection
        ownedRange = selection
    }
    // AX ranges count UTF-16 units. Canonically equivalent edits may change those offsets.
    public func matches(_ current: String) -> Bool {
        current.utf8.elementsEqual(expectedValue.utf8)
    }

    public mutating func incrementalReplacement(current: String, selection: NSRange, text: String)
        -> (range: NSRange, text: String)? {
        guard matches(current), selection == expectedSelection,
              let range = Range(ownedRange, in: current) else { return nil }
        var old = current[range]
        var new = text[...]
        // Keep both unchanged ends intact, including later utterances during a late review.
        // Compare complete characters so an edit never selects part of a composed emoji.
        while let a = old.first, let b = new.first, a == b,
              old.prefix(1).utf8.elementsEqual(new.prefix(1).utf8) {
            old.removeFirst()
            new.removeFirst()
        }
        while let a = old.last, let b = new.last, a == b,
              old.suffix(1).utf8.elementsEqual(new.suffix(1).utf8) {
            old.removeLast()
            new.removeLast()
        }
        let changed = NSRange(old.startIndex..<old.endIndex, in: current)
        var next = current
        next.replaceSubrange(range, with: text)
        let owned = NSRange(location: ownedRange.location, length: text.utf16.count)
        guard let span = Range(owned, in: next),
              (span.lowerBound == next.endIndex || next.indices.contains(span.lowerBound)),
              (span.upperBound == next.endIndex || next.indices.contains(span.upperBound)) else { return nil }
        expectedValue = next
        ownedRange = owned
        expectedSelection = NSRange(location: NSMaxRange(owned), length: 0)
        return (changed, String(new))
    }

    public mutating func replacement(current: String, selection: NSRange, text: String) -> NSRange? {
        let previous = ownedRange
        guard incrementalReplacement(current: current, selection: selection, text: text) != nil else { return nil }
        return previous
    }
}
