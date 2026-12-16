import AppKit
import XCTest
@testable import ASRDictation

@MainActor
final class FloatingPanelTests: XCTestCase {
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
