import XCTest
@testable import ASRDictation

final class DictationTimingTests: XCTestCase {
    func testStopIncludesCaptureAndFinalization() {
        let start = ContinuousClock().now
        let timing = DictationTiming(startedAt: start, firstRenderAt: start + .milliseconds(650),
                                     stopRequestedAt: start + .seconds(4),
                                     captureStoppedAt: start + .milliseconds(4100))
        let values = timing.milliseconds(at: start + .milliseconds(5250))
        XCTAssertEqual(values["run_start_to_first_render_ms"], 650)
        XCTAssertEqual(values["stop_to_capture_ack_ms"], 100)
        XCTAssertEqual(values["capture_ack_to_stable_ms"], 1150)
        XCTAssertEqual(values["stop_to_stable_ms"], 1250)
    }

    func testAutoStopWithNoTextDoesNotInventRequestOrRenderTime() {
        let start = ContinuousClock().now
        let timing = DictationTiming(startedAt: start, captureStoppedAt: start + .seconds(5))
        let values = timing.milliseconds(at: start + .milliseconds(5050))
        XCTAssertEqual(values, ["capture_ack_to_stable_ms": 50, "stop_to_stable_ms": 50])
    }

    func testUnfinishedRoundKeepsCaptureEvidenceWithoutInventingStableText() {
        let start = ContinuousClock().now
        let timing = DictationTiming(startedAt: start, firstRenderAt: start + .milliseconds(500),
                                     stopRequestedAt: start + .seconds(3),
                                     captureStoppedAt: start + .milliseconds(3080))
        XCTAssertEqual(timing.milliseconds(at: start + .seconds(4), stable: false),
                       ["run_start_to_first_render_ms": 500, "stop_to_capture_ack_ms": 80])
    }
}
