import Foundation

public struct FactCheck: Codable {
    public struct Clip: Codable {
        public let start_ms: Int64
        public let end_ms: Int64
    }

    public let kinds: [String]
    public let primary: String
    public let alternate: String
    public let compared_document_id: String?
    public let clip: Clip?
}

public struct MeetingParagraph {
    public enum Timing: String, Codable { case estimated, approximate }

    public let id: Int
    public let start: Double
    public var end: Double
    public let speaker: String?
    public let overlap: Bool
    public var text: String
    public internal(set) var speakerHint: String? = nil
    var cleanupRejected = false
    public internal(set) var originalText: String? = nil
    public internal(set) var languageAlternative: String? = nil
    public internal(set) var factChecks: [FactCheck] = []
    public internal(set) var timing: Timing = .approximate

    public func reviewingCorrection(_ candidate: String, cleanup: Bool) -> Self {
        var result = self
        if LightCorrection.allows(text, candidate, cleanup: cleanup) {
            result.text = candidate.trimmingCharacters(in: .whitespacesAndNewlines)
        } else {
            result.cleanupRejected = true
        }
        return result
    }

    public var speakerLabels: [String] {
        var labels = speaker.map { ["说话人 " + $0.replacingOccurrences(of: "speaker_", with: "")] } ?? []
        if overlap { labels.append("重叠发言") }
        return labels.isEmpty ? ["说话人不确定"] : labels
    }
}

public struct MeetingDocument {
    private struct MismatchedParagraphIDs: Error {}
    private struct LanguageCheck: Codable {
        struct Original: Codable {
            struct Result: Codable {
                let text: String
            }
            let start, end: Double
            let result: Result
        }
        let start, end: Double
        let replaced: Bool
        let original: Original?
        let error: String?
        let preview_han, candidate_trigrams, shared_trigrams: Int?
    }

    public struct LanguageReplacement {
        public let start, end: Double
        public let previousText: String
    }

    private struct FactReview: Codable {
        let model: String
        let count: Int
        let compared_document_id: String?
        let added: Int?
    }
    private struct Source: Codable {
        struct Recording: Codable {
            let sha256: String
            let file_name: String?
            let audio_start_ms: Int64?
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
            let speaker_hint: String?
            let original_text: String?
            let language_alternative: String?
            let fact_checks: [FactCheck]?
        }
        let segments: [Segment]?
        let paragraphs: [Paragraph]?
        let duration: Double?
        let speakers_available: Bool?
        let source: Recording?
        let correction_fallback: Bool?
        let warnings: [String]?
        let primary_text: String?
        let language_checks: [LanguageCheck]?
        let fact_review: FactReview?
        let text: String?
    }
    public var paragraphs: [MeetingParagraph]
    public let sourceSHA256: String?
    public let recordingName: String?
    public let audioStartMS: Int64?
    public let correctionFallback: Bool
    private let warnings: [String]?
    private let primaryText: String?
    private let languageChecks: [LanguageCheck]?
    public let languageReplacements: [LanguageReplacement]
    private let factReview: FactReview?
    public var factReviewCount: Int? { factReview?.count }
    public var comparisonCount: Int? { factReview?.added }
    public var comparisonID: String? { factReview?.compared_document_id }
    public var factReviewUnavailable: Bool { warnings?.contains("fact_review_unavailable") == true }
    public var speakerAnalysisUnavailable: Bool { warnings?.contains("speaker_analysis_unavailable") == true }
    public var overlapReviewUnavailable: Bool { warnings?.contains("overlap_review_unavailable") == true }
    public var languageCheckUnavailable: Bool { warnings?.contains("language_check_unavailable") == true }

    /// Index each listening clip by the paragraph that begins the interruption.
    /// Unknown speakers and single-track warnings retain ordinary paragraph playback.
    public var interruptionClips: [Int: Range<Double>] {
        guard let duration, duration.isFinite, duration > 0 else { return [:] }
        var events: [(time: Double, delta: Int, speaker: String, id: Int)] = []
        for p in paragraphs where p.overlap && p.end > p.start && p.end <= duration + 0.001 {
            guard let speaker = p.speaker, !speaker.isEmpty else { continue }
            events.append((p.start, 1, speaker, p.id))
            events.append((p.end, -1, speaker, p.id))
        }
        events.sort { ($0.time, $0.delta, $0.id) < ($1.time, $1.delta, $1.id) }
        var active: [String: Int] = [:]
        var clips: [Int: Range<Double>] = [:]
        var previous: Int?
        var start: (time: Double, id: Int)?
        for event in events {
            active[event.speaker, default: 0] += event.delta
            if active[event.speaker] == 0 { active.removeValue(forKey: event.speaker) }
            if active.count >= 2 {
                if start == nil { start = (event.time, event.id) }
            } else if let first = start {
                let left = max(Double(audioStartMS ?? 0) / 1000, first.time - 1.5)
                let right = min(duration, event.time + 1.5)
                if let previous, let last = clips[previous], left <= last.upperBound {
                    clips[previous] = last.lowerBound..<right
                } else {
                    clips[first.id] = left..<right
                    previous = first.id
                }
                start = nil
            }
        }
        return clips
    }

    private let speakers: Bool
    public var showsSpeakerLabels: Bool {
        speakers || paragraphs.contains { $0.speaker != nil || $0.overlap }
    }
    public let hasParagraphIDs: Bool
    public let duration: Double?
    public init(data: Data) throws {
        let source = try JSONDecoder().decode(Source.self, from: data)
        hasParagraphIDs = source.paragraphs != nil
        sourceSHA256 = source.source?.sha256
        recordingName = source.source?.file_name
        correctionFallback = source.correction_fallback ?? false
        warnings = source.warnings
        factReview = source.fact_review
        duration = source.duration
        primaryText = source.primary_text
        languageChecks = source.language_checks
        audioStartMS = source.source?.audio_start_ms
        let offset = audioStartMS ?? 0
        guard offset >= 0, offset == 0 || (source.paragraphs != nil && Double(offset) < (source.duration ?? 0) * 1000) else {
            throw DecodingError.dataCorrupted(.init(codingPath: [], debugDescription: "Invalid audio start"))
        }
        var previousEnd = Double(offset) / 1000
        languageReplacements = try (source.language_checks ?? []).compactMap { check in
            guard let duration = source.duration, previousEnd <= check.start, check.start < check.end,
                  check.end <= duration else {
                throw DecodingError.dataCorrupted(.init(codingPath: [], debugDescription: "Invalid language check interval"))
            }
            previousEnd = check.end
            guard check.replaced else { return nil }
            guard let original = check.original, original.start == check.start, original.end == check.end,
                  !original.result.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
                throw DecodingError.dataCorrupted(.init(codingPath: [], debugDescription: "Invalid original language window"))
            }
            return LanguageReplacement(start: (check.start * 1000).rounded() / 1000,
                                       end: (check.end * 1000).rounded() / 1000,
                                       previousText: original.result.text)
        }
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
                guard paragraph.id == index, paragraph.start_ms >= offset,
                      paragraph.end_ms >= paragraph.start_ms,
                      Double(paragraph.end_ms) <= (duration * 1_000).rounded(),
                      !paragraph.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
                    throw DecodingError.dataCorrupted(.init(codingPath: [],
                        debugDescription: "Invalid transcript paragraph at index \(index)"))
                }
                for check in paragraph.fact_checks ?? [] {
                    guard let clip = check.clip else { continue }
                    guard clip.start_ms >= offset, clip.end_ms > clip.start_ms,
                          clip.end_ms - clip.start_ms <= 20000,
                          Double(clip.end_ms) <= (duration * 1000).rounded(),
                          clip.start_ms < paragraph.end_ms, clip.end_ms > paragraph.start_ms else {
                        throw DecodingError.dataCorrupted(.init(codingPath: [],
                            debugDescription: "Invalid fact clip at paragraph \(index)"))
                    }
                }
                if let hint = paragraph.speaker_hint {
                    guard paragraph.overlap, paragraph.speaker == nil,
                          hint.wholeMatch(of: #/speaker_[1-9][0-9]*/#) != nil else {
                        throw DecodingError.dataCorrupted(.init(codingPath: [],
                            debugDescription: "Invalid speaker hint at paragraph \(index)"))
                    }
                }
                return MeetingParagraph(id: paragraph.id, start: Double(paragraph.start_ms) / 1_000,
                                        end: Double(paragraph.end_ms) / 1_000, speaker: paragraph.speaker,
                                        overlap: paragraph.overlap, text: paragraph.text,
                                        speakerHint: paragraph.speaker_hint,
                                        originalText: paragraph.original_text,
                                        languageAlternative: paragraph.language_alternative,
                                        factChecks: paragraph.fact_checks ?? [], timing: paragraph.timing)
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
                    throw MismatchedParagraphIDs()
                }
                for (index, edit) in zip(offset..<end, edits) {
                    if edit.cleanupRejected { fallback = true }
                    if edit.text != paragraphs[index].text {
                        document.paragraphs[index].originalText = paragraphs[index].originalText ?? paragraphs[index].text
                        document.paragraphs[index].text = edit.text
                    }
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
                                    overlap: paragraph.overlap, timing: paragraph.timing, text: paragraph.text,
                                    speaker_hint: paragraph.speakerHint,
                                    original_text: paragraph.originalText,
                                    language_alternative: paragraph.languageAlternative,
                                    fact_checks: paragraph.factChecks.isEmpty ? nil : paragraph.factChecks)
        }
        let archive = Source(segments: nil, paragraphs: published, duration: duration, speakers_available: speakers,
                             source: .init(sha256: sourceSHA256, file_name: recordingName, audio_start_ms: audioStartMS),
                             correction_fallback: correctionFallback,
                             warnings: warnings, primary_text: primaryText, language_checks: languageChecks,
                             fact_review: factReview,
                             text: published.map(\.text).joined(separator: "\n"))
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        return try encoder.encode(archive)
    }

    private static func isRecordingName(_ name: String) -> Bool {
        !name.isEmpty && name != "." && name != ".." && !name.contains("/") && !name.utf8.contains(0)
    }
    public var text: String {
        let includeSpeakers = showsSpeakerLabels
        return paragraphs.map { paragraph in
            guard includeSpeakers else { return paragraph.text }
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
