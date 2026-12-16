import XCTest
@testable import ASRDictation

final class FileTaskProgressTests: XCTestCase {
    func testRecognizesCompletedWindowsAndRetries() {
        XCTAssertEqual(FileTaskProgress.message(from: "[INFO] 转写: 3/11 (26%)"), "正在转写录音 26%")
        XCTAssertEqual(FileTaskProgress.message(from: "[INFO] 转写: 4/11 (37%) [自动选优完成]"), "正在转写录音 37%")
        XCTAssertEqual(FileTaskProgress.message(from: "[INFO] 自动选优: 2/11"), "正在复核录音 2/11")
    }

    func testIgnoresDiagnosticsWithoutProgress() {
        XCTAssertNil(FileTaskProgress.message(from: "[INFO] 转写语言: auto（保留原语言）"))
        XCTAssertNil(FileTaskProgress.message(from: "Input #0, wav, from 'meeting.wav':"))
        XCTAssertNil(FileTaskProgress.message(from: "[INFO] 转写: 3/0 (26%)"))
    }
}
