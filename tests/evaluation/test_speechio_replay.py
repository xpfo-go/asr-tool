import unittest
import numpy as np

from evaluation.benchmarks.speechio_replay import blocks, replay, repeated_frames
from evaluation.validation.split_guard import check_splits
from research.dictation.replay_diagnostic import LARGE_ID, validate_decoder


class SpeechIOTests(unittest.TestCase):
    def test_paired_windows_only_change_the_cut_policy(self):
        request = dict(candidate="qwen3-mlx-1.7b-8bit", language="Chinese", speakers=False,
                       prompt="", window_seconds=60)
        base = dict(requested_settings=request, adapter_sha256="v1", network_denied=True,
                    models={"model.safetensors": {"sha256": LARGE_ID.split("#")[1]}})
        longest = dict(base, requested_settings=dict(request, longest_pause=True))
        validate_decoder(base, base, "fixed")
        validate_decoder(longest, base, "longest")
        for invalid in (base, dict(longest, network_denied=False), dict(longest, adapter_sha256="v2")):
            with self.assertRaises(ValueError):
                validate_decoder(invalid, base, "longest")

    def test_sampling_disjoint_halves_without_reading_labels(self):
        source = list(range(135))
        a, b = blocks(source, "recording")
        self.assertEqual([a, b], list(blocks(source, "recording")))
        self.assertEqual((len(a), len(b)), (32, 32))
        self.assertLess(max(a), len(source)//2)
        self.assertGreaterEqual(min(b), len(source)//2)
        with self.assertRaises(ValueError):
            list(blocks(source[:63], "recording"))

    def test_preserve_samples_labels_and_unknown_speaker(self):
        a = np.arange(16000, dtype=np.int16)
        b = -a[:8000]
        rows = [("a", a, "嗯嗯，A", "first"), ("b", b, "不是。", "second")]
        ref, data = replay("video", 0, rows)
        self.assertEqual(ref["text"], "嗯嗯，A 不是。")
        self.assertEqual(ref["words"][1]["start"], 2)
        self.assertEqual(ref["duration"], 2.5)
        self.assertFalse(ref["speaker_scoring_applicable"])
        self.assertIsNone(ref["words"][0]["speaker"])
        self.assertEqual(ref["turns"], [])
        np.testing.assert_array_equal(data, np.r_[a, np.zeros(16000), b])
        with self.assertRaises(ValueError):
            check_splits([ref, dict(ref, id="other", source_clips=[], split="validation")])

    def test_overlap_is_reported_without_trimming(self):
        a = np.arange(900, dtype=np.int16)
        b = np.arange(500, 1300, dtype=np.int16)
        self.assertEqual(repeated_frames(a, b), 400)
        self.assertEqual(repeated_frames(b, a), 0)
        self.assertEqual(repeated_frames(a, b[:100]), 0)
        b[350] = 0
        self.assertEqual(repeated_frames(a, b), 0)
