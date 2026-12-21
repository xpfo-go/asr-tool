import base64
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np
from rapidfuzz.distance import LCSseq

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/adapters/recognition/qwen"))
try:
    import overlap_review as review
    from overlap_audio import independent_activity
finally:
    sys.path.pop(0)


class OverlapReviewTests(unittest.TestCase):
    def test_subsequence_and_duplicate_guard(self):
        for a in ("", "甲乙甲", "a" * 200, "会议内容没有变化"):
            for b in ("", "乙甲乙", "a" * 129, "会议没有变化"):
                self.assertEqual(review.common_length(a, b), LCSseq.similarity(a, b))
        raw = "这个项目下周确定预算"
        self.assertTrue(review.distinct(raw, ["这个项目", "下周确定预算"]))
        self.assertFalse(review.distinct(raw, ["", "下周确定预算"]))
        self.assertFalse(review.distinct(raw, [raw, "其他发言"]))
        self.assertFalse(review.distinct(raw, ["需要再确认一次结果", "需要再确认一次结果。"]))
        self.assertFalse(review.distinct("太短", ["这个项目", "下周确定预算"]))

    def test_independent_activity_requires_two_supported_simultaneous_signals(self):
        rng = np.random.default_rng(90)
        pair = rng.standard_normal((2, 32000))
        self.assertTrue(independent_activity(pair, [1, 1]))
        self.assertFalse(independent_activity(pair, [1, .01]))
        self.assertFalse(independent_activity(pair[[0, 0]], [1, 1]))
        self.assertFalse(independent_activity(pair, [1, float("nan")]))
        pair[0, :16000] = pair[1, 16000:] = 0
        self.assertFalse(independent_activity(pair, [1, 1]))
        pair[1, 450] = np.nan
        self.assertFalse(independent_activity(pair, [1, 1]))

    def test_review_output_never_assigns_people_or_replaces_draft(self):
        audio = np.zeros(16000, dtype=np.float32)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "recording"
            path.write_bytes(b"source")
            digest = review.fingerprint(path)
            with patch.object(review, "read_audio", return_value=audio), \
                 patch.object(review, "estimate", return_value=np.stack([audio, audio])), \
                 patch.object(review, "recognize", return_value=["甲", "乙"]) as decode:
                result = review.review(Path(folder), path, digest, 2000, 3000)
                self.assertTrue(result["review_only"])
                self.assertNotIn("text", result)
                self.assertEqual(len(result["candidates"]), 2)
                for item in result["candidates"]:
                    self.assertNotIn("speaker", item)
                    with wave.open(io.BytesIO(base64.b64decode(item["audio"]))) as stream:
                        self.assertEqual(stream.getparams()[:4], (1, 2, 16000, 16000))
                decode.side_effect = lambda *args: path.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "changed"):
                    review.review(Path(folder), path, digest, 2000, 3000)
                with self.assertRaisesRegex(ValueError, "mismatch"):
                    review.review(Path(folder), path, digest, 2000, 3000)

    def test_rejection_skips_asr_and_bad_intervals_never_launch_decoder(self):
        path = Path(__file__)
        with patch.object(review.subprocess, "run") as run:
            for a, b in [(-1, 2000), (0, 999), (0, 20001), (1600, 1500)]:
                with self.assertRaises(ValueError):
                    review.read_audio(path, a, b)
            run.assert_not_called()
        with patch.object(review, "read_audio", return_value=np.zeros(16000)), \
             patch.object(review, "estimate", return_value=[]), patch.object(review, "recognize") as decode:
            result = review.review(path.parent, path, review.fingerprint(path), 0, 1000)
            self.assertEqual(result["candidates"], [])
            decode.assert_not_called()
