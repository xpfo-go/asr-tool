import unittest

from lab.experiments.recognition.offline_consensus import repair
from lab.experiments.recognition.offline_spacing import restore_spacing
from lab.metrics.quality import compare, review


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.raw = dict(id="a", split="dev", domain="mixed", model="base", network_denied=True,
                        audio_sha256="audio", reference_sha256="ref", manifest_sha256="manifest",
                        speaker_scoring_applicable=False, reference_characters=10, character_errors=4,
                        reference_english_words=5, english_word_errors=1, elapsed_seconds=2)
        self.reviewed = dict(id="a", raw="嗯，那个，我们，我们明天再讨论。", delivered="明天我们再讨论。",
                             meaning_preserved=True, facts_preserved=True, needs_cleanup=True,
                             clearer=True, raw_ready=False, ready_to_use=True, fallback=False)

    def test_slower_candidate_can_improve_cer_and_harm_english(self):
        other = dict(self.raw, id="b", reference_characters=90, character_errors=6)
        better = dict(self.raw, character_errors=1, elapsed_seconds=20, english_word_errors=3)
        result = compare([self.raw, other], [other, better])
        self.assertEqual(result["candidate"]["cer"], .07)
        self.assertEqual(result["candidate"]["english_wer"], .4)
        self.assertEqual(result["candidate_minus_baseline"]["a"]["english_word_errors"], 2)

    def test_rejects_unpaired_audio_and_mixed_scoring(self):
        for change in (dict(id="b"), dict(audio_sha256="different"), dict(reference_sha256="other"),
                       dict(split="acceptance"), dict(speaker_scoring_applicable=True),
                       dict(reference_english_words=9)):
            with self.assertRaises(ValueError):
                compare([self.raw], [dict(self.raw, **change)])

    def test_readability_cannot_offset_semantic_loss_or_fallback(self):
        bad = dict(self.reviewed, id="b", delivered="今天我们再讨论。", facts_preserved=False)
        unchanged = dict(self.reviewed, id="c", delivered=self.reviewed["raw"], clearer=False,
                         ready_to_use=False, fallback=True)
        result = review([self.reviewed, bad, unchanged])
        self.assertEqual(result["useful_rate"], 1 / 3)
        self.assertEqual(result["meaning_or_fact_failures"], ["b"])
        self.assertEqual(result["fallbacks"], 1)
        self.assertIsNone(review([dict(unchanged, needs_cleanup=False)])["useful_rate"])

    def test_offline_spacing_uses_matching_words_only(self):
        raw = "嗯 PLEASECONFIRMTHEDELIVERYTIME 编号 ID123"
        evidence = "please confirm the delivery time ID"
        self.assertEqual(restore_spacing(raw, evidence), "嗯 PLEASE CONFIRM THE DELIVERY TIME 编号 ID123")
        self.assertEqual(restore_spacing(raw, "a completely different meeting"), raw)
        self.assertEqual(restore_spacing(raw, ""), raw)
        tagged = "ID_PLEASECONFIRMTHEDELIVERYTIME"
        self.assertEqual(restore_spacing(tagged, evidence), tagged)

    def test_consensus_preserves_identifiers_and_requires_two_votes_for_letter_edits(self):
        raw = ["明天 PLEASECONFIRMTHEDELIVARYTIME", " ID_SHIPMENTDATE SHIPMENTDATE123"]
        vote = "please confirm the delivery time ID shipment date shipment date"
        result = repair(raw, vote, vote)
        self.assertIn("DELIVERY", result[0].replace(" ", ""))
        self.assertEqual(result[1], raw[1])
        self.assertEqual(repair(raw, vote, "")[0].replace(" ", ""), raw[0].replace(" ", ""))
        self.assertEqual(repair(raw, "", ""), raw)

    def test_review_requires_explicit_consistent_judgements(self):
        for data in ([], [self.reviewed] * 2, [dict(self.reviewed, fallback=True)],
                     [dict(self.reviewed, meaning_preserved="false")]):
            with self.assertRaises(ValueError):
                review(data)


class OverlapDiagnosisTests(unittest.TestCase):
    def test_repeat_screen_reports_without_mutating_speech(self):
        from lab.experiments.meetings.overlap_errors import repetition_flags
        window = dict(start=2, end=5, result=dict(text="就是，" * 12))
        self.assertEqual(repetition_flags([window]), [dict(start=2, end=5, period=2, characters=24)])
        self.assertEqual(window["result"]["text"], "就是，" * 12)
        self.assertEqual(repetition_flags([dict(window, result=dict(text="对对对，明天再讨论。"))]), [])

    def test_retry_coverage_requires_exact_samples_and_completed_generation(self):
        from lab.experiments.meetings.overlap_errors import check_coverage
        w = dict(start=0, end=1, samples=16000, generation_tokens=8, token_budget=10, retried=True)
        tail = dict(w, start=1, end=2, retried=False)
        self.assertEqual(check_coverage([w, tail], 32000)["retried_windows"], 1)
        for windows in ([w], [w, w], [dict(w, samples=15999), tail], [dict(w, generation_tokens=10), tail]):
            with self.assertRaises(ValueError):
                check_coverage(windows, 32000)

    def test_full_utterance_deletion_excludes_short_interjections_and_partial_matches(self):
        from lab.experiments.meetings.overlap_errors import diagnose
        words = [dict(speaker="a", start=i, end=i+1, text=t)
                 for i, t in enumerate(["甲乙丙丁戊己", "嗯", "一二三四五六"])]
        ref = dict(words=words, turns=words, text=" ".join(w["text"] for w in words))
        self.assertEqual(diagnose(ref, "一")["long_units"]["none"], dict(units=2, fully_deleted=1))

    def test_overlap_uses_union_and_ignores_same_speaker(self):
        from lab.experiments.meetings.overlap_errors import overlap_group
        word = dict(speaker="a", start=0, end=10)
        other = dict(speaker="b", start=2, end=6)
        self.assertEqual(overlap_group(word, [word]), "none")
        self.assertEqual(overlap_group(word, [word, other, dict(other, speaker="c")]), "partial")
        self.assertEqual(overlap_group(word, [other, dict(other, start=4, end=7)]), "majority")

    def test_reference_deletions_and_unassigned_insertions(self):
        from lab.experiments.meetings.overlap_errors import diagnose
        words = [dict(speaker="a", start=0, end=2, text="甲乙"),
                 dict(speaker="b", start=1, end=2, text="丙丁")]
        ref = dict(words=words, turns=words, text="甲乙 丙丁")
        self.assertEqual(diagnose(ref, "甲丁")["groups"]["majority"]["delete"], 2)
        self.assertEqual(diagnose(ref, "甲乙丙丁戊")["insertions"], 1)
        with self.assertRaises(ValueError):
            diagnose(dict(ref, text="甲乙"), "甲")


class BilingualGuardTests(unittest.TestCase):
    def test_single_model_rechecks_only_english_on_identical_audio(self):
        from types import SimpleNamespace
        from lab.experiments.recognition.mixed_guard import LARGE_ID
        from mixed_qwen import single_model_draft, attach_alternatives
        calls = []
        rows = [("Chinese", "纯中文"), ("English", "英文 and 中文"), ("French", "bonjour"),
                ("English", "Only English"), ("English", ""), ("English", "Keep this")]
        size = 60 * 16000
        audio = b"".join(bytes([i])*size for i in range(len(rows)))

        class Model:
            def generate(self, chunk, *, language, **kwargs):
                i = chunk[0]
                calls.append((i, language))
                if language is None:
                    tag, text = rows[i]
                elif i == 5:
                    raise RuntimeError("optional pass failed")
                else:
                    tag, text = language, "我们介绍下一季度工作进展以及 project management tools"
                return SimpleNamespace(segments=[{}], generation_tokens=20, text=text, language=[tag])

        result = single_model_draft(Model(), audio, lambda _: None)
        self.assertEqual(calls, [(i, None) for i in range(6)] + [(3, "Chinese"), (5, "Chinese")])
        self.assertEqual(result["primary_model"], LARGE_ID)
        self.assertEqual(result["backup_model"], LARGE_ID)
        self.assertIn("Only English", result["primary_text"])
        self.assertEqual(result["text"], result["primary_text"])
        self.assertFalse(result["checks"][0]["replaced"])
        result["paragraphs"] = [dict(start_ms=180000, end_ms=240000, text="Only English")]
        attach_alternatives(result)
        self.assertIn("project management tools", result["paragraphs"][0]["language_alternative"])
        self.assertEqual(result["paragraphs"][0]["text"], "Only English")
        self.assertTrue(result["text"].endswith("Keep this"))
        self.assertEqual(result["checks"][0]["reason"], "missing_han")
        self.assertEqual(result["checks"][1]["error"], "RuntimeError")
        self.assertFalse(result["checks"][1]["replaced"])

    def test_requires_mixed_backup_and_complete_script_loss(self):
        from lab.experiments.recognition.mixed_guard import choose
        backup = "我们介绍下一季度工作进展以及 project management tools"
        self.assertEqual(choose("Today we introduce the tools", backup), (backup, "missing_han"))
        self.assertEqual(choose("今天介绍工具", backup), (backup, "missing_latin"))
        self.assertEqual(choose("今天介绍 tools", backup), ("今天介绍 tools", None))
        self.assertEqual(choose("tools", "今天介绍 project management tools"), ("tools", None))
        self.assertEqual(choose("tools", "今天给大家介绍下一季度的工作进展"), ("tools", None))

    def test_never_mix_different_time_intervals(self):
        from lab.experiments.recognition.mixed_guard import select, LARGE_ID, Q8_ID
        window = dict(start=0, end=2, samples=32000, result=dict(text="test"))
        primary = dict(model=LARGE_ID, windows=[window])
        alternate = dict(model=Q8_ID, windows=[dict(window, end=3)])
        with self.assertRaisesRegex(ValueError, "Window mismatch"):
            select(primary, alternate)
        with self.assertRaises(ValueError):
            select(primary, dict(alternate, windows=[]))

    def test_selective_backup_preserves_original_and_interval(self):
        from lab.experiments.recognition.mixed_guard import review as review_mixed, LARGE_ID, Q8_ID
        one = dict(start=0, end=1, samples=16000, result=dict(text="中文 and English"))
        two = dict(start=1, end=2, samples=16000, result=dict(text="only English"))
        primary = dict(model=LARGE_ID, settings=dict(language="auto"), duration=2, windows=[one, two])
        calls = []

        def second_pass(start, stop):
            calls.append((start, stop))
            return [dict(one, result=dict(text="我们介绍下一季度工作进展以及 project management tools"))]

        result = review_mixed(primary, second_pass)
        self.assertEqual(calls, [(16000, 32000)])
        self.assertEqual([w["model"] for w in result["windows"]], [LARGE_ID, Q8_ID])
        self.assertEqual(result["windows"][1]["start"], 1)
        self.assertEqual(result["checks"][0]["primary"]["text"], "only English")
        self.assertNotIn("only English", result["text"])
        self.assertEqual(two["result"]["text"], "only English")
        with self.assertRaisesRegex(ValueError, "interval"):
            review_mixed(primary, lambda *_: [dict(one, samples=1)])
        with self.assertRaisesRegex(ValueError, "timeline"):
            review_mixed(dict(primary, duration=3), second_pass)
