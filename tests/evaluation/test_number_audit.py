import unittest

from lab.validation.number_audit import inspect_numbers, spoken_forms


class NumberAuditTest(unittest.TestCase):
    def test_cross_model_audit_keeps_original_segments(self):
        from lab.validation.number_audit import raw_transcript
        self.assertEqual(raw_transcript({"windows": [{"result": {"text": "五月"}}]}), "五月")
        raw = {"text": "5月", "segments": [{"text": "5"}, {"text": "月"}]}
        self.assertEqual(raw_transcript(raw), "5月")
        with self.assertRaisesRegex(ValueError, "raw transcript"):
            raw_transcript(dict(raw, text="6月"))

    def test_calendar_cardinal_and_scale(self):
        for number, spoken in [("1979", "一九七九"), ("19500", "一万九千五百"),
                               ("21", "二十一"), ("200", "两百"), ("2008", "二千零八"),
                               ("10", "十"), ("10001", "一万零一")]:
            self.assertIn(spoken, spoken_forms(number))
        self.assertNotIn("一千二", spoken_forms("1200"))
        self.assertNotIn("一百二十", spoken_forms("102"))

    def test_integer_sensitivity_only_removes_unambiguous_spelling_differences(self):
        from lab.validation.number_audit import integer_sensitivity
        source = "共有21人出席，另有300人缺席。"
        both = integer_sensitivity(source, "共有二十一人出席，另有三百人缺席。")
        self.assertEqual((both["matched"], both["errors"]), (2, 0))
        wrong = integer_sensitivity(source, "共有二十人出席，另有三百人缺席。")
        self.assertEqual(wrong["matched"], 1)
        self.assertGreater(wrong["errors"], 0)
        self.assertEqual(integer_sensitivity("人数为21名。人数为21名。", "人数为二十一名。")["matched"], 0)

    def test_context_and_actual_value(self):
        for raw, outcome in [("四千八百九十二", "spoken"), ("4,892", "digits"),
                             ("四千二百九十二", "review"), ("4292", "review"),
                             ("48.92", "review"), ("-4892", "review"), ("", "review")]:
            result = inspect_numbers("高峰是4892米的文", f"高峰是{raw}米的文")
            self.assertEqual(result[0]["outcome"], outcome)
        self.assertEqual(inspect_numbers("詹姆斯等，1995年记载", "詹姆斯等，一九九五年记载")[0]["outcome"], "spoken")

    def test_repeated_context_does_not_establish_a_match(self):
        source = "最高峰是4892米的山。最高峰是4892米的山。"
        self.assertEqual([x["outcome"] for x in inspect_numbers(source, source)], ["unresolved"] * 2)
        self.assertEqual(inspect_numbers("价格为-12.5元。另有3.14元。", ""), [])

    def test_repeated_values_keep_separate_source_intervals(self):
        from lab.validation.number_audit import locate
        ref = dict(text="约有 21 人。 另有 21 人。",
                   words=[dict(text="约有 21 人。", start=1, end=3),
                          dict(text="另有 21 人。", start=4, end=6)])
        results = locate(ref, inspect_numbers(ref["text"], "约有二十一人。另有21人。"))
        self.assertEqual([r["clip_start"] for r in results], [1, 4])
        with self.assertRaises(ValueError):
            locate(dict(ref, text="转写不一致"), results)

    def test_paired_cuts_use_clip_interiors_and_count_final_insertions(self):
        from lab.datasets.mandarin_cuts import cost_by_clip, compare
        ref = dict(text="甲乙 丙丁", words=[dict(text="甲乙", start=1, end=3),
                                             dict(text="丙丁", start=4, end=6)])
        def replay(cut):
            windows = [dict(end=cut, result=dict(text="甲乙")), dict(end=7, result=dict(text="戊丙丁己"))]
            return {"replay": ("audio", "ref", cost_by_clip(ref, windows))}
        result = compare(replay(2), replay(4))
        self.assertEqual(result["totals"]["baseline_only"]["clips"], 1)
        self.assertEqual(result["totals"]["neither"]["candidate"], 2)
        with self.assertRaises(ValueError):
            compare(replay(2), {"replay": ("other", "ref", [])})

    def test_script_costs_and_names_are_diagnostics_only(self):
        from lab.datasets.mandarin_cuts import cost_by_clip, parenthetical_names
        self.assertEqual(parenthetical_names("（Las Cañitas） (CEP) （包括 APS）"), ["Las Cañitas", "CEP"])
        text = "委员（CEP）"
        ref = dict(text=text, words=[dict(text=text, start=0, end=1)])
        unit, = cost_by_clip(ref, [dict(end=1, result=dict(text="委员"))])
        self.assertEqual(unit["errors"], 3)
        self.assertEqual(unit["by_script"], {"delete_latin": 3})
        self.assertEqual(unit["names_for_review"], ["CEP"])

    def test_reviewed_parenthetical_depends_on_recording_and_context(self):
        from lab.experiments.recognition.mandarin_listening import reviewed_text
        readings = {}
        unit = dict(start=172.18, text="委员会（CEP）（包括 APS）")
        self.assertEqual(reviewed_text("02", unit, readings), "委员会(CEP)(包括 APS)")
        self.assertEqual(reviewed_text("02", dict(unit, start=74.22), readings), "委员会(包括 APS)")
        self.assertEqual(unit["text"], "委员会（CEP）（包括 APS）")
        with self.assertRaises(ValueError):
            reviewed_text("02", unit, readings)
