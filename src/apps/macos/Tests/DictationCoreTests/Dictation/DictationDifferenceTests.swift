import XCTest
@testable import DictationCore

final class DictationDifferenceTests: XCTestCase {
    private func event(_ id: Int, _ first: String, _ second: String, type: String = "final",
                       reason: String = "correction_rejected", text: String? = nil) throws -> ASREvent {
        let data = try JSONSerialization.data(withJSONObject: [
            "type": type, "utterance_id": id, "revision": type == "final" ? 3 : 1,
            "text": text ?? first, "original_text": first, "review_text": second,
            "reason": reason, "start": 12.5
        ])
        return try JSONDecoder().decode(ASREvent.self, from: data)
    }

    func testAlternatesNeverEnterTextOrCorrectionAndAppearOnlyAfterSeal() throws {
        var transcript = Transcript(protectAudioReview: true, collectDifferences: true)
        let first = "下周三安排发货"
        let other = "下周五不安排发货"
        let task = try XCTUnwrap(transcript.receive(event(1, first, other), correctionEnabled: true))
        XCTAssertEqual(task.text, first)
        XCTAssertTrue(transcript.correct(task, with: first + "。"))
        let next = try XCTUnwrap(transcript.receive(event(2, "金额 20 USD", "金额 30 EUR"), correctionEnabled: true))
        XCTAssertEqual(next.context, [first + "。"])
        XCTAssertTrue(transcript.differences.isEmpty)
        transcript.seal()
        XCTAssertEqual(transcript.differences.map(\.id), [1, 2])
        let difference = try XCTUnwrap(transcript.differences.first)
        XCTAssertEqual(difference.start, 12.5)
        XCTAssertEqual(difference.result, first + "。")
        XCTAssertEqual(difference.review, other)
        XCTAssertTrue(difference.topics.contains("日期或时长"))
        XCTAssertTrue(difference.topics.contains("否定表达"))
        XCTAssertEqual(transcript.differences.last?.topics, ["币种", "数字"])
        XCTAssertEqual(transcript.text, first + "。\n金额 20 USD")
        XCTAssertEqual(transcript.rawText, first + "\n金额 20 USD")
    }

    func testKeepBothSourcesOnPartialReviewAndReportMissingEnglishInEitherDirection() throws {
        var t = Transcript(protectAudioReview: true, collectDifferences: true)
        _ = try t.receive(event(1, "邮件收到", "", type: "provisional", reason: "endpoint"),
                          correctionEnabled: false)
        _ = try t.receive(event(2, "发给 SALES TEAM", "", type: "provisional", reason: "endpoint"),
                          correctionEnabled: false)
        _ = try t.receive(event(2, "发给 SALES TEAM", "发给销售组", reason: "local_audio_review",
                                text: "发给销售组"), correctionEnabled: false)
        _ = try t.receive(event(1, "邮件收到", "邮件收到了，I don't agree.", reason: "local_audio_review",
                                text: "邮件收到了。"), correctionEnabled: false)
        _ = try t.receive(event(1, "邮件收到", "无效重复"), correctionEnabled: false)
        t.seal()
        XCTAssertEqual(t.differences.map(\.id), [1, 2])
        XCTAssertEqual(t.differences.first?.streaming, "邮件收到")
        XCTAssertEqual(t.differences.first?.review, "邮件收到了，I don't agree.")
        XCTAssertEqual(t.differences.first?.result, "邮件收到了。")
        XCTAssertEqual(t.differences.first?.topics, ["否定表达", "英文可能遗漏"])
        XCTAssertEqual(t.differences.last?.topics, ["英文可能遗漏"])
    }

    func testNoNoticeForRecoveredWordsApostropheRepairOrUnavailableReview() throws {
        var t = Transcript(protectAudioReview: true, collectDifferences: true)
        _ = try t.receive(event(2, "会议结束", "", type: "provisional", reason: "endpoint"),
                          correctionEnabled: false)
        for e in try [event(1, "I DONT AGREE", "I don’t agree."),
                      event(2, "会议结束", "会议结束 thank you", reason: "local_audio_review",
                            text: "会议结束 thank you"),
                      event(3, "3元", "5元", type: "revision"),
                      event(4, "3元", "5元", reason: "review_failed"),
                      event(5, "3元", "5元\n另起一行"), event(6, "3元", ""),
                      event(7, "3元", String(repeating: "2", count: 8193))] {
            _ = t.receive(e, correctionEnabled: false)
        }
        t.seal()
        XCTAssertTrue(t.differences.isEmpty)
        XCTAssertTrue(t.text.contains("会议结束 thank you"))
    }

    func testEmptyEndpointWithRejectedReviewIsVisibleOnlyAfterStop() throws {
        var t = Transcript(protectAudioReview: true, collectDifferences: true)
        // The native writer omits original_text when the streaming pass was empty.
        let json = #"{"type":"final","utterance_id":1,"revision":2,"start":31.2,"text":"","review_text":"本月不付 50 元。","reason":"correction_rejected"}"#
        let incoming = try JSONDecoder().decode(ASREvent.self, from: Data(json.utf8))
        XCTAssertNil(t.receive(incoming, correctionEnabled: true))
        XCTAssertTrue(t.text.isEmpty && t.rawText.isEmpty && t.differences.isEmpty)
        t.seal()
        let gap = try XCTUnwrap(t.differences.first)
        XCTAssertEqual(gap.start, 31.2)
        XCTAssertTrue(gap.result.isEmpty && gap.streaming.isEmpty)
        XCTAssertEqual(gap.review, "本月不付 50 元。")
        XCTAssertEqual(gap.topics, ["可能漏段", "否定表达", "币种", "日期或时长", "数字"])
        XCTAssertTrue(t.text.isEmpty && t.rawText.isEmpty)
    }

    func testMissingPhrasesStayOutOfCorrectionContextAndCanBeDiscarded() throws {
        var t = Transcript(protectAudioReview: true, collectDifferences: true)
        for e in try [event(3, "", "嗯。"), event(4, "", "I'm."), event(5, "", "   "),
                      event(6, "", "取消合同", reason: "review_deadline"),
                      event(7, "", "删除合同", reason: "review_failed"),
                      event(8, "", "多行\n候选"), event(9, "", String(repeating: "中", count: 3000)),
                      event(10, "", "单独的词", reason: "local_audio_review"),
                      event(11, "", "没有原稿", text: "已有正文"),
                      event(12, "", "讨论预算"), event(13, "", "send the contract")] {
            _ = t.receive(e, correctionEnabled: true)
        }
        let next = try XCTUnwrap(t.receive(event(14, "后文", "后文"), correctionEnabled: true))
        XCTAssertEqual(next.context.filter { !$0.isEmpty }, ["已有正文"])
        t.seal()
        XCTAssertEqual(t.differences.map(\.id), [12, 13])
        XCTAssertEqual(t.differences.last?.topics, ["可能漏段", "英文可能遗漏"])
        XCTAssertEqual(t.text, "已有正文\n后文")
        t.seal(discardDifferences: true)
        XCTAssertTrue(t.differences.isEmpty)
    }

    func testOptOutAndInterruptedSessionDiscardEvenLateAlternates() throws {
        let input = try event(1, "预算 30", "预算 60")
        var standard = Transcript(protectAudioReview: true)
        _ = standard.receive(input, correctionEnabled: false)
        standard.seal()
        XCTAssertTrue(standard.differences.isEmpty)
        var t = Transcript(protectAudioReview: true, collectDifferences: true)
        _ = t.receive(input, correctionEnabled: false)
        t.seal(discardDifferences: true)
        _ = try t.receive(event(2, "下午", "明天"), correctionEnabled: false)
        t.seal()
        XCTAssertTrue(t.differences.isEmpty)
        XCTAssertEqual(t.text, "预算 30")
    }
}
