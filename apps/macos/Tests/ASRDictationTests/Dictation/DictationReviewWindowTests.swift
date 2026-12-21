import AppKit
import DictationCore
import XCTest
@testable import ASRDictation

@MainActor
final class DictationReviewWindowTests: XCTestCase {
    func testFilterOnlyChangesReadOnlyComparison() throws {
        var transcript = Transcript(protectAudioReview: true, collectDifferences: true)
        for line in [
            #"{"type":"final","utterance_id":1,"start":67.4,"revision":3,"text":"金额 20","original_text":"金额 20","review_text":"金额 30","reason":"correction_rejected"}"#,
            #"{"type":"final","utterance_id":2,"revision":3,"text":"同意","original_text":"同意","review_text":"不同意","reason":"correction_rejected"}"#,
            #"{"type":"final","utterance_id":3,"revision":2,"start":95.5,"text":"","review_text":"请发邮件","reason":"correction_rejected"}"#,
            #"{"type":"final","utterance_id":4,"revision":2,"start":99.3,"text":"","review_text":"明天付 50 元","reason":"correction_rejected"}"#
        ] {
            _ = try transcript.receive(JSONDecoder().decode(ASREvent.self, from: Data(line.utf8)), correctionEnabled: false)
        }
        transcript.seal()
        let controller = DictationReviewWindow(transcript.differences)
        defer { controller.close() }
        let root = try XCTUnwrap(controller.window?.contentView)
        let row = try XCTUnwrap(root.subviews.compactMap { $0 as? NSStackView }.first)
        let filter = try XCTUnwrap(row.arrangedSubviews.compactMap { $0 as? NSPopUpButton }.first)
        let scroll = try XCTUnwrap(root.subviews.compactMap { $0 as? NSScrollView }.first)
        let text = try XCTUnwrap(scroll.documentView as? NSTextView)
        XCTAssertFalse(text.isEditable)
        XCTAssertTrue(text.isSelectable)
        XCTAssertTrue(text.string.contains("01:07") && text.string.contains("金额 30"))
        filter.selectItem(withTitle: "否定表达")
        XCTAssertTrue(filter.sendAction(filter.action, to: filter.target))
        XCTAssertFalse(text.string.contains("金额"))
        XCTAssertTrue(text.string.contains("不同意"))
        filter.selectItem(withTitle: "可能漏段")
        XCTAssertTrue(filter.sendAction(filter.action, to: filter.target))
        XCTAssertTrue(text.string.contains("01:35"))
        XCTAssertTrue(text.string.contains("未写入正文"))
        XCTAssertTrue(text.string.contains("请发邮件"))
        XCTAssertFalse(text.string.contains("不同意"))
        filter.selectItem(withTitle: "关键事实")
        XCTAssertTrue(filter.sendAction(filter.action, to: filter.target))
        XCTAssertTrue(text.string.contains("不同意") && text.string.contains("金额 30"))
        XCTAssertFalse(text.string.contains("请发邮件"))
        XCTAssertEqual(text.string.components(separatedBy: "明天付 50 元").count, 2)
        XCTAssertEqual(transcript.text, "金额 20\n同意")
    }
}
