import XCTest
@testable import DictationCore

final class SpeakerNavigationTests: XCTestCase {
    func testOnlyAssignmentsGroupSpeechAndNavigationWrapsInOriginalOrder() {
        func line(_ id: Int, _ speaker: String?, overlap: Bool = false) -> MeetingParagraph {
            MeetingParagraph(id: id, start: 0, end: 1, speaker: speaker, overlap: overlap, text: "发言")
        }
        var hinted = line(0, nil)
        hinted.speakerHint = "speaker_2"
        let groups = SpeakerGroup.groups(in: [
            hinted, line(1, "speaker_10"), line(2, "speaker_2", overlap: true),
            line(3, nil, overlap: true), line(4, "speaker_2"), line(5, "speaker_2")
        ])
        XCTAssertEqual(groups.map(\.kind), [.unassigned, .overlapping, .speaker("speaker_2"), .speaker("speaker_10")])
        XCTAssertEqual(groups.map(\.ids), [[0], [3], [2, 4, 5], [1]])
        XCTAssertEqual(groups[2].step(from: 2, forward: true), 0)
        XCTAssertEqual(groups[2].step(from: 0, forward: false), 2)
        XCTAssertEqual(groups[2].step(from: 0, forward: true), 1)
        XCTAssertEqual(groups[0].step(from: 0, forward: false), 0)
        XCTAssertTrue(SpeakerGroup.groups(in: []).isEmpty)
    }

    func testReviewProtectsFactsBeforeAcceptingAChange() {
        let original = MeetingParagraph(id: 1, start: 0, end: 3, speaker: "speaker_2", overlap: true, text: "费用是300元。")
        let rejected = original.reviewingCorrection("费用是500元。", cleanup: false)
        XCTAssertTrue(rejected.cleanupRejected)
        XCTAssertEqual(rejected.text, original.text)
        let accepted = original.reviewingCorrection("费用是300元！", cleanup: false)
        XCTAssertFalse(accepted.cleanupRejected)
        XCTAssertEqual(accepted.text, "费用是300元！")
        XCTAssertEqual(accepted.speaker, original.speaker)
        XCTAssertTrue(accepted.overlap)
    }
}
