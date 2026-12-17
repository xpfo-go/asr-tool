import Foundation

enum LightCorrection {
    private static let quantities = try! NSRegularExpression(pattern: #"(?:[¥$€£])?[+\-−]?\p{Nd}+(?:[.,:/\-]\p{Nd}+)*\s*[%‰]?|[零〇一二两兩三四五六七八九十百千万萬亿億壹贰貳叁參肆伍陆陸柒捌玖拾佰仟]+|(?<![a-z])(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|trillion|half|quarter|minus|plus|percent)(?![a-z])"#)
    private static let currencies = try! NSRegularExpression(pattern: #"""
        (?x)
        [¥$€£₹₩]
        | 人民币 | 人民幣 | 美元 | 欧元 | 歐元 | 英镑 | 英鎊 | 日元 | 日圆 | 日圓 | 港币 | 港幣 | 港元
        | (?<=[\p{Nd}零〇一二两兩三四五六七八九十百千万萬亿億壹贰貳叁參肆伍陆陸柒捌玖拾佰仟]) \s* 元
        | (?<!\p{Latin}) (?:usd|cny|rmb|eur|gbp|jpy|hkd|aud|cad|sgd|inr|krw|dollars?|euros?|pounds?\s+sterling|yen|yuan|rupees?) (?!\p{Latin})
        """#)
    private static let weekdays = try! NSRegularExpression(pattern: #"""
        (?x)
        (?:星期|礼拜|禮拜|周|週) \s* [一二三四五六日天]
        | (?<!\p{Latin}) (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday) (?!\p{Latin})
        """#)
    private static let negations = try! NSRegularExpression(pattern: #"(?<![a-z])(?:no|not|never|without|cannot|neither|nor|none|nothing|nobody|nowhere|[a-z]+n't)(?![a-z])(?:\s+[a-z]+)?|[不没沒无無否未非勿莫毋][\p{Han}]{0,2}"#)
    private static let chinese = try! NSRegularExpression(pattern: #"\p{Han}"#)
    private static let latinSpans = try! NSRegularExpression(pattern: #"\p{Latin}(?:[^\p{Han}]*\p{Latin})?"#)
    private static let nonLatin = try! NSRegularExpression(pattern: #"[^\p{Latin}]"#)
    private static let reasoningTags = try! NSRegularExpression(pattern: #"</?think\s*>"#)

    static func allows(_ original: String, _ candidate: String) -> Bool {
        let cleaned = candidate.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleaned.isEmpty, cleaned.count <= original.count * 2 + 20,
              !cleaned.unicodeScalars.contains(where: { $0.value < 32 && $0 != "\n" && $0 != "\t" })
        else { return false }
        if original == cleaned { return true }

        let source = normalized(original)
        let proposed = normalized(cleaned)
        guard matches(quantities, source) == matches(quantities, proposed),
              matches(currencies, source) == matches(currencies, proposed),
              matches(weekdays, source) == matches(weekdays, proposed),
              matches(negations, source) == matches(negations, proposed),
              matches(reasoningTags, source) == matches(reasoningTags, proposed)
        else { return false }
        if chinese.firstMatch(in: source, range: NSRange(source.startIndex..., in: source)) != nil {
            let spokenLatinSpans = normalizedLatinSpans(source)
            if !spokenLatinSpans.isEmpty, spokenLatinSpans != normalizedLatinSpans(proposed) {
                return false
            }
        }

        let before = Array(source.unicodeScalars.filter { CharacterSet.alphanumerics.contains($0) })
        let after = Array(proposed.unicodeScalars.filter { CharacterSet.alphanumerics.contains($0) })
        guard before.count <= 4000, after.count <= 4000 else { return false }
        let limit = max(before.count, after.count) / 4
        guard abs(before.count - after.count) <= limit else { return false }

        var distance = Array(0...after.count)
        for (i, character) in before.enumerated() {
            var diagonal = distance[0]
            distance[0] = i + 1
            for j in after.indices {
                let previous = distance[j + 1]
                let substitution = diagonal + (character == after[j] ? 0 : 1)
                distance[j + 1] = min(distance[j] + 1, previous + 1, substitution)
                diagonal = previous
            }
        }
        return distance[after.count] <= limit
    }

    private static func normalized(_ text: String) -> String {
        text.folding(options: [.widthInsensitive, .caseInsensitive], locale: Locale(identifier: "en_US_POSIX"))
            .replacingOccurrences(of: "’", with: "'")
            .replacingOccurrences(of: "−", with: "-")
    }

    private static func normalizedLatinSpans(_ text: String) -> [String] {
        matches(latinSpans, text).map { span in
            nonLatin.stringByReplacingMatches(in: span, range: NSRange(span.startIndex..., in: span),
                                              withTemplate: "")
        }
    }

    private static func matches(_ pattern: NSRegularExpression, _ text: String) -> [String] {
        let value = text as NSString
        return pattern.matches(in: text, range: NSRange(location: 0, length: value.length)).map {
            value.substring(with: $0.range).filter { !$0.isWhitespace }
        }
    }
}
