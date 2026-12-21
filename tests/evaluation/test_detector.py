import tempfile
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

from lab.experiments.microphone_array.beam_detector import features, folds
from lab.experiments.microphone_array.beam_levels import HOP
from lab.experiments.microphone_array.beam_transcript import write_groups
from lab.experiments.dictation.headset_control import direction_map, summarize
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import BLOCK, FFT
from lab.experiments.microphone_array.spatial_meeting import CASES, OTHER_CASES, RATE


class HeadsetControlTests(unittest.TestCase):
    def test_mapping_ignores_early_speech_and_ambiguous_overlap(self):
        block = BLOCK / RATE
        words = [dict(start=i*block, end=(i+10)*block, speaker=s)
                 for i, s in [(0, "a"), (10, "a"), (20, "b"), (30, "a"), (30, "b")]]
        scores = np.repeat([[1, 0], [0, 1], [1, 0], [1, 0]], 10, axis=0)
        self.assertEqual(direction_map(words, scores, 10*block), {"a": 1, "b": 0})
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            direction_map(words, np.ones_like(scores), 10*block)
        with self.assertRaisesRegex(ValueError, "Too few"):
            direction_map(words, scores, 20*block)

    def test_opening_and_exact_match_are_distinct(self):
        stats = summarize([dict(reference="租金", mono="谈租金", near="租金。", beam="租金房租"),
                           dict(reference="嗯", mono="", near="嗯", beam="嗯")])
        self.assertEqual(stats["mono"]["opening"], 0)
        self.assertEqual(stats["mono"]["anywhere"], 1)
        self.assertEqual(stats["mono"]["empty"], 1)
        self.assertEqual(stats["near"]["exact"], 2)
        self.assertEqual(stats["beam"]["opening"], 2)
        self.assertEqual(stats["beam"]["exact"], 1)
        self.assertEqual(stats["beam"]["insertions"], 2)


class BeamDetectorTests(unittest.TestCase):
    def test_each_development_meeting_scored_once_out_of_fold(self):
        for by_room in (True, False):
            seen = []
            for train, test in folds(by_room):
                self.assertFalse(set(train).intersection(test))
                self.assertCountEqual(train + test, CASES + OTHER_CASES)
                if by_room:
                    self.assertFalse({k.split("_")[0] for k in train} & {k.split("_")[0] for k in test})
                seen.extend(test)
            self.assertCountEqual(seen, CASES + OTHER_CASES)

    def test_features_permute_with_microphone_directions_and_cover_tail(self):
        rng = np.random.default_rng(2026)
        scores = rng.normal(size=(88, 3))
        levels = rng.random((88 * BLOCK // HOP + 5, 3))
        order = [2, 0, 1]
        for calibrated in (True, False):
            x = features(levels, scores, calibrated=calibrated)
            self.assertEqual(x.shape[:2], levels.shape)
            self.assertTrue(np.isfinite(x).all())
            y = features(levels[:, order], scores[:, order], calibrated=calibrated)
            np.testing.assert_allclose(x[:, order], y, atol=1e-6)
        with self.assertRaises(ValueError):
            features(levels[:-10], scores)
        with self.assertRaises(ValueError):
            features(-levels, scores)
        with self.assertRaises(ValueError):
            features(levels, np.zeros_like(scores), calibrated=True)

    def test_excerpt_write_respects_activity_and_partial_tail(self):
        import json
        with tempfile.TemporaryDirectory() as temp:
            wav = Path(temp)/"raw.wav"
            out = Path(temp)/"out"
            sf.write(wav, np.ones((RATE, 8))*.5, RATE)
            cov = np.tile(np.eye(8, dtype=np.complex64), (2, FFT//2+1, 1, 1))
            mask = np.zeros((5, 2), dtype=bool)
            mask[1:, 0] = True
            write_groups(wav, out, sha256(wav), mask, cov, samples=5*HOP+37)
            groups = json.loads((out/"groups.json").read_text())["groups"]
            self.assertEqual(groups[0]["spans"], [[HOP, 5*HOP+37]])
            self.assertFalse(groups[0]["separated"])
            self.assertEqual(sf.info(out/"00000.wav").frames, 4*HOP+37)
            with self.assertRaisesRegex(ValueError, "dimensions"):
                write_groups(wav, Path(temp)/"wrong", sha256(wav), mask, cov)


class DirectionCoverageTests(unittest.TestCase):
    def test_coverage_excludes_other_voices_empty_text_and_touching_intervals(self):
        from lab.experiments.dictation.detector_replay import coverage
        w = dict(start=1, end=2, text="公交车", speaker="s")
        groups = [
            dict(direction=0, spans=[(0, RATE)], text="公交车"),
            dict(direction=0, spans=[(RATE, RATE+4000)], text=""),
            dict(direction=1, spans=[(RATE, 2*RATE)], text="公交车"),
            dict(direction=0, spans=[(RATE+4000, RATE+8000)], text="公交"),
            dict(direction=0, spans=[(RATE+12000, 3*RATE)], text="车"),
        ]
        self.assertEqual(coverage(w, groups, {"s":0}), dict(start=1, end=2, coverage=.5,
                                                            opening_present=True, phrase_present=True))
        self.assertFalse(coverage(w, groups[:-1], {"s":0})["phrase_present"])
        self.assertEqual(coverage(w, groups, {})["coverage"], 0)


class BeamVadTests(unittest.TestCase):
    def test_pool_preserves_frame_clock_and_checks_tail(self):
        from lab.experiments.microphone_array.beam_vad import pool
        values = [.1, .3, .2, .6, .9]
        np.testing.assert_allclose(pool(values, 2*HOP+1), [.2, .4])
        with self.assertRaisesRegex(ValueError, "observations"):
            pool(values[:-1], 2*HOP+1)
        with self.assertRaisesRegex(ValueError, "observations"):
            pool(values[:-1]+[np.nan], 2*HOP+1)

    def test_trim_preserves_competing_directions_without_inventing_activity(self):
        from lab.experiments.microphone_array.beam_vad import trim
        mask = np.ones((9, 2), dtype=bool)
        mask[2, 0] = False
        old = np.zeros_like(mask)
        old[0, 0] = True
        old[2, 0] = True
        p = np.zeros(9)
        p[5] = .35
        expected = mask.copy()
        expected[[1, 8]] = False
        np.testing.assert_array_equal(trim(mask, old, p), expected)
        np.testing.assert_array_equal(trim(mask, old, p, width=9), mask)
        with self.assertRaisesRegex(ValueError, "observations"):
            trim(mask, old, p[:-1])
        with self.assertRaisesRegex(ValueError, "observations"):
            trim(mask, old, p, width=4)


class TranscriptOrderTests(unittest.TestCase):
    def test_only_fixed_matches_outside_a_longest_ordered_subset_conflict(self):
        from lab.experiments.microphone_array.beam_timing import joint, order_conflicts
        self.assertEqual(order_conflicts([]), 0)
        self.assertEqual(order_conflicts([0, 0, 1, 1, 3]), 0)
        self.assertEqual(order_conflicts([0, 2, 2, 1, 1, 1, 3]), 2)
        units = [dict(start=0, end=1, speaker="a", text="甲"),
                 dict(start=1, end=2, speaker="b", text="乙"),
                 dict(start=2, end=3, speaker="a", text="丙丁")]
        ref = dict(words=units, text="甲乙丙丁")
        groups = [dict(direction=0, spans=[[0, RATE], [2*RATE, 3*RATE]], text="甲丙丁"),
                  dict(direction=1, spans=[[RATE, 2*RATE]], text="乙")]
        stats = joint(ref, groups, audit_order=True)
        self.assertEqual(stats["matching_in_interval"], 4)
        self.assertEqual(stats.pop("order_conflicts"), 1)
        self.assertEqual(stats, joint(ref, groups))
        with self.assertRaisesRegex(ValueError, "order"):
            joint(dict(ref, text="甲丙丁乙"), groups, audit_order=True)


class BeamRetimeTests(unittest.TestCase):
    def test_retiming_preserves_source_spans_and_restores_unsupported_group(self):
        from lab.experiments.microphone_array.beam_retime import retime
        mask = np.ones((6, 2), dtype=bool)
        n = 6*HOP + 27
        original = dict(samples=n, directions=2, groups=[
            dict(direction=0, spans=[[0, n]], text="甲"),
            dict(direction=1, spans=[[0, n]], text="乙")])
        trimmed = np.zeros_like(mask)
        trimmed[[1, 4, 5], 0] = True
        updated, info = retime(original, mask, trimmed)
        self.assertEqual(info, dict(restored=1, changed=1, adjacent_reversals=1))
        a, b = updated["groups"]
        self.assertEqual(a["spans"], [(HOP, 2*HOP), (4*HOP, n)])
        self.assertEqual(a["source_spans"], [[0, n]])
        self.assertEqual(original["groups"][0]["spans"], [[0, n]])
        self.assertEqual(b["spans"], [(0, n)])
        self.assertEqual(a["text"] + b["text"], "甲乙")
        with self.assertRaisesRegex(ValueError, "subset"):
            retime(original, trimmed, mask)
        with self.assertRaisesRegex(ValueError, "original activity"):
            retime(original, trimmed, trimmed)

    def test_protect_spans_keeps_a_short_reply_after_a_pause(self):
        from lab.experiments.microphone_array.beam_retime import retime
        original = np.zeros((8, 2), dtype=bool)
        original[[0, 1, 2, 6], 0] = True
        meta = dict(samples=8*HOP, directions=2, groups=[
            dict(direction=0, spans=[[0, 3*HOP], [6*HOP, 7*HOP]], text="可以，对吧？")])
        trimmed = original.copy()
        trimmed[[0, 6]] = False
        result, info = retime(meta, original, trimmed, protect_spans=True)
        self.assertEqual(result["groups"][0]["spans"], [(HOP, 3*HOP), (6*HOP, 7*HOP)])
        self.assertEqual(info["restored"], 1)
        basic, _ = retime(meta, original, trimmed)
        self.assertEqual(basic["groups"][0]["spans"], [(HOP, 3*HOP)])


class PlaybackSeekTests(unittest.TestCase):
    def test_offsets_skip_silence_only_for_active_clock(self):
        from lab.experiments.microphone_array.beam_seek import estimate
        g = dict(text="甲乙，丙丁", spans=[[0, RATE], [3*RATE, 4*RATE]])
        self.assertEqual(estimate(g, 2), dict(group=0, uniform=2, active=3))
        with self.assertRaisesRegex(ValueError, "offset"):
            estimate(g, 4)

    def test_missed_prefix_and_cross_group_match_remain_in_denominator(self):
        from lab.experiments.microphone_array.beam_seek import seek, summary
        words = [dict(speaker="a", start=i, end=i+1, text=s)
                 for i, s in enumerate(("短", "甲乙丙丁戊己", "庚辛壬癸子丑", "寅卯辰巳午未"))]
        ref = dict(words=words)
        groups = [dict(direction=0, spans=[[0, 2*RATE]], text="短甲乙丙丁戊己庚辛"),
                  dict(direction=0, spans=[[2*RATE, 4*RATE]], text="壬癸子丑错卯辰巳午未")]
        result = summary(seek(ref, groups))
        self.assertEqual((result["eligible"], result["located"], result["inside"]), (3, 1, 1))
        self.assertEqual(result["group"], dict(p95=1, over_one=0))
        self.assertAlmostEqual(result["uniform"]["p95"], 1-2/9)
        missing = summary(seek(ref, []))
        self.assertEqual(missing["eligible"], 3)
        self.assertIsNone(missing["uniform"]["p95"])
