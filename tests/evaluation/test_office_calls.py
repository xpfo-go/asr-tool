import json
from pathlib import Path
import tempfile
import unittest

from lab.benchmarks.evaluate import score
from lab.metrics.metrics import correction_scores, error_counts
from lab.datasets.office_calls import parse, verify_blob
from lab.metrics.office_facts import literal, screen, total
from lab.validation.provenance import sha256, validate_case
from lab.metrics.quality import compare


class CallTests(unittest.TestCase):
    def test_untimed_references_cannot_establish_diarization_or_word_times(self):
        ref = dict(id="call", domain="english-call-mono", split="dev", text_timing=None,
                   text="we agree", untimed_tokens=["we", "agree"], duration=1, turns=[],
                   speaker_scoring_applicable=False)
        hyp = dict(duration=1, text="we agree", language="en",
                   segments=[dict(start=0, end=1, text="we agree", speaker=None)])
        result = score(ref, hyp, speakers=False)
        self.assertIsNone(result["overlap_seconds"])
        self.assertEqual(result["word_errors"], 0)
        with self.assertRaises(ValueError):
            score(ref, hyp, speakers=True)
        changes = [dict(start=0, end=1, original_text="we", corrected_text="we agree")]
        self.assertEqual(correction_scores(ref, changes)["unscored"], 1)

    def test_reference_requires_exact_text_and_verified_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            audio = case / "audio.wav"
            audio.write_bytes(b"fixture")
            ref = dict(id=case.name, text="$3.44", untimed_tokens=["$3.44"], duration=1,
                       speaker_scoring_applicable=False, audio_sha256=sha256(audio))
            (case/"reference.json").write_text(json.dumps(ref))
            validate_case(case, ref)
            for changes in [dict(untimed_tokens=["344"]), dict(text_timing="word"),
                            dict(speaker_scoring_applicable=True), dict(words=[])]:
                with self.assertRaises(ValueError):
                    validate_case(case, dict(ref, **changes))
            with self.assertRaises(ValueError):
                verify_blob(audio, "wrong")

    def test_sidecar_and_nested_annotations(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, side = Path(tmp)/"tokens", Path(tmp)/"side"
            path.write_text("token|speaker|ts|endTs|punctuation|case|tags|wer_tags\n"
                            "June|1||||UC|[]|['2']\n15|1||||LC|[]|['1', '2']\n")
            side.write_text('{"1":{"entity_type":"CARDINAL"},"2":{"entity_type":"DATE"}}')
            tokens, speakers, labels = parse(path, side)
            self.assertEqual(speakers, ["1", "1"])
            rows = list(screen(dict(untimed_tokens=tokens, entities=labels), "July 15"))
            self.assertEqual(total(rows)["CARDINAL"]["literal_match"], 1)
            self.assertEqual(total(rows)["DATE"]["literal_match"], 0)
            side.write_text('{"2":{"entity_type":"DATE"}}')
            with self.assertRaises(ValueError):
                parse(path, side)

    def test_general_wer_and_english_words_are_distinct(self):
        row = dict(id="file", split="dev", domain="english-call-mono", manifest_sha256="a",
                   model="a", speaker_scoring_applicable=False, audio_sha256="a", reference_sha256="b",
                   reference_characters=8, character_errors=1, reference_words=3, word_errors=1,
                   reference_english_words=2, english_word_errors=0, elapsed_seconds=1, network_denied=True)
        result = compare([row], [dict(row, word_errors=0, manifest_sha256="b")])
        self.assertEqual(result["baseline"]["wer"], 1/3)
        self.assertEqual(result["baseline"]["english_wer"], 0)
        self.assertEqual(result["candidate_minus_baseline"]["file"]["word_errors"], -1)
        with self.assertRaises(ValueError):
            compare([row], [dict(row, domain="english-call-downmix")])


class FactTests(unittest.TestCase):
    def test_currency_decimal_and_scale_survive_normalization(self):
        ref = dict(untimed_tokens="we gained $3.44 million today".split(),
                   entities=[dict(id="0", kind="MONEY", begin=2, end=3)])
        # Historical WER discards punctuation, so retain the independent literal check.
        self.assertEqual(error_counts("$3.44", "344")["errors"], 0)
        for value in ("344 million", "$344 million", "3.44 million", "$3.44 billion",
                      "$3.44", "-$3.44 million", "minus $3.44 million", "$3.44 million dollars"):
            row, = screen(ref, "we gained " + value + " today")
            self.assertFalse(row["literal_match"], value)
            self.assertEqual(row["expected"], "$3.44 million")
        row, = screen(ref, "We gained $3.44 million, today.")
        self.assertTrue(row["literal_match"])
        self.assertNotEqual(literal("35%"), literal("35"))

    def test_missing_negation_and_names_remain_in_denominator(self):
        ref = dict(untimed_tokens="Do not email the city council".split(),
                   entities=[dict(id="1", kind="ORG", begin=4, end=6)])
        rows = list(screen(ref, "Do email the city investment council"))
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(not r["literal_match"] for r in rows))
        self.assertEqual(total(rows)["NEGATION_CUE"]["n"], 1)
        self.assertEqual(total(list(screen(ref, "")))["ORG"]["n"], 1)

    def test_same_value_elsewhere_does_not_restore_omitted_mention(self):
        ref = dict(untimed_tokens="today $4 yesterday $4".split(),
                   entities=[dict(id=str(i), kind="MONEY", begin=i, end=i+1) for i in (1, 3)])
        rows = list(screen(ref, "today yesterday $4"))
        self.assertEqual([r["literal_match"] for r in rows], [False, True])
        with self.assertRaises(ValueError):
            list(screen(dict(ref, entities=ref["entities"]*2), "today $4"))


class PlaybackTests(unittest.TestCase):
    def test_split_words_and_deleted_mentions(self):
        from lab.experiments.recognition.office_review import segment_intervals, hint
        raw = dict(text=" test worked", duration=7,
                   segments=[dict(start=0, end=1, text=" te"), dict(start=1, end=3, text="st"),
                             dict(start=5, end=7, text=" worked")])
        result = segment_intervals(raw)
        self.assertEqual(result, [(0, 3), (5, 7)])
        self.assertEqual(hint(result, (1, 1), 7), [0, 7])
        self.assertEqual(hint(result, (1, 2), 7), [4, 7])
        self.assertIsNone(hint([], (0, 0), 1))
        with self.assertRaises(ValueError):
            hint(result, (0, 3), 7)
        with self.assertRaises(ValueError):
            segment_intervals(dict(raw, text="test worked"))

    def test_paired_checks(self):
        from lab.experiments.recognition.office_review import paired
        row = dict(id="n", expected="one", kind="CARDINAL", begin=0, end=1,
                   literal_match=True, review_group="random")
        self.assertEqual(list(paired([row], [dict(row, literal_match=False)]))[0][2], "whisper_only")
        for other in ([], [dict(row, expected="two")], [dict(row, review_group="stratified")]):
            with self.assertRaises(ValueError):
                list(paired([row], other))


class MoneyTests(unittest.TestCase):
    def test_decimal_conversion_is_conservative(self):
        from lab.experiments.recognition.money_probe import dollars
        self.assertEqual(dollars(["$0.39"]), dollars(["39", "cents"]))
        self.assertEqual(dollars(["$8.07", "million"]), 8070000)
        self.assertEqual(dollars(["8.07", "million", "dollars"]), 8070000)
        for text in ("$100 cents", "0.5 cents", "40", "30 million", "$3 to $5", "-$7", "$1,20"):
            self.assertIsNone(dollars(text.split()))

    def test_literal_value_and_missing_coverage_stay_separate(self):
        from lab.experiments.recognition.money_probe import numeric_mentions
        ref = dict(untimed_tokens="at $0.39 per share".split())
        for words, status in [("$0.39", "literal"), ("39 cents", "equal_value"),
                              ("39 dollars", "different_value"), ("39", "unresolved"),
                              ("", "empty_span"), ("minus 39 cents", "unresolved")]:
            row, = numeric_mentions(ref, f"at {words} per share")
            self.assertEqual(row["status"], status)
        row, = numeric_mentions(ref, "around 39 cents per share")
        self.assertEqual(row["status"], "unresolved")


class NegationTests(unittest.TestCase):
    def test_negation_disagreements(self):
        from lab.experiments.recognition.negation_review import differences, tokens
        for one, two in [("We don’t plan to ship", "We plan to ship"), ("不要 approve", "要 approve")]:
            row, = differences(tokens(one), tokens(two))
            self.assertEqual(len(row["whisper_cues"]), 1)
            self.assertEqual(row["qwen_cues"], [])
        self.assertEqual(list(differences(tokens("NO action."), tokens("no action"))), [])

    def test_mismatched_waveforms_are_rejected(self):
        from unittest.mock import patch
        from lab.experiments.recognition.negation_review import run
        with patch("lab.experiments.recognition.negation_review.load",
            side_effect=[{"id": ("w", "sha", {})}, {"id": ("q", "sha", {})}]):
            with self.assertRaisesRegex(ValueError, "waveform"):
                list(run("one", "two"))
