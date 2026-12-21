import Foundation
import XCTest
@testable import DictationCore

final class SubtitleAlignmentTests: XCTestCase {
    private let first = "项目负责人已经确认设备全部到货"
    private let second = "请各位同事明天到办公室领取设备"

    private func fixture(_ words: [String], text: String, status: String = "aligned",
                         cut: Double = 6, corrected: Bool = false) throws -> (MeetingDocument, Data) {
        let start = 2.0, end = 10.0
        var paragraph: [String: Any] = ["id": 0, "start_ms": 2000, "end_ms": 10000, "overlap": true,
                                        "timing": "approximate", "speaker": "speaker_1", "text": text]
        if corrected { paragraph["original_text"] = "旧稿" }
        let tokens: [[String: Any]] = [["text": words[0], "start": start, "end": cut],
                                       ["text": words[1], "start": cut, "end": end]]
        let window: [String: Any] = ["status": status, "tokens": tokens]
        let archive: [String: Any] = ["duration": 10, "paragraphs": [paragraph],
            "playback": ["status": "available", "windows": [window]]]
        let data = try JSONSerialization.data(withJSONObject: archive)
        return (try MeetingDocument(data: data), data)
    }

    func testCutsAtNextWordAndPreservesOriginalPunctuationAndInterval() throws {
        let (doc, data) = try fixture([first, second], text: first + "，" + second + "。", cut: 6.125)
        let alignment = try XCTUnwrap(SubtitleAlignment(document: doc, archive: data))
        var p = doc.paragraphs[0]
        let cues = try XCTUnwrap(alignment.cues(for: p))
        XCTAssertEqual(cues.map(\.start), [2000, 6125])
        XCTAssertEqual(cues.map(\.end), [6125, 10000])
        XCTAssertEqual(cues.map(\.text), [first + "，", second + "。"])
        p.text += "修改"
        XCTAssertNil(alignment.cues(for: p))
        p = doc.paragraphs[0]
        p.end -= 1
        XCTAssertNil(alignment.cues(for: p))
    }

    func testNoSplitWithAmbiguousTimingTextOrReadingSpeed() throws {
        let text = first + "，" + second
        for (doc, data) in try [
            fixture([first, second], text: text, status: "partial"),
            fixture([first, second], text: text, corrected: true),
            fixture([first, "识别错字"], text: text),
            fixture([first, second], text: text, cut: 2.5),
            fixture([first, second], text: text, cut: 3.1),
            fixture([first, second], text: text, cut: 11),
            fixture([first, second], text: first + second)
        ] {
            XCTAssertNil(SubtitleAlignment(document: doc, archive: data))
            XCTAssertNil(SubtitleAlignment(document: doc, archive: nil))
        }
    }

    func testNoSplitInsideAmountsClockOrNegation() throws {
        for (left, right) in [("12,", "200"), ("9:", "30"), ("1.9 ", "million"),
                              ("three point ", "five"), ("not ", "approved"), ("15 ", "minutes")] {
            let a = "The current value we discussed was " + left
            let b = right + " according to the revised report"
            let (doc, data) = try fixture([a, b], text: a + b)
            XCTAssertNil(SubtitleAlignment(document: doc, archive: data), a + b)
        }
        let a = "The board reviewed the entire proposal "
        let b = "before making the final decision."
        let (doc, data) = try fixture([a, b], text: a + b)
        let alignment = try XCTUnwrap(SubtitleAlignment(document: doc, archive: data))
        XCTAssertEqual(alignment.cues(for: doc.paragraphs[0])?.map(\.text), [a,b])
    }
}
