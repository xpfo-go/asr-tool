import XCTest
@testable import ASRDictation

final class DictationCorrectionBudgetTests: XCTestCase {
    func testAcknowledgementDoesNotExtendBudgetAndExactDeadlineExpires() {
        let release = ContinuousClock().now
        var budget = DictationCorrectionBudget()
        XCTAssertTrue(budget.allowsCorrection(at: release))
        let deadline = budget.begin(at: release)
        XCTAssertEqual(deadline, release.advanced(by: .milliseconds(1800)))
        XCTAssertNil(budget.begin(at: release.advanced(by: .milliseconds(250))))
        XCTAssertTrue(budget.allowsCorrection(at: deadline!.advanced(by: .milliseconds(-1))))
        XCTAssertFalse(budget.allowsCorrection(at: deadline!))
        XCTAssertFalse(budget.allowsCorrection(at: deadline!.advanced(by: .seconds(1))))
    }
}
