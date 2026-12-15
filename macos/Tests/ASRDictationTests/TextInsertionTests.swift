import Foundation
import XCTest
@testable import ASRDictation

final class TextInsertionTests: XCTestCase {
    func testDecoratedPlaceholderDisappearsOnFirstCharacter() {
        let caret = NSRange(location: 0, length: 0)
        let before = TextInsertion.documentValue("Work with Codex\n", webInput: true, selection: caret, placeholder: "Work with Codex")
        XCTAssertEqual(before, "")
        XCTAssertEqual(TextInsertion.documentValue("Work with Codex", webInput: true, selection: caret, placeholder: "Work with Codex"), "")
        XCTAssertEqual(before + "今", TextInsertion.documentValue("今", webInput: true, selection: NSRange(location: 1, length: 0)))
    }
    func testRealTextMatchingPlaceholderIsPreservedWithoutDecoration() {
        let caret = NSRange(location: 0, length: 0)
        XCTAssertEqual(TextInsertion.documentValue("Work with Codex\n", webInput: true, selection: caret), "Work with Codex\n")
        XCTAssertEqual(TextInsertion.documentValue("草稿Work with Codex\n", webInput: true, selection: caret, placeholder: "Work with Codex"), "草稿Work with Codex\n")
        XCTAssertEqual(TextInsertion.documentValue("Work with Codex", webInput: false, selection: caret, placeholder: "Work with Codex"), "Work with Codex")
        XCTAssertEqual(TextInsertion.documentValue("Work with Codex", webInput: true, selection: NSRange(location: 0, length: 15), placeholder: "Work with Codex"), "Work with Codex")
    }
    func testEmptyWebParagraphDoesNotBecomeAnUnexpectedDocumentEdit() {
        let before = TextInsertion.documentValue("\n", webInput: true, selection: NSRange(location: 0, length: 0))
        let after = TextInsertion.documentValue("今", webInput: true, selection: NSRange(location: 1, length: 0))
        XCTAssertEqual(before + "今", after)
    }
    func testExistingNewlinesAndNativeTextArePreserved() {
        let beginning = NSRange(location: 0, length: 0)
        XCTAssertEqual(TextInsertion.documentValue("草稿\n", webInput: true, selection: beginning), "草稿\n")
        XCTAssertEqual(TextInsertion.documentValue("\n\n", webInput: true, selection: beginning), "\n\n")
        XCTAssertEqual(TextInsertion.documentValue("\n", webInput: false, selection: beginning), "\n")
        XCTAssertEqual(TextInsertion.documentValue("\n", webInput: true, selection: NSRange(location: 1, length: 0)), "\n")
        XCTAssertEqual(TextInsertion.documentValue("\n", webInput: true, selection: NSRange(location: 0, length: 1)), "\n")
    }
}
