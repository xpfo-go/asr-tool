import Foundation

/// Small, deterministic fixes remain available without a model server.
/// Canonicalize whole Latin terms only; never guess a homophone or a missing word.
public struct DictationCleanup {
    private let spellings: [String: String]
    private let terms: [String]
    private static let token = try! NSRegularExpression(pattern: #"(?<![\p{Latin}\p{Nd}_./@\-])\p{Latin}[\p{Latin}\p{Nd}]*(?![\p{Latin}\p{Nd}_/@\-]|\.\p{Latin})"#)
    private static let spacing = try! NSRegularExpression(pattern: #"(?<=\p{Han})[ \t]+(?=[，。！？、；：])|(?<=[，。！？、；：])[ \t]+(?=\p{Han})"#)
    private static let filler = try! NSRegularExpression(pattern: #"^(?:嗯|呃)[，,]\s*(?=\p{Han}{2})"#)

    public init(hotwords: [String]) {
        terms = hotwords
        spellings = Dictionary(hotwords.filter { $0.count > 1 }.map { ($0.lowercased(), $0) },
                               uniquingKeysWith: { first, _ in first })
    }
    public func apply(to source: String) -> String {
        guard source.utf8.count <= 16000 else { return source }
        var value = source
        for pattern in [Self.filler, Self.spacing] {
            value = pattern.stringByReplacingMatches(in: value, range: NSRange(value.startIndex..., in: value), withTemplate: "")
        }
        return restoringSpellings(in: value)
    }

    /// Apply after joining native stream fragments, so a split word is matched as a unit.
    public func restoringSpellings(in value: String) -> String {
        guard !spellings.isEmpty, value.utf8.count <= 65_536 else { return value }
        let result = NSMutableString(string: value)
        for token in Self.token.matches(in: value, range: NSRange(value.startIndex..., in: value)).reversed() {
            let word = result.substring(with: token.range)
            if let preferred = spellings[word.lowercased()] { result.replaceCharacters(in: token.range, with: preferred) }
        }
        return result as String
    }

    public func preservesTerms(in source: String, candidate: String) -> Bool {
        guard !terms.isEmpty else { return true }
        let before = source.lowercased(), after = candidate.lowercased()
        return terms.allSatisfy { term in
            let key = term.lowercased()
            return key.isEmpty || before.components(separatedBy: key).count == after.components(separatedBy: key).count
        }
    }
}
