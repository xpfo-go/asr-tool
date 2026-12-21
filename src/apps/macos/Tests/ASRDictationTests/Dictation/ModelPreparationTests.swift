import AppKit
import XCTest
@testable import ASRDictation

@MainActor
final class ModelPreparationTests: XCTestCase {
    private func button(in view: NSView) -> NSButton? {
        if let button = view as? NSButton, button.title == "联网准备模型…" { return button }
        for child in view.subviews {
            if let match = button(in: child) { return match }
        }
        return nil
    }

    func testPreparationRequiresAnExplicitConfirmationWhileIdle() async throws {
        let suite = "asr-model-test-" + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let settings = SettingsWindow(defaults: defaults)
        let window = settings.window
        let download = try XCTUnwrap(button(in: XCTUnwrap(window.contentView)))
        var starts = 0
        settings.prepareModels = { starts += 1 }
        XCTAssertFalse(download.isEnabled)
        settings.update(status: "本地引擎启动失败", canPrepareModels: true)
        settings.refresh()
        XCTAssertTrue(download.isEnabled)
        XCTAssertEqual(starts, 0)
        defer { window.orderOut(nil) }
        for (response, busy) in [(NSApplication.ModalResponse.alertSecondButtonReturn, false),
                                 (.alertFirstButtonReturn, true), (.alertFirstButtonReturn, false)] {
            download.performClick(nil)
            let sheet = try XCTUnwrap(window.attachedSheet)
            XCTAssertEqual(starts, 0)
            if busy { settings.update(status: "正在转写录音") }
            window.endSheet(sheet, returnCode: response)
            for _ in 0..<100 where window.attachedSheet != nil {
                try await Task.sleep(nanoseconds: 10_000_000)
            }
            XCTAssertNil(window.attachedSheet)
            XCTAssertEqual(starts, response == .alertFirstButtonReturn && !busy ? 1 : 0)
            settings.update(status: "本地引擎启动失败", canPrepareModels: true)
        }
        settings.update(status: "正在联网准备模型…")
        XCTAssertFalse(download.isEnabled)
    }
}
