import Foundation
import XCTest
@testable import ASRDictation

final class TextInsertionTests: XCTestCase {
    func testLateRevisionOnlyRestoresCaretFromEndOfEditedFragment() {
        let afterEdit = NSRange(location: "前缀🙂 参".utf16.count, length: 0)
        let end = NSRange(location: "前缀🙂 参会\nAPI".utf16.count, length: 0)
        XCTAssertEqual(TextInsertion.selectionState(afterEdit, from: afterEdit, to: end), .previous)
        XCTAssertEqual(TextInsertion.selectionState(end, from: afterEdit, to: end), .reached)
        XCTAssertEqual(TextInsertion.selectionState(end, from: end, to: end), .reached)
        for moved in [NSRange(location: 0, length: 0), NSRange(location: end.location, length: 1),
                      NSRange(location: afterEdit.location, length: 1)] {
            XCTAssertEqual(TextInsertion.selectionState(moved, from: afterEdit, to: end), .changed)
        }
        XCTAssertEqual(TextInsertion.selectionState(nil, from: afterEdit, to: end), .changed)
    }

    func testSelectionWaitDoesNotAcceptAThirdSelection() {
        let previous = NSRange(location: 12, length: 0)
        let target = NSRange(location: 5, length: 3)
        XCTAssertEqual(TextInsertion.selectionState(previous, from: previous, to: target), .previous)
        XCTAssertEqual(TextInsertion.selectionState(target, from: previous, to: target), .reached)
        XCTAssertEqual(TextInsertion.selectionState(NSRange(location: 5, length: 0),
                                                    from: previous, to: target), .changed)
    }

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
