import AppKit
import XCTest
@testable import ASRDictation

final class DictationKeyboardTests: XCTestCase {
    func testParagraphsCannotProduceReturnOrTabKeys() {
        let text = "会议转写\r\n本地识别\n自动纠错\tASR"
        let events = DictationKeyboard.events(for: text)
        XCTAssertFalse(events.isEmpty)
        XCTAssertTrue(events.allSatisfy { $0.getIntegerValueField(.keyboardEventKeycode) == 0 && $0.flags.isEmpty })
        XCTAssertTrue(events.allSatisfy { DictationKeyboard.isOwnEvent(NSEvent(cgEvent: $0)!) })
        XCTAssertEqual(typedText(events), "会议转写 本地识别 自动纠错 ASR")
    }
    func testLongChineseTextAndEmojiSurviveKeyboardDelivery() {
        let text = String(repeating: "中英文 ASR🙂，会议纪要。", count: 12)
        XCTAssertEqual(typedText(DictationKeyboard.events(for: text)), text)
    }
    func testWebChunksKeepSpacesWithFollowingWordWithoutSplittingUnicode() {
        let prefix = String(repeating: "界", count: 18)
        for sample in [prefix + "  abc", prefix + "  👩🏽‍💻", prefix + "  e\u{301}",
                       prefix + "\n\t中文", String(repeating: " ", count: 45)] {
            let chunks = DictationKeyboard.chunks(for: sample)
            XCTAssertTrue(chunks.allSatisfy { !$0.isEmpty && $0.utf16.count <= 20 })
            XCTAssertTrue(chunks.joined().utf8.elementsEqual(DictationKeyboard.inlineText(sample).utf8))
            if sample.hasPrefix(prefix) { XCTAssertEqual(chunks.first, prefix) }
            for chunk in chunks { XCTAssertEqual(DictationKeyboard.events(for: chunk).count, 2) }
        }
    }

    private func typedText(_ events: [CGEvent]) -> String {
        events.filter { $0.type == .keyDown }.map { event in
            var length = 0
            event.keyboardGetUnicodeString(maxStringLength: 0, actualStringLength: &length, unicodeString: nil)
            var units = [UniChar](repeating: 0, count: length)
            event.keyboardGetUnicodeString(maxStringLength: length, actualStringLength: &length, unicodeString: &units)
            return String(utf16CodeUnits: units, count: length)
        }.joined()
    }
}
