import Foundation

enum LightCorrection {
    private static let quantities = try! NSRegularExpression(pattern: #"(?:[+\-负負]\s*)?(?:[¥$€£₹₩]\s*)?(?:[+\-]\s*)?\p{Nd}+(?:[.,:/\-]\p{Nd}+)*\s*[%‰]?|(?:[负負]\s*)?[零〇一二两兩三四五六七八九十百千万萬亿億壹贰貳叁參肆伍陆陸柒捌玖拾佰仟]+|(?<![a-z])(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|trillion|half|quarter|minus|plus|percent)(?![a-z])"#)
    private static let currencies = try! NSRegularExpression(pattern: #"""
        (?x)
        [¥$€£₹₩]
        | 人民币 | 人民幣 | 美元 | 欧元 | 歐元 | 英镑 | 英鎊 | 日元 | 日圆 | 日圓 | 港币 | 港幣 | 港元
        | (?<=[\p{Nd}零〇一二两兩三四五六七八九十百千万萬亿億壹贰貳叁參肆伍陆陸柒捌玖拾佰仟]) \s* 元
        | (?<!\p{Latin}) (?:usd|cny|rmb|eur|gbp|jpy|hkd|aud|cad|sgd|inr|krw|dollars?|cents?|euros?|pounds?\s+sterling|yen|yuan|rupees?) (?!\p{Latin})
        """#)
    private static let calendarAndDuration = try! NSRegularExpression(pattern: #"""
        (?x)
        (?:上|下|本|这|這)(?:个|個)?(?:月|(?:星期|礼拜|禮拜|周|週)(?:\s*[一二三四五六日天末])?)
        | 昨天 | 今天 | 明天 | 后天 | 後天 | 今年 | 去年 | 明年
        | (?<=[\p{Nd}零〇一二两兩三四五六七八九十百千万萬亿億]) \s*
          (?:年|个?月|個月|日|号|號|天|周|週|小时|小時|分钟|分鐘|秒钟|秒鐘|秒)
        | (?:星期|礼拜|禮拜|周|週) \s* [一二三四五六日天]
        | (?<!\p{Latin}) (?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?
          |aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?
          |today|tomorrow|yesterday|seconds?|minutes?|hours?|days?|weeks?|months?|years?) (?!\p{Latin})
        | (?<!\p{Latin}) (?:(?:last|this|next)\s+)?
          (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|week|month|year) (?!\p{Latin})
        """#)
    private static let dayPart = try! NSRegularExpression(pattern: #"""
        (?x)
        凌晨 | 早上 | 早晨 | 上午 | 中午 | 下午 | 晚上 | 今晚 | 明晚 | 昨晚 | 今早 | 明早
        | (?<!\p{Latin}) (?:morning|noon|afternoon|evening|tonight|midnight) (?!\p{Latin})
        """#)
    // Require a clock value so ordinary "I am" does not become a time.
    private static let clockTime = try! NSRegularExpression(pattern: #"""
        (?x)
        (?<![\p{Latin}\p{Nd}])
        (?:\p{Nd}{1,2}(?::\p{Nd}{2})?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)
        \s* [ap] \.? \s* m (?!\p{Latin})
        """#)
    private static let contractedStem = #"(?:ca|do|does|did|wo|would|should|could|must|is|are|was|were|has|have|had)n"#
    private static let negations = try! NSRegularExpression(pattern: #"(?<![a-z])(?:no|not|never|without|cannot|neither|nor|none|nothing|nobody|nowhere|[a-z]+n't|\#(contractedStem)t)(?![a-z])(?:\s+[a-z]+)?|[不没沒无無否未非勿莫毋][\p{Han}]{0,2}"#)
    private static let anchoredNegative = try! NSRegularExpression(
        pattern: #"(?<![a-z0-9])((?:i|we|you|he|she|it|they) +\#(contractedStem))'?t(?= +[a-z]+(?![a-z0-9]))"#)
    private static let chinese = try! NSRegularExpression(pattern: #"\p{Han}"#)
    private static let latinSpans = try! NSRegularExpression(pattern: #"\p{Latin}(?:[^\p{Han}]*\p{Latin})?"#)
    private static let nonLatin = try! NSRegularExpression(pattern: #"[^\p{Latin}]"#)
    private static let reasoningTags = try! NSRegularExpression(pattern: #"</?think\s*>"#)

    // Compare content after removing isolated hesitations and adjacent restarts.
    // Keep contextual words such as “那个项目” and “然后付款” intact.
    private static let fillers: Set<String> = ["嗯", "呃", "嗯嗯", "额", "那个", "就是", "um", "uh"]
    private static let anchors = try! NSRegularExpression(pattern: #"(?:那个|这个|这些|那些)(?=\p{Han})|今天|明天|后天|昨天|上午|下午|晚上|可能|也许|预计|建议|必须|如果|除非|才会|已经|同意|拒绝|取消|批准|通过|等待|延期|提前|增加|减少|至少|至多|公斤|千克|吨|公里|小时|分钟|(?<![a-z])(?:may|might|must|if|unless|approved|cancelled|today|tomorrow)(?![a-z])"#)

    private static let subjectTime = try! NSRegularExpression(
        pattern: #"^(我们|我|你们|你|他们|他|大家)(今天|明天|后天|昨天|上午|下午|晚上)"#)

    private static func content(_ text: String) -> String {
        var parts = [String]()
        for part in text.components(separatedBy: CharacterSet(charactersIn: "，,。！？!?；;\n")) {
            let word = part.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !word.isEmpty, !fillers.contains(word) else { continue }
            if let last = parts.last, last.count >= 2, word.hasPrefix(last) {
                parts.removeLast()
            }
            parts.append(word)
        }
        let joined = parts.joined(separator: " ")
        return subjectTime.stringByReplacingMatches(in: joined, range: NSRange(joined.startIndex..., in: joined),
                                                     withTemplate: "$2$1")
    }

    static func allows(_ original: String, _ candidate: String, cleanup: Bool = false) -> Bool {
        let cleaned = candidate.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleaned.isEmpty, cleaned.count <= original.count * 2 + 20,
              !cleaned.unicodeScalars.contains(where: { $0.value < 32 && $0 != "\n" && $0 != "\t" })
        else { return false }
        if original == cleaned { return true }

        let source = normalized(original)
        let proposed = normalized(cleaned)
        guard preservesFacts(source, proposed) else { return false }
        if chinese.firstMatch(in: source, range: NSRange(source.startIndex..., in: source)) != nil {
            let spokenLatinSpans = normalizedLatinSpans(source)
            if !spokenLatinSpans.isEmpty, spokenLatinSpans != normalizedLatinSpans(proposed) {
                return false
            }
        }

        if cleanup && matches(anchors, source) != matches(anchors, proposed) { return false }
        let input = cleanup ? content(source) : source
        let output = cleanup ? content(proposed) : proposed
        let before = Array(input.unicodeScalars.filter { CharacterSet.alphanumerics.contains($0) })
        let after = Array(output.unicodeScalars.filter { CharacterSet.alphanumerics.contains($0) })
        guard before.count <= 4000, after.count <= 4000 else { return false }
        if cleanup && (before.isEmpty || after.isEmpty) { return false }
        if before == after { return true }
        // Residual unexplained edits still need a bound. This is not a quality score.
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

    // Independent acoustic recognition may repair English wording. Keep the
    // same fact checks as text correction without locking every Latin word.
    static func allowsAudioReview(_ original: String, _ candidate: String) -> Bool {
        guard !original.isEmpty, !candidate.isEmpty,
              !candidate.unicodeScalars.contains(where: { $0.value < 32 }) else { return false }
        let source = normalized(original)
        let proposed = normalized(candidate)
        if preservesFacts(source, proposed, audioReview: true) { return true }
        // Only the first acoustic pass can omit an apostrophe. Require the
        // same pronoun here and the same following word in preservesFacts.
        let restored = anchoredNegative.stringByReplacingMatches(
            in: source, range: NSRange(source.startIndex..., in: source), withTemplate: "$1't")
        return restored != source &&
            matches(anchoredNegative, restored) == matches(anchoredNegative, proposed) &&
            preservesFacts(restored, proposed, audioReview: true)
    }

    private static func clockTimes(_ text: String) -> [String] {
        matches(clockTime, text).map { $0.replacingOccurrences(of: ".", with: "") }
    }

    // Do not put a caption break next to a number, unit, date or negation.
    static func protectsSubtitleWord(_ word: Substring) -> Bool {
        let text = normalized(String(word))
        let range = NSRange(text.startIndex..., in: text)
        return [quantities, currencies, calendarAndDuration, dayPart, clockTime, negations].contains {
            $0.firstMatch(in: text, range: range) != nil
        }
    }

    // Keep the position of a spoken point between quantities. Comparing
    // numbers alone conflates "three point five" with "three to five".
    private static func quantityTokens(_ text: String) -> [String] {
        let value = text as NSString
        var tokens = [String]()
        var previousEnd: Int?
        for match in quantities.matches(in: text, range: NSRange(location: 0, length: value.length)) {
            if let start = previousEnd {
                let gap = NSRange(location: start, length: match.range.location - start)
                let separator = value.substring(with: gap).trimmingCharacters(in: .whitespacesAndNewlines)
                if separator == "点" || separator == "點" || separator == "point" {
                    tokens.append(".")
                }
            }
            tokens.append(value.substring(with: match.range).filter { !$0.isWhitespace })
            previousEnd = NSMaxRange(match.range)
        }
        return tokens
    }

    private static func preservesFacts(_ source: String, _ proposed: String, audioReview: Bool = false) -> Bool {
        // A second listen can recover a missing day part. Never let it remove
        // or replace an existing one, or let text cleanup infer one.
        let parts = matches(dayPart, source)
        guard (audioReview && parts.isEmpty) || parts == matches(dayPart, proposed) else { return false }
        return quantityTokens(source) == quantityTokens(proposed) &&
              matches(currencies, source) == matches(currencies, proposed) &&
              matches(calendarAndDuration, source) == matches(calendarAndDuration, proposed) &&
              clockTimes(source) == clockTimes(proposed) &&
              matches(negations, source) == matches(negations, proposed) &&
              matches(reasoningTags, source) == matches(reasoningTags, proposed)
    }

    // Read-only hints for comparing two independent recognitions. These
    // categories never authorize a replacement or change correction policy.
    private static let englishWord = try! NSRegularExpression(pattern: #"[a-z]+(?:'[a-z]+)*"#)
    static func reviewTopics(_ first: String, _ second: String, delivered: String) -> [String] {
        let source = normalized(first), proposed = normalized(second)
        func differs(_ pattern: NSRegularExpression) -> Bool {
            matches(pattern, source) != matches(pattern, proposed)
        }
        var topics = [String]()
        func restore(_ text: String) -> String {
            anchoredNegative.stringByReplacingMatches(
                in: text, range: NSRange(text.startIndex..., in: text), withTemplate: "$1't")
        }
        let a = restore(source), b = restore(proposed)
        if matches(negations, a) != matches(negations, b) ||
            matches(anchoredNegative, a) != matches(anchoredNegative, b) {
            topics.append("否定表达")
        }
        if differs(currencies) { topics.append("币种") }
        if differs(calendarAndDuration) || differs(dayPart) || clockTimes(source) != clockTimes(proposed) {
            topics.append("日期或时长")
        }
        if quantityTokens(source) != quantityTokens(proposed) { topics.append("数字") }
        let longest = max(matches(englishWord, source).count, matches(englishWord, proposed).count)
        if longest - matches(englishWord, normalized(delivered)).count >= 2 {
            topics.append("英文可能遗漏")
        }
        // A lone sound or English word on silence is weak evidence. Keep
        // explicit fact cues, longer English and multi-character Han speech.
        if first.isEmpty && delivered.isEmpty {
            let range = NSRange(proposed.startIndex..., in: proposed)
            if !topics.isEmpty || chinese.numberOfMatches(in: proposed, range: range) >= 2 {
                topics.insert("可能漏段", at: 0)
            }
        }
        return topics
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
