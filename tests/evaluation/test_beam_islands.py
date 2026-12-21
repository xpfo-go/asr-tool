import unittest

import numpy as np

from lab.experiments.microphone_array.beam_fill import expanded, sequence
from lab.experiments.microphone_array.beam_gap_audit import coverage
from lab.experiments.microphone_array.beam_islands import HOP, anchors, candidates, normalized, occupied, similarity
from lab.experiments.microphone_array.beam_souden import variants, weights
from lab.experiments.microphone_array.spatial_filter import FFT


def group(a, b, direction=0, text="测试", margin=.2):
    return dict(direction=direction, spans=[[a, b]], text=text, margin=margin)


def meeting(*groups):
    return dict(samples=32*HOP, source="same", directions=2, groups=list(groups))


class IslandTests(unittest.TestCase):
    def test_block_interior_holes_and_partial_edges(self):
        g = dict(direction=1, spans=[[HOP-1, HOP+1], [8*HOP, 9*HOP+1]])
        used = occupied(meeting(g))
        self.assertEqual(used[:, 1].sum(), 10)
        self.assertFalse(used[:, 0].any())

    def test_weak_speech_needs_directional_support_and_clearance(self):
        p = np.zeros((32, 2))
        p[9:15, 1] = .25
        v = np.ones_like(p)*.8
        mask = np.zeros_like(p, dtype=bool)
        row, = candidates(p, v, mask)
        self.assertEqual((row["start"], row["end"], row["direction"]), (7*HOP, 16*HOP, 1))
        mask[19, 0] = True
        self.assertEqual([row], candidates(p, v, mask))
        mask[19, 1] = True
        self.assertFalse(candidates(p, v, mask))
        p[9:15, 1] = .19
        self.assertFalse(candidates(p, v, ~np.ones_like(mask)))

    def test_invalid_evidence_fails(self):
        p = np.zeros((32, 2))
        with self.assertRaises(ValueError):
            candidates(p+np.nan, p, p.astype(bool))
        with self.assertRaises(ValueError):
            candidates(p, p, p)

    def test_anchors_never_use_missing_crop(self):
        p = np.zeros((160, 2))
        p[:, 0] = .9
        used = np.ones_like(p, dtype=bool)
        used[0, 0] = False
        self.assertEqual(anchors(p, p, used, 0), [(i*40*HOP, (i+1)*40*HOP) for i in (1, 2, 3)])
        used[100, 0] = False
        with self.assertRaises(ValueError):
            anchors(p, p, used, 0)

    def test_similarity_compares_strongest_competitor(self):
        f = normalized(np.array([4., 3., 0.]))
        cosine, margin = similarity(f, np.eye(3), 0)
        self.assertAlmostEqual(cosine, .8)
        self.assertAlmostEqual(margin, .2)
        self.assertLess(similarity(f, np.eye(3), 1)[1], 0)
        with self.assertRaises(ValueError):
            normalized(np.zeros(3))

    def test_tail_cannot_overrun_same_direction_or_recording(self):
        crops = [dict(direction=i, start=a*HOP, end=b*HOP, margin=.2)
                 for i, a, b in ((0, 1, 6), (1, 6, 9), (0, 8, 13))]
        self.assertEqual([c["end"] for c in expanded(crops, 14*HOP, 4)], [8*HOP, 13*HOP, 14*HOP])
        self.assertEqual(crops[0]["end"], 6*HOP)
        with self.assertRaises(ValueError):
            expanded(crops, 14*HOP, 5)

    def test_no_substitution_empty_or_unverified_insertion(self):
        original = meeting(group(0, 100), group(200, 300))
        trial = meeting(group(0, 90, 1), group(120, 135, text="。"), group(145, 175, margin=.1))
        result = sequence(original, trial, .1)
        self.assertEqual([(src, j) for src, j, _ in result], [(0, 0), (1, 0), (0, 1)])
        with self.assertRaises(ValueError):
            sequence(original, meeting(group(150, 201)), .1)
        with self.assertRaises(ValueError):
            sequence(original, dict(trial, source="other"), .1)

    def test_coverage_requires_same_direction_and_strict_overlap(self):
        word = dict(start=0., end=1., text="可以确定一下", speaker="a")
        groups = [group(0, 16000, 1), group(16000, 18000)]
        self.assertEqual(coverage([word], groups, {"a": 0, "b": 1})["long"], [word])
        self.assertEqual(coverage([word], groups, {"a": 1, "b": 0})["characters"], 0)


class SpatialFilterTests(unittest.TestCase):
    def test_trace_normalization_and_reference_channel(self):
        target = np.diag([2., 1., 1., 1., 1., 1., 1., 1.])[None]
        noise = np.eye(8)[None]
        w = weights(target, noise)
        self.assertAlmostEqual(w[0, 0], 2/9)
        np.testing.assert_array_equal(w[0, 1:], 0)
        with self.assertRaises(ValueError):
            weights(target*0, noise)

    def test_equal_covariances_preserve_clock_and_relative_mask(self):
        cov = np.tile(np.eye(8, dtype=np.complex64), (2, FFT//2+1, 1, 1))
        x = np.random.default_rng(42).standard_normal((1201, 8)).astype(np.float32)
        result = variants(x, cov, 0)
        np.testing.assert_allclose(result["souden"], x[:, 0]/8, atol=1e-6)
        np.testing.assert_allclose(result["masked"], x[:, 0]/(8*np.sqrt(2)), atol=1e-6)
        np.testing.assert_array_equal(result["mic"], x[:, 0])


class ProbeSelectionTests(unittest.TestCase):
    def test_followup_is_disjoint_from_both_initial_samples_and_itself(self):
        from lab.experiments.microphone_array.beam_souden import select
        words = [dict(speaker="target", start=float(i), end=i+.9, text="可以确定一下")
                 for i in range(60)]
        turns = [dict(speaker="other", start=0., end=60.)]
        ref = dict(words=words, turns=turns)
        groups = [group(0, 60*16000)]
        first = list(select(ref, groups, {"target": 0}))
        second = list(select(ref, groups, {"target": 0}, followup=True))
        self.assertEqual((len(first), len(second)), (6, 30))
        windows = sorted((w["start"], w["end"]) for label, w in first+second)
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(windows, windows[1:])))

    def test_frozen_crop_selection_excludes_edited_or_unseparated_inputs(self):
        from lab.experiments.microphone_array.beam_spatial_trial import selection
        first = dict(group(0, 32000), separated=True)
        groups = [first, dict(first, separated=False), dict(first, separated_tail_samples=1),
                  dict(first, spans=[[0, 16000], [18000, 32000]]),
                  dict(first, spans=[[0, 15000]]), dict(first, spans=[[0, 128000]])]
        self.assertEqual(selection(groups, 2), [0, 5])
        with self.assertRaises(ValueError):
            selection(groups, 3)


class LossMapTests(unittest.TestCase):
    def test_early_end_bins_do_not_count_a_missing_start_as_a_lost_tail(self):
        from lab.experiments.microphone_array.beam_loss_map import ending
        word = dict(start=1., end=2.)
        self.assertEqual(ending(word, [(1.2, 2.3)]), "end-0")
        self.assertEqual(ending(word, [(0, 1.84)]), "end-160")
        self.assertEqual(ending(word, [(0, 1.83)]), "end-320")
        with self.assertRaises(ValueError):
            ending(word, [(0, 1.2), (1.3, 1.9)])

    def test_classification_uses_entire_turn_without_interpolating_characters(self):
        from lab.experiments.microphone_array.beam_loss_map import classify
        word = dict(start=1., end=2.)
        self.assertEqual(classify(word, [(0, 1), (2, 3)]), "outside")
        self.assertEqual(classify(word, [(0, 1.2), (1.8, 3)]), "multiple")
        self.assertEqual(classify(word, [(1.1, 2.5)]), "partial")
        self.assertEqual(classify(word, [(1., 2.)]), "inside")

    def test_deletion_positions_are_disjoint_including_fully_deleted_turns(self):
        from lab.experiments.microphone_array.beam_loss_map import runs
        self.assertEqual(runs(["delete"]*4), {"whole": 4})
        ops = ["delete", "substitute", "delete", "equal", "delete", "delete"]
        self.assertEqual(runs(ops), {"leading": 1, "trailing": 2, "internal": 1})
