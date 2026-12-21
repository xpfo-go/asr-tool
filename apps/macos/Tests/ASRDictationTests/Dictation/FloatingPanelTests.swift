import AppKit
import XCTest
@testable import ASRDictation

@MainActor
final class FloatingPanelTests: XCTestCase {
    func testLongPartialKeepsScrollableTextAndShrinksAfterRevision() {
        let panel = FloatingPanel()
        let long = String(repeating: "周三 3:30 不改时间。Project review 👩🏽‍💻\n", count: 500)
        panel.update(text: long, status: "正在聆听", detail: "", active: true)
        let maximum = panel.window.frame.height
        XCTAssertEqual(maximum, 176)
        XCTAssertGreaterThan(panel.textView.frame.height, maximum)
        XCTAssertEqual(panel.textView.visibleRect.maxY, panel.textView.bounds.maxY, accuracy: 1)
        for ending in ["café", "cafe\u{301}"] {
            let updated = long + ending
            panel.update(text: updated, status: "正在聆听", detail: "", active: true)
            XCTAssertTrue(panel.textView.string.utf8.elementsEqual(updated.utf8))
            XCTAssertEqual(panel.window.frame.height, maximum)
        }
        panel.update(text: "改到周四", status: "已复制", detail: "", active: false)
        XCTAssertEqual(panel.textView.string, "改到周四")
        XCTAssertLessThan(panel.window.frame.height, maximum)
    }

    func testVisibleStopButtonDispatchesTheBoundCancellationAction() throws {
        let panel = FloatingPanel()
        var stopCount = 0
        panel.stop = { stopCount += 1 }
        panel.update(text: "meeting.wav", status: "正在转写录音 45%", detail: "", active: true)

        let buttons = allViews(in: try XCTUnwrap(panel.window.contentView)).compactMap { $0 as? NSButton }
        let stop = try XCTUnwrap(buttons.first { $0.toolTip == "结束听写" })
        XCTAssertFalse(stop.isHidden)
        stop.performClick(nil)
        XCTAssertEqual(stopCount, 1)
    }

    func testStopButtonIsHiddenAfterTheTaskFinishes() throws {
        let panel = FloatingPanel()
        panel.update(text: "meeting.wav", status: "转写完成", detail: "", active: false)
        let buttons = allViews(in: try XCTUnwrap(panel.window.contentView)).compactMap { $0 as? NSButton }
        XCTAssertTrue(buttons.first { $0.toolTip == "结束听写" }?.isHidden ?? false)
    }

    private func allViews(in view: NSView) -> [NSView] {
        [view] + view.subviews.flatMap(allViews(in:))
    }
}
