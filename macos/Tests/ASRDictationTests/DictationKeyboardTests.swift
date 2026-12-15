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
