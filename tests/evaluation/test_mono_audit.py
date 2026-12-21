import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile
import wave

from evaluation.validation.audit_evidence import describe
from evaluation.validation.mono_audit import align, excerpt, flags, sample, select, stratum, write
from evaluation.validation.split_guard import check_splits, exposed, frozen_development, source_digest, validate_prior


class AuditTest(unittest.TestCase):
    def test_sample_does_not_depend_on_order_or_results(self):
        keys = [str(i) for i in range(40)]
        draw = sample(keys, 123, 25)
        self.assertEqual(draw, sample(keys[::-1], 123, 25))
        with self.assertRaises(ValueError):
            sample(keys + keys, 123, 25)
        rows = {k: dict(errors=1, delete=1, length=1) for k in keys}
        rows[draw[0]] = {"errors": 0}
        selection, sizes = select(rows, {"random": draw, "seed": 123}, 5)
        self.assertEqual(sizes, {"omitted": 15})
        self.assertEqual(len(selection), 30)
        self.assertEqual([k for k, v in selection.items() if v == "random"], draw)

    def test_whole_alignment_keeps_boundary_insertions_and_trailing_text(self):
        ref = {"text": "甲乙 丙丁", "words": [{"text": "甲乙"}, {"text": "丙丁"}]}
        a, b = align(ref, "前甲乙中丙丁尾")
        self.assertEqual((a["aligned"], b["aligned"]), ("前甲乙", "中丙丁尾"))
        self.assertEqual((a["insert"], b["insert"]), (1, 2))
        self.assertEqual(stratum(b), "insert")
        self.assertTrue(all(stratum(r) == "omitted" for r in align(ref, "")))
        with self.assertRaises(ValueError):
            align(dict(ref, text="甲"), "甲")

    def test_words_and_flags(self):
        units = [dict(text="No.", start=0, end=2, speaker="A"),
                 dict(text="(Hi) [UNK] 11", start=1, end=3, speaker="B")]
        rows = align(dict(text="No. (Hi) [UNK] 11", words=units), "no hi there 11", True)
        self.assertEqual(rows[1]["substitute"], 1)
        self.assertEqual(flags(units[0], units), ["negation", "overlap"])
        self.assertEqual(set(flags(units[1], units)), {"latin_parenthesis", "digits", "unknown", "overlap"})

    def test_unverified_is_not_a_vote(self):
        r = dict(text="甲", blind_fr=None, blind_large="乙", near_fr="甲", near_large="甲")
        counts = describe([r])
        self.assertEqual(counts["complete"], 0)
        self.assertEqual(counts["blind_fr_unverified"], 1)
        self.assertEqual(counts["both_miss_far_match_headset"], 0)
        self.assertEqual(describe([dict(r, blind_fr="乙")])["both_miss_far_match_headset"], 1)

    def test_export_preserves_source_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp)/"a.wav", Path(tmp)/"b.wav"
            with wave.open(str(source), "wb") as f:
                f.setparams((1, 2, 16000, 0, "NONE", ""))
                f.writeframes(bytes(8000))
            excerpt(source, .1, .2, target)
            with wave.open(str(target)) as f:
                self.assertEqual(f.getnframes(), 1600)
            with self.assertRaises(FileExistsError):
                write(target, {})
            with self.assertRaises(ValueError):
                excerpt(source, .1, .3, target)


class SplitTest(unittest.TestCase):
    def test_frozen_inventory_includes_all_development_inputs(self):
        frozen = frozen_development()
        self.assertEqual(len(frozen), 53)
        self.assertEqual(len(set(frozen.values())), len(frozen))
        for digest in frozen.values():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")

    def test_frozen_identity_uses_pcm_speakers_and_clips_not_count_or_order(self):
        original = dict(id="a", corpus="office", recording="one", split="dev",
                        pcm_sha256="abc", turns=[dict(speaker="a"), dict(speaker="b")],
                        source_clips=[dict(path="first.wav"), dict(path="second.wav")])
        other = dict(id="b", corpus="office", recording="two", split="dev")
        frozen = {row["id"]: source_digest(row) for row in (original, other)}
        validation = dict(other, id="c", recording="independent", split="validation")
        with patch("evaluation.validation.split_guard.frozen_development", return_value=frozen):
            reordered = dict(original, turns=original["turns"][::-1], source_clips=original["source_clips"][::-1])
            validate_prior([other, reordered], "validation")
            validate_prior([validation, original, other], "acceptance")
            with self.assertRaisesRegex(ValueError, "Incomplete prior"):
                validate_prior([original, other], "acceptance")
            for changed in [other, dict(original, pcm_sha256="other"), dict(original, turns=[]),
                            dict(original, source_clips=[]), dict(original, split="validation")]:
                with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, "frozen development"):
                    validate_prior([changed, other], "validation")
            with self.assertRaisesRegex(ValueError, "Cross-split"):
                validate_prior([other, original, dict(validation, pcm_sha256="abc")], "acceptance")

    def test_shared_source_in_multisource_replay(self):
        a = dict(corpus="office", split="dev", recording="phone")
        b = dict(a, split="validation", recording="mix", source_recordings=["laptop", "phone"])
        with self.assertRaises(ValueError):
            check_splits([a, b])
        with self.assertRaises(ValueError):
            check_splits([dict(a, split="acceptance", used_for_tuning=True)])
        with self.assertRaises(ValueError):
            check_splits([dict(a, split="test")])

    def test_near_far_and_repeated_readings(self):
        a = dict(corpus="ali", split="validation", recording="R1_M2_MS3")
        with self.assertRaises(ValueError):
            check_splits([a, dict(a, split="acceptance", recording="R1_M2_N_SPK42")])
        a = dict(corpus="fleurs", split="dev", source_clips=[dict(id=3, path="a.wav")])
        with self.assertRaises(ValueError):
            check_splits([a, dict(a, split="validation", source_clips=[dict(id=3, path="b.wav")])])

    def test_pcm_and_speaker_leakage(self):
        a = dict(corpus="office", recording="a", split="validation", turns=[dict(speaker="alice")])
        b = dict(a, recording="b", split="acceptance")
        with self.assertRaises(ValueError):
            check_splits([a, b])
        check_splits([a, b], speakers=False)
        with self.assertRaises(ValueError):
            check_splits([dict(a, pcm_sha256="x"), dict(b, corpus="other", pcm_sha256="x")])

    def test_previous_holdout_not_independent(self):
        with self.assertRaises(ValueError):
            check_splits(exposed() + [dict(corpus="ami", recording="EN2002b", split="acceptance")])


class DiagnosticTest(unittest.TestCase):
    def test_marker_does_not_absorb_neighbor_errors(self):
        from research.meetings.mono_sensitivity import marker_counts
        result = marker_counts("甲[UNK]乙", "前甲乙后", r"\[UNK\]")
        self.assertEqual(result["marked"], 3)
        self.assertEqual(result["delete"] + result["substitute"], 3)
        self.assertNotIn("insert", result)

    def test_order_does_not_change_speaker_stream(self):
        from research.meetings.mono_sensitivity import midpoint
        a = dict(start=0., end=4., speaker="A")
        b = dict(start=.5, end=1., speaker="B")
        self.assertEqual(midpoint([a, b]), [1, 0])
        with self.assertRaises(ValueError):
            midpoint([a, dict(b, speaker="A")])

    def test_review_disagreement_unknown_and_missing_are_pending(self):
        from research.dictation.review_diagnostic import consensus
        item = dict(group="random", text="甲", clip_sha256="a")
        decision = dict(cause="reference", evidence="audio", text="乙", clip_sha256="a")
        first = dict(reviewer="A", review_sha256="b", decisions={"k": decision})
        second = dict(first, reviewer="B")
        for other in ({}, {"k": dict(decision, text="丙")}, {"k": dict(decision, text="甲", cause="unclear")}):
            edits, stats = consensus({"k": item}, [first, dict(second, decisions=other)], "b")
            self.assertEqual(edits, {})
            self.assertEqual(stats["random"]["pending"], 1)
        edits, _ = consensus({"k": item}, [first, second], "b")
        self.assertEqual(edits, {"k": "乙"})
        self.assertEqual(item["text"], "甲")
        with self.assertRaises(ValueError):
            consensus({"k": item}, [first, first], "b")
        with self.assertRaises(ValueError):
            consensus({"k": item}, [first, second], "changed")
