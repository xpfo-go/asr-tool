import Foundation
import XCTest
@testable import DictationCore

final class MeetingAlignmentTests: XCTestCase {
    func testAmbiguousOrChangedSelectionKeepsParagraphPlayback() throws {
        let raw = """
        {"duration":10,"paragraphs":[{"id":0,"start_ms":0,"end_ms":10000,"overlap":false,
        "timing":"approximate","text":"计划，未通过"}],
        "playback":{"status":"available","windows":[{"status":"aligned","tokens":[
        {"text":"计划","start":0,"end":2},{"text":"未","start":4,"end":5},
        {"text":"通过","start":6,"end":8}]}]}}
        """
        func index(_ json: String) throws -> MeetingAlignment? {
            let data = Data(json.utf8)
            return MeetingAlignment(document: try MeetingDocument(data: data), archive: data)
        }
        let valid = try XCTUnwrap(index(raw))
        let word = NSRange(location: 3, length: 1)
        XCTAssertEqual(valid.excerpt(paragraphID: 0, selection: word), 2.5..<6.5)
        XCTAssertNil(valid.excerpt(paragraphID: 0, selection: NSRange(location: 2, length: 1)))
        XCTAssertNil(valid.excerpt(paragraphID: 1, selection: word))
        for (before, after) in [
            ("aligned", "partial"), ("false", "true"), ("计划，未通过", "计划，已通过"),
            (#""timing":"approximate""#, #""timing":"approximate","original_text":"未通过""#),
            (#""end":5"#, #""end":4"#), (#""end":5"#, #""end":7"#),
            (#""end":8"#, #""end":11"#)
        ] {
            let changed = try index(raw.replacingOccurrences(of: before, with: after))
            XCTAssertNil(changed?.excerpt(paragraphID: 0, selection: word), after)
        }
    }
}
