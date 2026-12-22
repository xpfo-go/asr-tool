import Foundation

public struct ASREvent: Decodable {
    public let type: String
    public let profile: String?
    public let utterance_count: UInt64?
    public let status: String?
    public let utterance_id: UInt64?
    public let revision: UInt32?
    public let text: String?
    public let reason: String?
    public let partial_review: Bool?
    let join_previous: Bool?
    let original_text: String?
    let review_text: String?
    let start: Double?
}

public struct DictationDifference {
    public let id: UInt64
    public let start: Double?
    public let topics: [String]
    public let streaming: String
    public let review: String
    public fileprivate(set) var result: String
    public var hasFactCue: Bool {
        topics.contains { ["数字", "币种", "日期或时长", "否定表达"].contains($0) }
    }

    fileprivate init?(id: UInt64, event: ASREvent, result: String) {
        func usable(_ text: String) -> Bool {
            text.utf8.count <= 8192 && text.rangeOfCharacter(from: .controlCharacters) == nil &&
                !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        }
        // The native JSON writer omits original_text for an empty streaming pass.
        let first = event.original_text ?? ""
        guard event.reason == "local_audio_review" || event.reason == "correction_rejected",
              let second = event.review_text, usable(second), first != second else { return nil }
        if result.isEmpty {
            guard event.reason == "correction_rejected", first.isEmpty else { return nil }
        } else {
            guard usable(first) else { return nil }
        }
        let topics = LightCorrection.reviewTopics(first, second, delivered: result)
        guard !topics.isEmpty else { return nil }
        self.id = id
        start = event.start.flatMap { $0 >= 0 && $0 < Double(Int.max) ? $0 : nil }
        self.topics = topics
        streaming = first
        review = second
        self.result = result
    }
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
        var joinPrevious = false
        var difference: DictationDifference?
        var display: String { corrected ?? raw }
    }
    private var utterances: [UInt64: Utterance] = [:]
    private var sealed = false
    private let protectAudioReview: Bool
    private let collectDifferences: Bool
    public init(protectAudioReview: Bool = false, collectDifferences: Bool = false) {
        self.protectAudioReview = protectAudioReview
        self.collectDifferences = collectDifferences
    }
    public var differences: [DictationDifference] {
        guard sealed && collectDifferences else { return [] }
        return utterances.keys.sorted().compactMap { key in
            guard let item = utterances[key], var difference = item.difference else { return nil }
            difference.result = item.display
            return difference
        }
    }
    public var rawText: String {
        utterances.keys.sorted().compactMap { utterances[$0]?.raw }
            .filter { !$0.isEmpty }.joined(separator: "\n")
    }
    public var text: String {
        var result = ""
        var previousUnchanged: UInt64?
        for id in utterances.keys.sorted() {
            guard let item = utterances[id], !item.display.isEmpty else { continue }
            // The token boundary applies only to the adjacent, unedited originals.
            let unchanged = item.corrected == nil || item.display.utf8.elementsEqual(item.raw.utf8)
            let join = item.joinPrevious && unchanged && previousUnchanged == id - 1
            if !result.isEmpty && !join { result.append("\n") }
            result.append(item.display)
            previousUnchanged = unchanged ? id : nil
        }
        return result
    }
    public mutating func receive(_ event: ASREvent, correctionEnabled: Bool) -> CorrectionTask? {
        guard !sealed, ["provisional", "revision", "final"].contains(event.type),
              let id = event.utterance_id, id > 0, let revision = event.revision,
              let source = event.text, source.utf8.count <= 65_536 else { return nil }
        var item = utterances[id] ?? Utterance()
        guard revision > item.revision, !item.final else { return nil }
        var raw = source.trimmingCharacters(in: .whitespacesAndNewlines)
        if protectAudioReview, event.reason == "local_audio_review", raw != item.raw,
           !LightCorrection.allowsAudioReview(item.raw, raw) {
            raw = item.raw
        }
        if raw != item.raw {
            item.raw = raw
            item.corrected = nil
            item.generation += 1
        }
        item.revision = revision
        item.joinPrevious = event.join_previous == true
        item.final = event.type == "final"
        if item.final && collectDifferences {
            item.difference = DictationDifference(id: id, event: event, result: item.display)
        }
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
    public mutating func correct(_ task: CorrectionTask, with text: String, cleanup: Bool = false) -> Bool {
        guard !sealed, var item = utterances[task.id], item.generation == task.generation,
              item.raw == task.text else { return false }
        let cleaned = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard LightCorrection.allows(item.raw, cleaned, cleanup: cleanup) else { return false }
        item.corrected = cleaned
        utterances[task.id] = item
        return true
    }
    public mutating func seal(discardDifferences: Bool = false) {
        sealed = true
        if discardDifferences && collectDifferences {
            for id in utterances.keys { utterances[id]?.difference = nil }
        }
    }
}
