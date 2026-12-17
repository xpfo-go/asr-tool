import XCTest
@testable import DictationCore

final class DictationCoreTests: XCTestCase {
    private func event(_ type: String, id: Int = 1, revision: Int, text: String, reason: String = "") throws -> ASREvent {
        let data = try JSONSerialization.data(withJSONObject: ["type": type, "utterance_id": id,
            "revision": revision, "text": text, "reason": reason])
        return try JSONDecoder().decode(ASREvent.self, from: data)
    }
    func testStaleCorrectionCannotReplaceNewASR() throws {
        var transcript = Transcript()
        let old = try XCTUnwrap(transcript.receive(event("provisional", revision: 1, text: "项目近度", reason: "endpoint"), correctionEnabled: true))
        let new = try XCTUnwrap(transcript.receive(event("final", revision: 2, text: "项目进度"), correctionEnabled: true))
        XCTAssertFalse(transcript.correct(old, with: "旧结果"))
        XCTAssertTrue(transcript.correct(new, with: "项目进度。"))
        _ = try transcript.receive(event("provisional", revision: 100, text: "迟到"), correctionEnabled: true)
        XCTAssertEqual(transcript.text, "项目进度。")
        transcript.seal()
        XCTAssertFalse(transcript.correct(new, with: "已结束"))
    }
    func testStreamingDoesNotRequestUntilEndpointOrFinal() throws {
        var transcript = Transcript()
        XCTAssertNil(try transcript.receive(event("provisional", revision: 1, text: "你好"), correctionEnabled: true))
        XCTAssertNotNil(try transcript.receive(event("provisional", revision: 2, text: "你好", reason: "endpoint"), correctionEnabled: true))
        XCTAssertNil(try transcript.receive(event("final", revision: 3, text: "你好"), correctionEnabled: true))
        XCTAssertNil(try transcript.receive(event("final", id: 2, revision: 1, text: "不开网络"), correctionEnabled: false))
    }
    func testTextCorrectionPreservesFactsInLiveAndMeetingResults() throws {
        let edits = [
            ("不要付款 500 元。", "付款 5000 元。"),
            ("Please do not approve the payment today.", "Please approve the payment today."),
            ("We can’t ship today.", "We can ship today."),
            ("No payment today. Ship the order.", "Payment today. No ship the order."),
            ("The payment is five hundred dollars.", "The payment is six hundred dollars."),
            ("这次预算是 500 美元，请按原计划执行。", "这次预算是 500 欧元，请按原计划执行。"),
            ("The final payment is five hundred dollars this week.", "The final payment is five hundred euros this week."),
            ("这笔费用是 500 元，请晚上确认。", "这笔费用是 500，请晚上确认。"),
            ("The refund is 500 INR and has already been approved.", "The refund is 500 GBP and has already been approved."),
            ("请在周三之前把版本发给客户。", "请在周五之前把版本发给客户。"),
            ("Please confirm the shipment on Monday this week.", "Please confirm the shipment on Sunday this week."),
            ("温度为 −２.５ 度。", "温度为 ２.５ 度。"),
            ("发货日期是 2026-12-16。", "发货日期是 2026-12-17。"),
            ("费用是壹佰元。", "费用是壹仟元。"),
            ("金额是 50%。", "金额是 50。"),
            ("那另外一个我的观点是说这个bed time 是不是一定要像你刚刚说的是吃饭完之后呢",
             "那另外一个我的观点是说这个睡前时间是不是一定要像你刚刚说的是吃饭完之后呢"),
            ("请在文档里保留本次 Project Alpha 的完整名称和负责人。", "请在文档里保留本次 Project Beta 的完整名称和负责人。"),
            ("We approved the order.", "We cancelled the order and will issue a refund."),
        ]
        for (original, candidate) in edits {
            var transcript = Transcript()
            let task = try XCTUnwrap(transcript.receive(event("final", revision: 1, text: original), correctionEnabled: true))
            XCTAssertFalse(transcript.correct(task, with: candidate), "\(original) → \(candidate)")
            XCTAssertEqual(transcript.text, original)
            XCTAssertFalse(MeetingDocument.isLightEdit(original, candidate), "\(original) → \(candidate)")
        }
    }
    func testLightEditsCanRepairTerminologyAndPunctuation() throws {
        let edits = [
            ("嗯，费用是 500 元", "费用是 500 元。"),
            ("We can’t approve the cicle change", "We can't approve the cycle change."),
            ("预算是 １００ 元", "预算是 100 元。"),
            ("预计在周 三复核五百美元的费用", "预计在周三复核五百美元的费用。"),
            ("We expect a 500 usd refund on monday", "We expect a 500 USD refund on Monday."),
            ("但是要有这个BED time 的存", "但是要有这个 bedtime 的存"),
            ("请在 review 之前记下空车载动。", "请在 review 之前记下空车载重。"),
        ]
        for (original, candidate) in edits {
            var transcript = Transcript()
            let task = try XCTUnwrap(transcript.receive(event("final", revision: 1, text: original), correctionEnabled: true))
            XCTAssertTrue(transcript.correct(task, with: candidate), "\(original) → \(candidate)")
            XCTAssertEqual(transcript.text, candidate)
            XCTAssertTrue(MeetingDocument.isLightEdit(original, candidate), "\(original) → \(candidate)")
        }
    }
    func testReasoningMarkupCannotBeInsertedIntoTranscript() throws {
        let original = "My name is Liu Shu and my English name is"
        let candidate = "<think>\n\n</think>\n\nMy name is Liu Shu and my English name is."
        var transcript = Transcript()
        let task = try XCTUnwrap(transcript.receive(event("final", revision: 1, text: original), correctionEnabled: true))
        XCTAssertFalse(transcript.correct(task, with: candidate))
        XCTAssertEqual(transcript.text, original)
        XCTAssertFalse(MeetingDocument.isLightEdit(original, candidate))
        XCTAssertTrue(MeetingDocument.isLightEdit("Use <think> in the example.", "Use <think> in the example."))
        XCTAssertFalse(MeetingDocument.isLightEdit(original, "<THINK >" + original))
        XCTAssertFalse(MeetingDocument.isLightEdit(original, original + "</think>"))
        XCTAssertTrue(MeetingDocument.isLightEdit("Use <think> in this example", "Use <think> in this example."))
    }
    func testOrderedParagraphsAndContext() throws {
        var transcript = Transcript()
        _ = try transcript.receive(event("final", id: 2, revision: 1, text: "第二段"), correctionEnabled: false)
        _ = try transcript.receive(event("final", revision: 1, text: "第一段"), correctionEnabled: false)
        let task = try XCTUnwrap(transcript.receive(event("final", id: 3, revision: 1, text: "第三段"), correctionEnabled: true))
        XCTAssertEqual(task.context, ["第一段", "第二段"])
        XCTAssertEqual(transcript.text, "第一段\n第二段\n第三段")
        XCTAssertFalse(transcript.correct(task, with: ""))
        XCTAssertFalse(transcript.correct(task, with: "\u{0}bad"))
    }
    func testUTF16OwnedRangeAndUserEditProtection() throws {
        var anchor = try XCTUnwrap(InsertionAnchor(value: "前🙂后", selection: NSRange(location: 3, length: 0)))
        XCTAssertEqual(anchor.replacement(current: "前🙂后", selection: NSRange(location: 3, length: 0), text: "语音"), NSRange(location: 3, length: 0))
        XCTAssertEqual(anchor.expectedValue, "前🙂语音后")
        XCTAssertEqual(anchor.replacement(current: anchor.expectedValue, selection: anchor.expectedSelection, text: "修正语音"), NSRange(location: 3, length: 2))
        XCTAssertEqual(anchor.expectedValue, "前🙂修正语音后")
        XCTAssertNil(anchor.replacement(current: anchor.expectedValue, selection: NSRange(location: 0, length: 0), text: "不能覆盖"))
        XCTAssertNil(anchor.replacement(current: anchor.expectedValue + "手动文字", selection: anchor.expectedSelection, text: "不能覆盖"))
        XCTAssertNil(InsertionAnchor(value: "🙂", selection: NSRange(location: 1, length: 0)))
    }
    func testSelectedTextIsReplacedOnlyWithinAnchor() throws {
        var anchor = try XCTUnwrap(InsertionAnchor(value: "before selected after", selection: NSRange(location: 7, length: 8)))
        XCTAssertNotNil(anchor.replacement(current: anchor.expectedValue, selection: anchor.expectedSelection, text: "new"))
        XCTAssertEqual(anchor.expectedValue, "before new after")
    }
    func testShortcutOnlyListensWhileHeld() {
        var shortcut = ShortcutGesture()
        shortcut.press(at: 0, recording: false)
        XCTAssertEqual(shortcut.release(), .none)
        shortcut.press(at: 1, recording: true)
        XCTAssertEqual(shortcut.tick(at: 2), .none)
        XCTAssertEqual(shortcut.release(), .stop)
        shortcut.press(at: 3, recording: false)
        XCTAssertEqual(shortcut.tick(at: 3.1), .none)
        XCTAssertEqual(shortcut.tick(at: 3.2), .start)
        XCTAssertEqual(shortcut.release(), .stop)
        shortcut.press(at: 4, recording: false)
        XCTAssertEqual(shortcut.otherKey(), .none)
        XCTAssertEqual(shortcut.tick(at: 5), .none)
        XCTAssertEqual(shortcut.release(), .none)
        shortcut.press(at: 6, recording: false)
        XCTAssertEqual(shortcut.tick(at: 6.2), .start)
        XCTAssertEqual(shortcut.otherKey(), .stop)
        XCTAssertEqual(shortcut.release(), .none)
        XCTAssertEqual(shortcut.tick(at: 7), .none)
    }
    func testCodexTOMLAndAuthImport() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let config = #"""
        model_provider = "wrong"
        profile = "work"
        [profiles.work]
        model_provider = "gateway"
        [model_providers.gateway]
        base_url = 'https://example.test/v1/'
        wire_api = "responses"
        # A real TOML parser must handle quoted keys and unrelated multiline values.
        [unrelated]
        "a.b" = """multiline
        value"""
        """#
        try config.write(to: root.appendingPathComponent("config.toml"), atomically: true, encoding: .utf8)
        try Data(#"{"OPENAI_API_KEY":"synthetic-test-key"}"#.utf8).write(to: root.appendingPathComponent("auth.json"))
        let loaded = try CodexConfiguration.load(root: root, environment: [:])
        XCTAssertEqual(loaded.endpoint.absoluteString, "https://example.test/v1/responses")
        XCTAssertEqual(loaded.apiKey, "synthetic-test-key")
        XCTAssertEqual(loaded.model, "gpt-5.6-luna")
        try Data(#"{"tokens":{"access_token":"not-an-api-key"}}"#.utf8).write(to: root.appendingPathComponent("auth.json"))
        XCTAssertThrowsError(try CodexConfiguration.load(root: root, environment: [:]))
    }
    func testEndpointValidation() throws {
        XCTAssertThrowsError(try CorrectionConfiguration(baseURL: "http://example.test/v1", apiKey: "test"))
        XCTAssertThrowsError(try CorrectionConfiguration(baseURL: "https://example.test/v1?key=secret", apiKey: "test"))
        XCTAssertThrowsError(try CorrectionConfiguration(baseURL: "https://user:password@example.test", apiKey: "test"))
        XCTAssertThrowsError(try CorrectionConfiguration(baseURL: "https://example.test", apiKey: "test\nheader"))
        XCTAssertEqual(try CorrectionConfiguration(baseURL: "http://127.0.0.1:8080/v1", apiKey: "test", responsesAPI: false).endpoint.path, "/v1/chat/completions")
    }
    func testResponsesSSERequiresCompletedOutput() throws {
        let stream = #"data: {"type":"response.output_text.delta","delta":"partial"}"# + "\n\n" +
            #"data: {"type":"response.completed","response":{"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":"完成。"}]}]}}"# + "\n\n"
        XCTAssertEqual(try CorrectionClient.decode(Data(stream.utf8)), "完成。")
        XCTAssertThrowsError(try CorrectionClient.decode(Data(#"data: {"type":"response.output_text.delta","delta":"partial"}"#.utf8)))
        XCTAssertThrowsError(try CorrectionClient.decode(Data(#"{"status":"incomplete","output_text":"截断"}"#.utf8)))
        XCTAssertEqual(try CorrectionClient.decode(Data(#"{"choices":[{"message":{"content":"你好。"}}]}"#.utf8)), "你好。")
        XCTAssertEqual(try CorrectionClient.decode(Data(#"{"choices":[{"finish_reason":"stop","message":{"content":"你好。"}}]}"#.utf8)), "你好。")
        for reason in ["length", "content_filter", "tool_calls"] {
            let data = try JSONSerialization.data(withJSONObject: ["choices": [["finish_reason": reason,
                "message": ["content": "截断的文字"]]]])
            XCTAssertThrowsError(try CorrectionClient.decode(data))
        }
    }
    func testMeetingKeepsSpeakerAndTime() throws {
        let data = Data(#"{"speakers_available":true,"segments":[{"text":"第一句","start":1,"end":2,"speaker":"speaker_1"},{"text":"接着说。","start":2,"end":3,"speaker":"speaker_1"},{"text":"不同意。","start":4,"end":5,"speaker":"speaker_2"}]}"#.utf8)
        let document = try MeetingDocument(data: data)
        XCTAssertEqual(document.paragraphs.count, 2)
        XCTAssertEqual(document.text, "[00:00:01] [说话人 1] 第一句接着说。\n[00:00:04] [说话人 2] 不同意。\n")
        XCTAssertTrue(MeetingDocument.isLightEdit("嗯，明天下午三点开会。", "明天下午三点开会。"))
        XCTAssertFalse(MeetingDocument.isLightEdit("费用是300元。", "费用是500元。"))
        XCTAssertFalse(MeetingDocument.isLightEdit("明天下午三点开会。", "明天下午四点开会。"))
        XCTAssertFalse(MeetingDocument.isLightEdit("这个项目不能延期。", "这个项目可以延期。"))
        XCTAssertFalse(MeetingDocument.isLightEdit("明天下午开会。", "会议决定下个月统一执行新的采购政策。"))
    }

    func testMeetingReadsCanonicalParagraphsWithoutRegrouping() throws {
        let data = Data(#"""
        {"duration":5,"speakers_available":true,
         "segments":[{"text":"internal text","start":0,"end":4,"confidence":null}],
         "paragraphs":[
          {"id":0,"start_ms":1250,"end_ms":2300,"speaker":"speaker_1","overlap":false,"timing":"estimated","text":"先说这一句。"},
          {"id":1,"start_ms":2300,"end_ms":4200,"speaker":"speaker_1","overlap":false,"timing":"approximate","text":"再说下一句。"}]}
        """#.utf8)
        let document = try MeetingDocument(data: data)
        XCTAssertEqual(document.paragraphs.map(\.id), [0, 1])
        XCTAssertEqual(document.paragraphs.map(\.start), [1.25, 2.3])
        XCTAssertEqual(document.paragraphs.map(\.end), [2.3, 4.2])
        XCTAssertEqual(document.paragraphs.map(\.timing), [.estimated, .approximate])
        XCTAssertEqual(document.text, "[00:00:01] [说话人 1] 先说这一句。\n[00:00:02] [说话人 1] 再说下一句。\n")
    }

    func testMeetingRejectsInvalidCanonicalInterval() {
        let data = Data(#"""
        {"duration":2,"segments":[],
         "paragraphs":[{"id":0,"start_ms":1000,"end_ms":3000,"overlap":false,"timing":"estimated","text":"正文"}]}
        """#.utf8)
        XCTAssertThrowsError(try MeetingDocument(data: data))
    }

    func testMeetingDecodesAndValidatesSourceFingerprint() throws {
        let hash = "59dfb9a4acb36fe2a2affc14bacbee2920ff435cb13cc314a08c13f66ba7860e"
        let bytes = Data("""
        {"segments":[],"source":{"sha256":"\(hash)"}}
        """.utf8)
        XCTAssertEqual(try MeetingDocument(data: bytes).sourceSHA256, hash)
        let bad = Data(#"{"segments":[],"source":{"sha256":"wrong"}}"#.utf8)
        XCTAssertThrowsError(try MeetingDocument(data: bad))
        XCTAssertNil(try MeetingDocument(data: Data(#"{"segments":[]}"#.utf8)).sourceSHA256)
    }

    func testSavedMeetingRetainsPublishedTextAndPlaybackReference() throws {
        let fixture = Data(#"""
        {"duration":2.135,"segments":[],"speakers_available":true,
         "source":{"sha256":"59dfb9a4acb36fe2a2affc14bacbee2920ff435cb13cc314a08c13f66ba7860e"},
         "paragraphs":[{"id":0,"start_ms":513,"end_ms":900,"overlap":true,"timing":"approximate","text":"原稿"}]}
        """#.utf8)
        var document = try MeetingDocument(data: fixture)
        document.paragraphs[0].text = "定稿"
        let saved = try document.archiveData(recordingName: "示例 1.wav", correctionFallback: true)
        let reopened = try MeetingDocument(data: saved)
        XCTAssertEqual(reopened.text, document.text)
        XCTAssertEqual(reopened.sourceSHA256, document.sourceSHA256)
        XCTAssertEqual(reopened.recordingName, "示例 1.wav")
        XCTAssertTrue(reopened.correctionFallback)
        let paragraph = try XCTUnwrap(reopened.paragraphs.first)
        XCTAssertEqual(paragraph.id, 0)
        XCTAssertEqual(paragraph.start, 0.513)
        XCTAssertEqual(paragraph.end, 0.9)
        XCTAssertTrue(paragraph.overlap)
        XCTAssertEqual(paragraph.timing, .approximate)
        XCTAssertThrowsError(try document.archiveData(recordingName: "../示例.wav", correctionFallback: false))
        let outside = Data(String(decoding: saved, as: UTF8.self)
            .replacingOccurrences(of: "示例 1.wav", with: "..").utf8)
        XCTAssertThrowsError(try MeetingDocument(data: outside))
        XCTAssertThrowsError(try MeetingDocument(data: Data(#"{"segments":[{"text":"旧稿","start":1e30,"end":1e30}]}"#.utf8)))
    }

    func testMeetingTextKeepsKnownSpeakersOnOverlappingParagraphs() throws {
        let data = Data(#"""
        {"duration":3,"speakers_available":true,
         "source":{"sha256":"59dfb9a4acb36fe2a2affc14bacbee2920ff435cb13cc314a08c13f66ba7860e"},
         "paragraphs":[
          {"id":0,"start_ms":0,"end_ms":2000,"speaker":"speaker_1","overlap":true,"timing":"estimated","text":"甲"},
          {"id":1,"start_ms":1000,"end_ms":2100,"speaker":"speaker_2","overlap":true,"timing":"estimated","text":"乙"},
          {"id":2,"start_ms":2500,"end_ms":3000,"overlap":true,"timing":"approximate","text":"未知"}
        ]}
        """#.utf8)
        let document = try MeetingDocument(data: data)
        XCTAssertEqual(document.text, """
        [00:00:00] [说话人 1] [重叠发言] 甲
        [00:00:01] [说话人 2] [重叠发言] 乙
        [00:00:02] [重叠发言] 未知

        """)
        let reopened = try MeetingDocument(data: document.archiveData(correctionFallback: false))
        XCTAssertEqual(reopened.text, document.text)
        XCTAssertEqual(reopened.paragraphs.map(\.id), [0, 1, 2])
        XCTAssertEqual(reopened.paragraphs[0].end, 2)
        XCTAssertEqual(reopened.paragraphs[1].start, 1)
    }
}
