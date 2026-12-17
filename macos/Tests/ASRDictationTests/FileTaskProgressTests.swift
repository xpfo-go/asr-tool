import XCTest
@testable import ASRDictation

final class FileTaskProgressTests: XCTestCase {
    func testPreparationHasAStageLabel() {
        XCTAssertEqual(FileTaskProgress(phase: .preparing, completed: 0, total: 1).message, "正在准备录音")
    }

    func testFormatsWindowProgress() {
        XCTAssertEqual(FileTaskProgress(phase: .analyzingSpeakers, completed: 3, total: 8).message, "正在分析说话人 37%")
        XCTAssertEqual(FileTaskProgress(phase: .transcribing, completed: 3, total: 12).message, "正在转写录音 25%")
        XCTAssertEqual(FileTaskProgress(phase: .transcribing, completed: 4, total: 4).message, "正在转写录音 100%")
        XCTAssertEqual(FileTaskProgress(phase: .reviewing, completed: 2, total: 11).message, "正在复核录音 2/11")
    }

    func testIgnoresInvalidWindowCounts() {
        XCTAssertNil(FileTaskProgress(phase: .transcribing, completed: 1, total: 0).message)
        XCTAssertNil(FileTaskProgress(phase: .reviewing, completed: 3, total: 2).message)
        XCTAssertNil(FileTaskProgress(phase: .transcribing, completed: -1, total: 3).message)
    }
}
