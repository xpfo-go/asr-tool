from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/adapters/recognition/qwen"))
try:
    from fact_review import attach, compare, review
finally:
    sys.path.pop(0)


def paragraph(text, start=0, index=0):
    return dict(id=index, start_ms=start, end_ms=start + 5000, text=text)


def transcript(text):
    return dict(text=text, duration=5, paragraphs=[paragraph(text)],
                source=dict(sha256="b"*64), model="test")


class FactReviewTests(unittest.TestCase):
    def test_conflicting_units_limits_and_schedule_with_same_value(self):
        for a, b in [("八公里", "八公斤"), ("10 MHz", "10 GHz"), ("12毫升", "12毫秒"),
                     ("250 mg", "250 kg"), ("最多20人", "最少20人"), ("五万元以上", "五万元以下"),
                     ("八点半之前", "八点之前"), ("6月15号之前", "6月15号之后")]:
            for first, second in ((a, b), (b, a)):
                with self.subTest(first=first):
                    doc = transcript("项目要求 " + first + " 完成交接")
                    raw = doc["text"]
                    attach(doc, transcript("项目要求 " + second + " 完成交接"))
                    self.assertEqual(doc["paragraphs"][0]["fact_checks"][0]["kinds"], ["number"])
                    self.assertEqual(doc["text"], raw)

    def test_unit_alias_and_unanchored_qualifiers(self):
        for a, b in [("20 kg", "20 kilograms"), ("7公里", "七公里"), ("15 MB", "15 mb"),
                     ("会议前", "会议后"), ("基线上", "基线下"), ("最多", "最少")]:
            x, y = [paragraph("预计 " + v + " 完工") for v in (a, b)]
            self.assertEqual(list(compare([x], [y])), [])

    def test_explicit_values_with_a_shared_unit_and_short_context(self):
        for left, right in [("到二〇二七年", "到2028年"), ("付八十元", "付90元"),
                            ("等15天", "等50天"), ("use 18 dollars", "use 80 dollars")]:
            with self.subTest(left=left, right=right):
                alerts = list(compare([paragraph(left)], [paragraph(right)]))
                self.assertEqual([c["kinds"] for _, c in alerts], [["number"]])

    def test_short_context_requires_matching_unit_and_two_explicit_values(self):
        for left, right in [("到二〇二七年", "到2027年"), ("共15人", "共50人"),
                            ("到2027年", "到2028月"), ("付十元", "付元"),
                            ("用一点", "用两点"), ("花20元", "给30元")]:
            with self.subTest(left=left, right=right):
                self.assertEqual(list(compare([paragraph(left)], [paragraph(right)])), [])

    def test_english_calendar_omissions_and_changes(self):
        for left, right in [("in August", "in"), ("in May", "in March"),
                            ("next Friday", "last Friday"), ("tomorrow", "today"),
                            ("on Wed.", "on Thursday"), ("in March", "in"),
                            ("May 12", "12"), ("on Sunday", "on")]:
            a, b = [paragraph(f"We will deliver {v} before the audit.") for v in (left, right)]
            for first, second in ((a, b), (b, a)):
                with self.subTest(first=first, second=second):
                    self.assertEqual([c["kinds"] for _, c in compare([first], [second])], [["number"]])

    def test_english_calendar_aliases_and_ambiguous_words(self):
        for left, right in [("September 14", "Sept. 14"), ("Jan.", "January"),
                            ("last Tues.", "last Tuesday"), ("on Sat.", "on Saturday"),
                            ("in March", "in Mar."), ("we may", "we might"),
                            ("this may go", "this could go"), ("we sat", "we stood"),
                            ("they march", "they walk"), ("the sun", "the light")]:
            with self.subTest(left=left, right=right):
                a, b = [paragraph(f"The team said {v} before the call.") for v in (left, right)]
                self.assertEqual(list(compare([a], [b])), [])

    def test_month_missing_at_cut_is_playable_once_without_changing_either_paragraph(self):
        left = [dict(paragraph("Results were higher than"), end_ms=60000),
                paragraph("We approved the budget", 60000, 1)]
        right = [paragraph("higher than April. We approved the budget", 59000)]
        hints = {0: [(55100, 55500), (55500, 55800), (55800, 56200), (56200, 56700)],
                 1: [(61000, 61200), (61200, 61700), (61700, 61900), (61900, 62300)]}
        (owner, check), = compare(left, right, hints=hints, limit_ms=65000)
        self.assertEqual(owner, 1)
        self.assertEqual(check["kinds"], ["number"])
        self.assertEqual(check["clip"], dict(start_ms=54200, end_ms=63200))
        self.assertIn("april", check["alternate"])
        self.assertNotIn("april", check["primary"])
        del hints[0]
        (_, fallback), = compare(left, right, hints=hints, limit_ms=65000)
        self.assertNotIn("clip", fallback)

    def test_fact_across_cut_includes_borrowed_suffix_only_once(self):
        left = [dict(paragraph("The invoice was 90"), end_ms=60000),
                paragraph("dollars before tax", 60000, 1)]
        right = [paragraph("The invoice was 19 euros before tax", 59000)]
        hints = {0: [(57000, 57500), (57500, 58500), (58500, 59000), (59000, 59700)],
                 1: [(60100, 60500), (60500, 61000), (61000, 61500)]}
        (owner, check), = compare(left, right, hints=hints, limit_ms=65000)
        self.assertEqual(owner, 0)
        self.assertEqual(check["kinds"], ["number"])
        self.assertEqual(check["clip"], dict(start_ms=56500, end_ms=63000))
        del hints[1]
        (_, missing), = compare(left, right, hints=hints, limit_ms=65000)
        self.assertNotIn("clip", missing)
        right = [paragraph("The invoice was 19 dollars before tax", 59000)]
        (_, local), = compare(left, right, hints=hints, limit_ms=65000)
        self.assertEqual(local["clip"], dict(start_ms=56500, end_ms=61700))

    def test_compound_dates_and_currency_changes(self):
        for left, right in [("4月1日", "1月4日"), ("明天", "后天"), ("周一", "周日"),
                            ("上午十点", "下午十点"), ("三十万元", "三十万美元"),
                            ("5 dollars", "5 euros"), ("1.2 million dollars", "1.2 million euros"),
                            ("15美元", "15欧元"), ("100日元", "100人民币")]:
            with self.subTest(left=left, right=right):
                a, b = [paragraph(f"双方确认 {v} 以后再签字") for v in (left, right)]
                self.assertEqual([c["kinds"] for _, c in compare([a], [b])], [["number"]])

    def test_calendar_and_money_formats(self):
        for left, right in [("五月十号", "5月10日"), ("星期日", "周天"), ("下周三", "下星期三"),
                            ("五十元", "￥50"), ("三百万美元", "$300万"), ("5 euros", "€5")]:
            with self.subTest(left=left, right=right):
                a, b = [paragraph(f"双方确认 {v} 以后再签字") for v in (left, right)]
                self.assertEqual(list(compare([a], [b])), [])

    def test_compound_time_anchor_still_supports_negation(self):
        a, b = [paragraph(text) for text in ("今天不发货", "今天发货")]
        self.assertEqual(next(compare([a], [b]))[1]["kinds"], ["negation"])

    def test_show_numeric_grouping_when_compact_excerpts_look_identical(self):
        a, b = [paragraph(text) for text in ("结果为六百分之一以上", "结果为六，百分之一以上")]
        check = next(compare([a], [b]))[1]
        self.assertNotEqual(check["primary"], check["alternate"])
        self.assertIn("六百", check["primary"])
        self.assertIn("六 百分之一", check["alternate"])

    def timed_draft(self):
        doc = transcript("计划今天提交，计划今天不提交报告。")
        doc["duration"] = 15
        doc["paragraphs"][0]["end_ms"] = 15000
        doc["windows"] = [dict(start=0, end=15, result=dict(text=doc["text"]))]
        words = [dict(text=c, start=i, end=i+.5) for i, c in enumerate("计划今天提交计划今天不提交报告")]
        doc["playback"] = dict(windows=[dict(window=0, status="aligned", tokens=words)])
        return doc

    def test_focus_uses_position_of_second_repeated_phrase(self):
        doc = self.timed_draft()
        other = dict(transcript("计划今天提交，计划今天提交报告。"), duration=15)
        attach(doc, other)
        check, = doc["paragraphs"][0]["fact_checks"]
        self.assertEqual(check["clip"], {"start_ms": 6000, "end_ms": 13500})
        self.assertEqual(doc["paragraphs"][0]["text"], doc["text"])

    def test_unusable_alignment_still_returns_text_hint(self):
        for defect in ("wrong_text", "window_only", "out_of_order"):
            doc = self.timed_draft()
            entry = doc["playback"]["windows"][0]
            if defect == "wrong_text":
                entry["tokens"][0]["text"] = "原"
            elif defect == "window_only":
                entry["status"] = "window_only"
            else:
                entry["tokens"][6]["end"] = 29
            attach(doc, dict(transcript("计划今天提交，计划今天提交报告。"), duration=15))
            check, = doc["paragraphs"][0]["fact_checks"]
            self.assertNotIn("clip", check)

    def test_never_correct_or_move_paragraph(self):
        base = transcript("预计不会影响这次项目的交付时间。")
        second = transcript("预计会影响这次项目的交付时间。")
        attach(base, second)
        self.assertEqual(base["fact_review"], dict(model="test", count=1))
        p = base["paragraphs"][0]
        self.assertEqual(p.pop("fact_checks")[0]["kinds"], ["negation"])
        self.assertEqual(p, paragraph(base["text"]))

    def test_anchors_reject_unrelated_or_distant_material(self):
        p = paragraph("We do not approve this request.")
        for candidate in (paragraph("Approve this request."), paragraph("We do approve this request.", 60000),
                          paragraph("We do not approve this request."), paragraph("We do not")):
            self.assertEqual(list(compare([p], [candidate])), [])

    def test_missing_negation_owned_by_following_paragraph(self):
        left = [paragraph("The meeting ended."), paragraph("The team will approve this.", 5000, 1)]
        right = [paragraph("The meeting ended. The team won't approve this.")]
        index, check = next(compare(left, right))
        self.assertEqual(index, 1)
        self.assertIn("won't", check["alternate"])
        self.assertEqual(check["kinds"], ["negation"])

    def test_numeric_value_scale_sign_and_currency(self):
        for left, right in [("− 2.1", "2.1"), ("3.5%", "35%"), ("$2", "€2"),
                            ("2 million", "2 billion"), ("10", "100"), ("$4.50", "")]:
            a, b = [paragraph(f"The change was {v} per share today.") for v in (left, right)]
            with self.subTest(left=left):
                self.assertEqual(next(compare([a], [b]))[1]["kinds"], ["number"])

    def test_formatting_variants_are_not_alerts(self):
        for left, right in [("$0.54", "54 cents"), ("25 percent", "25%"), ("1,200", "1200"),
                            ("$200", "200"), ("3.50", "3.5"), ("one", "1")]:
            a, b = [paragraph(f"The change was {v} per share today.") for v in (left, right)]
            self.assertEqual(list(compare([a], [b])), [], left)

    def test_wrong_source_and_duration_fail_without_attaching(self):
        base = transcript("预计不会影响这次项目的交付时间。")
        for invalid in [dict(source=dict(sha256="a"*64)), dict(duration=8)]:
            with self.assertRaises(ValueError):
                attach(base, dict(transcript("预计会影响这次项目的交付时间。"), **invalid))
            self.assertNotIn("fact_review", base)
            self.assertNotIn("fact_checks", base["paragraphs"][0])

    def test_second_asr_failure_removes_private_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "transcript.json"
            other = target.with_name("facts.json")
            def fail(*args, **kwargs):
                other.write_text("incomplete")
                raise subprocess.CalledProcessError(4, "asr-tool")
            with patch("fact_review.subprocess.run", fail), self.assertRaises(subprocess.CalledProcessError):
                review(transcript("hi"), "worker", "audio", target, lambda *_: None)
            self.assertFalse(other.exists())

    def test_spoken_dates_money_negatives_and_scales(self):
        for left, right in [("三十五万元", "十五万元"), ("三十五万元", "15万元"),
                            ("负三点五万元", "3.5万元"), ("百分之三点五", "35%"),
                            ("五月十号", "六月十号"), ("两个人", "五个人"),
                            ("十二万", "十二亿"), ("二零二四年", "2025年"),
                            ("seven million", "nine million"), ("10天", "10年"),
                            ("June 15", "July 15"), ("15 weeks", "15 days")]:
            with self.subTest(left=left, right=right):
                a, b = [paragraph(f"双方确认{v}以后再签字") for v in (left, right)]
                self.assertEqual(next(compare([a], [b]))[1]["kinds"], ["number"])

    def test_consistent_spoken_amounts_and_dates(self):
        for left, right in [("三十五万元", "35万元"), ("三十五万元", "350,000元"),
                            ("三万五千元", "35000元"), ("百分之三点五", "3.5%"),
                            ("二〇二六年五月十日", "2026年5月10日"),
                            ("一千零七十五万", "1075万"), ("两百元", "200元"),
                            ("负三点五万", "−35000"), ("七万零五元", "70005元"),
                            ("seven and a half million", "7.5 million")]:
            with self.subTest(left=left, right=right):
                a, b = [paragraph(f"双方确认{v}以后再签字") for v in (left, right)]
                self.assertEqual(list(compare([a], [b])), [])

    def test_cross_group_negation_and_scale_owned_once(self):
        for left, right in [("not change", "change"), ("1.7", "$1.7 million")]:
            with self.subTest(left=left):
                one = [dict(paragraph("We discussed the price before"), end_ms=60000),
                       paragraph(f"{left} in this document", 60000, 1)]
                other = [paragraph(f"the price before {right} in this document", 59000)]
                self.assertEqual([i for i, _ in compare(one, other)], [1])

    def test_repeated_text_far_apart_in_same_minute(self):
        a = [paragraph("We do not approve the request"), paragraph("Thank you", 45000, 1)]
        b = [paragraph("We do approve the request", 35000)]
        self.assertEqual(list(compare(a, b)), [])

    def test_empty_secondary_does_not_claim_success(self):
        base = transcript("今天不发货")
        for other in (dict(transcript(""), paragraphs=[]), dict(transcript("same"), duration=float("nan"))):
            with self.assertRaises(ValueError):
                attach(base, other)
            self.assertNotIn("fact_review", base)

    def test_missing_spoken_duration_or_payment_in_either_draft(self):
        for amount in ("三天", "五周", "三小时", "seven days", "one month", "five dollars",
                       "twenty-five percent", "two point five million"):
            with self.subTest(amount=amount):
                a, b = [paragraph(f"双方同意{v}以后再签字") for v in (amount, "")]
                for first, second in ((a, b), (b, a)):
                    self.assertEqual([c["kinds"] for _, c in compare([first], [second])], [["number"]])

    def test_spoken_decimal_and_compound_values(self):
        for phrase, digits in [("two point five million", "2.50 million"),
                               ("twenty-five days", "25 days"),
                               ("one hundred and thirty eight", "138"),
                               ("five hundred", "500"), ("zero point zero six", "0.06")]:
            with self.subTest(phrase=phrase):
                a, b, c = [paragraph(f"The estimate is {v} for the next period.")
                           for v in (phrase, digits, digits.replace(digits[0], "9", 1))]
                self.assertEqual(list(compare([a], [b])), [])
                self.assertEqual(next(compare([a], [c]))[1]["kinds"], ["number"])

    def test_mixed_phrase_disagreement_in_either_direction_preserves_raw_text(self):
        for primary, alternate in (("下周", "next week"), ("next week", "下周")):
            base = transcript(f"我们安排{primary}上线试用。")
            second = transcript(f"我们安排{alternate}上线试用。")
            initial = base["text"]
            attach(base, second)
            self.assertEqual(base["fact_review"]["count"], 1)
            p = base["paragraphs"][0]
            self.assertEqual(p["text"], initial)
            self.assertEqual(p["fact_checks"][0]["kinds"], ["language"])
            self.assertIn(alternate, p["fact_checks"][0]["alternate"])

    def test_no_phrase_alert_for_standalone_words_or_unanchored_speech(self):
        for a, b in [("预算", "budget"), ("", "next week"), ("发布", "上线"),
                     ("next week", "next month"), ("报告", "a 报告")]:
            left, right = [paragraph(f"我们安排{v}以后复查") for v in (a, b)]
            self.assertEqual(list(compare([left], [right])), [])
        self.assertEqual(list(compare([paragraph("下周上线")], [paragraph("next week 上线")])), [])
