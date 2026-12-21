"""Whole-file review must be reversible and keep the original overlap evidence."""

import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/adapters/recognition/qwen"))
try:
    import speaker_draft as draft
    import speaker_review as review
finally:
    sys.path.pop(0)


def turn(start, end, label=1):
    return dict(start=start, end=end, speaker=f"speaker_{label}" if label else None,
                confidence=-2.0)


class WholeRecordingReview(unittest.TestCase):
    def test_check_only_when_an_id_lacks_repeated_solo_speech(self):
        clean = [turn(0, 2), turn(2, 4, 2), turn(5, 7), turn(8, 10, 2)]
        self.assertFalse(review.needs_review(clean))
        self.assertFalse(review.needs_review([turn(0, 1), turn(2, 3, None)]))
        self.assertTrue(review.needs_review(clean + [turn(1, 1.3, 3)]))
        self.assertTrue(review.needs_review(clean + [turn(1, 1.3, None)]))
        # Short interruptions can leave two long pieces of a single turn.
        self.assertTrue(review.needs_review([turn(0, 20), turn(4, 6, 2), turn(8, 10, 2)]))

    def test_no_model_call_if_unsupported_or_too_short(self):
        with patch.object(review, "vectors") as extract:
            for turns, name in [([turn(0, 1), turn(1, 2, 2)], review.MODEL),
                                ([turn(0, 45)], review.MODEL),
                                ([turn(0, 40), turn(40, 45, 2)], "legacy")]:
                self.assertIsNone(review.review(None, np.zeros(800000), turns, name, None))
            extract.assert_not_called()

    def test_windows_include_overlap_once_and_leave_gaps(self):
        spans = [turn(0, 1.5), turn(1, 2.5, 2), turn(7, 7.25), turn(10, 12)]
        self.assertEqual(review.windows(spans, 184000),
                         [(0, 24000), (12000, 36000), (24000, 40000), (160000, 184000)])

    def test_over_budget_skips_whole_recording(self):
        with patch.object(review, "MAX_WINDOWS", 2):
            self.assertEqual(review.windows([turn(0, 4)], 64000), [])
            self.assertEqual(len(review.windows([turn(0, 2)], 32000)), 2)

    def test_two_voices_and_one_voice(self):
        x = np.repeat(np.eye(2, dtype=np.float32), 24, axis=0)
        ids = review.cluster(x)
        self.assertEqual(len(set(ids[:24])), 1)
        self.assertEqual(len(set(ids[24:])), 1)
        self.assertNotEqual(ids[0], ids[-1])
        np.testing.assert_equal(review.cluster(x), ids)
        self.assertIsNone(review.cluster(np.ones_like(x)))

    def test_invalid_vectors(self):
        for invalid in [0., np.nan, np.inf]:
            with self.assertRaises(ValueError):
                review.cluster(np.full((48, 2), invalid, dtype=np.float32))

    def test_midpoints_first_appearance_and_disjoint_segments(self):
        chunks = [(0, 24000), (12000, 36000), (24000, 48000), (80000, 104000)]
        self.assertEqual(review.timeline(chunks, [7, 7, 2, 2]),
                         [turn(0, 1.875), turn(1.875, 3, 2), turn(5, 6.5, 2)])

    def test_overlap_is_retained_and_failure_keeps_first_pass(self):
        initial = [turn(0, 2), turn(1, 1.8, 2)]
        doc = dict(text="确认", duration=2, paragraphs=[dict(end_ms=2000)],
                   windows=[dict(start=0, end=2, result=dict(text="确认"))],
                   playback=dict(windows=[dict(window=0, status="aligned", tokens=[
                       dict(start=.2, end=.5, text="确"), dict(start=1.1, end=1.3, text="认")])]))
        for result in (RuntimeError("model"), [turn(0, 4)], None, [turn(0, 2, 2)]):
            current = copy.deepcopy(doc)
            events = []
            with patch.object(draft, "analyze", return_value=(initial, review.MODEL)), \
                    patch.object(review, "review", side_effect=[result]):
                draft.analyze_draft(current, None, None, lambda *p: events.append(p))
            self.assertEqual(events[-1], ("analyzing_speakers", 100, 100))
            for key in ("text", "windows", "playback"):
                self.assertEqual(current[key], doc[key])
            first, second = current["paragraphs"]
            self.assertTrue(second["overlap"])
            self.assertIsNone(second["speaker"])
            if result == [turn(0, 2, 2)]:
                self.assertEqual(current["initial_speaker_turns"], initial)
                self.assertEqual(first["speaker"], "speaker_2")
                self.assertEqual(current["speaker_turns"], result)
            else:
                self.assertNotIn("speaker_review", current)
                self.assertEqual(current["speaker_turns"], initial)
                self.assertEqual(first["speaker"], "speaker_1")
