import Foundation

public struct ASREvent: Decodable {
    public let type: String
    public let utterance_id: UInt64?
    public let revision: UInt32?
    public let text: String?
    public let reason: String?
}

public struct CorrectionTask: Equatable {
    public let id: UInt64
    public let generation: Int
    public let text: String
    public let context: [String]
}

public struct Transcript {
    private struct Utterance {
        var revision: UInt32 = 0
        var generation = 0
        var requested = -1
        var raw = ""
        var corrected: String?
        var final = false
        var endpoint = false
        var display: String { corrected ?? raw }
    }
    private var utterances: [UInt64: Utterance] = [:]
    private var sealed = false
    public init() {}
    public var text: String {
        utterances.keys.sorted().compactMap { utterances[$0]?.display }
            .filter { !$0.isEmpty }.joined(separator: "\n")
    }
    public mutating func receive(_ event: ASREvent, correctionEnabled: Bool) -> CorrectionTask? {
        guard !sealed, ["provisional", "revision", "final"].contains(event.type),
              let id = event.utterance_id, id > 0, let revision = event.revision,
              let source = event.text, source.utf8.count <= 65_536 else { return nil }
        var item = utterances[id] ?? Utterance()
        guard revision > item.revision, !item.final else { return nil }
        let raw = source.trimmingCharacters(in: .whitespacesAndNewlines)
        if raw != item.raw {
            item.raw = raw
            item.corrected = nil
            item.generation += 1
        }
        item.revision = revision
        item.final = event.type == "final"
        item.endpoint = item.endpoint || event.reason == "endpoint" || item.final
        var task: CorrectionTask?
        if correctionEnabled, item.endpoint, !raw.isEmpty, item.requested != item.generation {
            item.requested = item.generation
            let context = utterances.keys.sorted().filter { $0 < id }.suffix(3)
                .compactMap { utterances[$0]?.display }.map { String($0.suffix(700)) }
            task = CorrectionTask(id: id, generation: item.generation, text: raw, context: context)
        }
        utterances[id] = item
        return task
    }
    @discardableResult
    public mutating func correct(_ task: CorrectionTask, with text: String) -> Bool {
        guard !sealed, var item = utterances[task.id], item.generation == task.generation,
              item.raw == task.text else { return false }
        let cleaned = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard LightCorrection.allows(item.raw, cleaned) else { return false }
        item.corrected = cleaned
        utterances[task.id] = item
        return true
    }
    public mutating func seal() { sealed = true }
}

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
    public mutating func replacement(current: String, selection: NSRange, text: String) -> NSRange? {
        guard current == expectedValue, selection == expectedSelection,
              let range = Range(ownedRange, in: current) else { return nil }
        let changedRange = ownedRange
        expectedValue.replaceSubrange(range, with: text)
        ownedRange.length = text.utf16.count
        expectedSelection = NSRange(location: ownedRange.location + ownedRange.length, length: 0)
        return changedRange
    }
}

public enum ShortcutAction { case start, stop, none }
public struct ShortcutGesture {
    private var pressedAt: TimeInterval?
    private var recordingAtPress = false
    private var held = false
    private var chord = false
    public init() {}
    public mutating func press(at time: TimeInterval, recording: Bool) {
        guard pressedAt == nil else { return }
        pressedAt = time
        recordingAtPress = recording
        held = false
        chord = false
    }
    public mutating func otherKey() -> ShortcutAction {
        chord = true
        let stop = held
        held = false
        return stop ? .stop : .none
    }
    public mutating func tick(at time: TimeInterval) -> ShortcutAction {
        guard let start = pressedAt, time - start >= 0.15, !held,
              !chord, !recordingAtPress else { return .none }
        held = true
        return .start
    }
    public mutating func release() -> ShortcutAction {
        guard pressedAt != nil else { return .none }
        pressedAt = nil
        if chord { return .none }
        return held || recordingAtPress ? .stop : .none
    }
}
