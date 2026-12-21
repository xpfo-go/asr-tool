import XCTest
@testable import ASRDictation

final class FileTaskProgressTests: XCTestCase {
    func testFileModesRespectInstalledAdaptersAndKeepChineseFirst() {
        typealias Mode = FileTranscription.DraftLanguage
        XCTAssertEqual(Mode.availableModes(qwen: false, bilingual: true, meeting: true), [])
        XCTAssertEqual(Mode.availableModes(qwen: true, bilingual: false, meeting: false), [.chinese, .automatic])
        XCTAssertEqual(Mode.availableModes(qwen: true, bilingual: false, meeting: true),
                       [.chinese, .automatic, .chineseMeeting])
        let modes = Mode.availableModes(qwen: true, bilingual: true, meeting: true)
        XCTAssertEqual(modes.map(\.arguments), [["--qwen", "-l", "zh"], ["--qwen", "-l", "auto"],
                                               ["--qwen", "-l", "zh-en"], ["--qwen-meeting", "-l", "zh"]])
        XCTAssertEqual(Set(modes.map(\.title)).count, modes.count)
    }

    func testPreparationHasAStageLabel() {
        XCTAssertEqual(FileTaskProgress(phase: .preparing, completed: 0, total: 1).message, "正在准备录音")
    }

    func testFormatsWindowProgress() {
        XCTAssertEqual(FileTaskProgress(phase: .checkingFacts, completed: 3, total: 5).message, "正在核对数字、否定词和中英混说 3/5")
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
