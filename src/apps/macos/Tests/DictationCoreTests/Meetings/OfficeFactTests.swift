import XCTest
@testable import DictationCore

final class OfficeFactTests: XCTestCase {
    func testSpokenDecimalCannotBecomeARangeWithTheSameDigits() {
        for (value, range) in [
            ("本次预算是三点五万元", "本次预算是三到五万元"),
            ("本期的增幅预计为 3 点 5 个百分点", "本期的增幅预计为 3 到 5 个百分点"),
            ("本次报价是兩點五萬元", "本次报价是兩至五萬元"),
            ("The fee is three point five million dollars", "The fee is three to five million dollars"),
            ("The payment is 3 point 5 million", "The payment is 3 to 5 million")
        ] {
            for (source, changed) in [(value, range), (range, value)] {
                XCTAssertFalse(MeetingDocument.isLightEdit(source, changed), source)
                XCTAssertFalse(LightCorrection.allows(source, changed, cleanup: true), source)
                XCTAssertFalse(LightCorrection.allowsAudioReview(source, changed), source)
                XCTAssertEqual(LightCorrection.reviewTopics(source, changed, delivered: source), ["数字"], source)
            }
        }
        XCTAssertTrue(LightCorrection.allows("报告金额为三 点 五万元", "报告金额为三点五万元。"))
        XCTAssertTrue(LightCorrection.allowsAudioReview("There is one point to discuss", "There is one issue to discuss."))
    }

    func testScheduleChangesCannotPassAsLightEdits() {
        let changes = [
            ("请安排客户上午九点到会议室", "请安排客户下午九点到会议室"),
            ("请在晚上八点前发送会议纪要", "请在八点前发送会议纪要"),
            ("The call starts at 9 AM sharp", "The call starts at 9 PM sharp"),
            ("Our meeting starts at 10:30 p.m.", "Our meeting starts at 10:30"),
            ("Please call at nine am tomorrow", "Please call at nine pm tomorrow"),
            ("We meet next Friday in the office", "We meet last Friday in the office"),
            ("Please deliver the order next week", "Please deliver the order this week"),
            ("We will meet tomorrow morning", "We will meet tomorrow evening")
        ]
        for (source, changed) in changes {
            XCTAssertFalse(MeetingDocument.isLightEdit(source, changed), source)
            XCTAssertFalse(LightCorrection.allows(source, changed, cleanup: true), source)
            XCTAssertFalse(LightCorrection.allowsAudioReview(source, changed), source)
            XCTAssertTrue(LightCorrection.reviewTopics(source, changed, delivered: source)
                .contains("日期或时长"), source)
        }
    }

    func testTimeFormattingAndOrdinaryEnglish() {
        for (source, formatted) in [
            ("Call at ９ＡＭ next Friday", "Call at 9 a.m. next Friday."),
            ("We open at ten PM", "We open at ten p.m."),
            ("请在下午３点开会", "请在下午 3 点开会。"),
            ("I am sending the report", "I'm sending the report."),
            ("The program is ready", "The program is ready.")
        ] {
            XCTAssertTrue(LightCorrection.allows(source, formatted, cleanup: true), source)
            XCTAssertTrue(LightCorrection.allowsAudioReview(source, formatted), source)
            XCTAssertTrue(LightCorrection.reviewTopics(source, formatted, delivered: formatted).isEmpty, source)
        }
    }

    func testOnlyAnAcousticReviewCanRecoverAnUnspecifiedDayPart() {
        let original = "我们开会讨论人员安排"
        let candidate = "我们下午开会讨论人员安排"
        XCTAssertFalse(LightCorrection.allows(original, candidate))
        XCTAssertFalse(LightCorrection.allows(original, candidate, cleanup: true))
        XCTAssertTrue(LightCorrection.allowsAudioReview(original, candidate))
        XCTAssertEqual(LightCorrection.reviewTopics(original, candidate, delivered: candidate), ["日期或时长"])
        XCTAssertFalse(LightCorrection.allowsAudioReview("I DONT WORK IN THE MORNING", "I don't work in the evening."))
        XCTAssertFalse(LightCorrection.allowsAudioReview("Our call is at 6", "Our call is at 6 PM"))
    }

    func testApostrophesInBilingualAudioReview() {
        let original = "确认 WE DONT APPROVE THE REPOT"
        XCTAssertTrue(LightCorrection.allowsAudioReview(original, "确认 We don’t approve the report."))
        XCTAssertTrue(LightCorrection.allowsAudioReview("I CANT SEND IT", "I can't send it."))
        XCTAssertTrue(LightCorrection.allowsAudioReview("THEY SHOULDNT GO", "They shouldn't go."))
        for changed in ["确认 We do approve the report", "确认 They don't approve the report",
                        "确认 We don't cancel the report", "确认 We won't approve the report",
                        "确认 We don't approve 4 reports", "确认 We don't approve the report tomorrow"] {
            XCTAssertFalse(LightCorrection.allowsAudioReview(original, changed), changed)
        }
        XCTAssertFalse(LightCorrection.allowsAudioReview("THE CANT OF THE ROOF", "The can't of the roof"))
        XCTAssertFalse(LightCorrection.allowsAudioReview("We can't send it", "WE CANT SEND IT"))
        XCTAssertFalse(LightCorrection.allows("WE DONT AGREE TODAY", "We do agree today"))
        XCTAssertFalse(LightCorrection.allows("WE DONT AGREE TODAY", "We don't agree today"))
    }

    func testDatesSignsAndUnitsSurviveCorrectionAndCleanup() throws {
        let unsafe = [
            ("The change was -$3.44 million in the latest quarter.", "The change was $3.44 million in the latest quarter."),
            ("预计本期的净变化为负 3.5 万元。", "预计本期的净变化为 3.5 万元。"),
            ("本月的净利润是负三百万元。", "本月的净利润是三百万元。"),
            ("请在下周日之前提交报告。", "请在下周之前提交报告。"),
            ("本月的调整金额是 - 350 元，请确认。", "本月的调整金额是 350 元，请确认。"),
            ("We report results on June 15 this year.", "We report results on July 15 this year."),
            ("Please submit the final report by Feb. 15.", "Please submit the final report by Mar. 15."),
            ("The dividend was 25 cents per share this year.", "The dividend was 25 per share this year."),
            ("本次合同将在下个月统一生效。", "本次合同将在上个月统一生效。"),
            ("请等 15 分钟后重新提交申请。", "请等 15 小时后重新提交申请。"),
            ("We will send the report in 3 weeks.", "We will send the report in 3 days."),
            ("采购设备的保修期限是 12 个月。", "采购设备的保修期限是 12 年。")
        ]
        for (raw, candidate) in unsafe {
            for cleanup in [false, true] {
                XCTAssertFalse(LightCorrection.allows(raw, candidate, cleanup: cleanup), raw)
            }
            XCTAssertFalse(MeetingDocument.isLightEdit(raw, candidate), raw)
        }
    }

    func testSameValueStillAllowsPunctuationAndSpacing() throws {
        let safe = [
            ("The change was −$3.44 million", "The change was -$3.44 million."),
            ("本月金额是 − ３５０ 元", "本月金额是 -350 元。"),
            ("Please call on Feb 15", "Please call on Feb. 15."),
            ("THE DIVIDEND WAS 25 CENTS", "The dividend was 25 cents."),
            ("请在 12 月 5 日前提供销售报告", "请在12月5日前提供销售报告。"),
            ("The deadline is in 3 weeks", "The deadline is in 3 weeks.")
        ]
        for (raw, candidate) in safe {
            for cleanup in [false, true] {
                XCTAssertTrue(LightCorrection.allows(raw, candidate, cleanup: cleanup), raw)
            }
        }
    }
}
