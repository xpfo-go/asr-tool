import hashlib
import unittest

import numpy as np

from evaluation.benchmarks.balanced_replay import MODELS, RATE, check, intervals, settings


class BalancedReplayTest(unittest.TestCase):
    def test_split_only_the_failed_interval_on_odd_sample_counts(self):
        n = 20*RATE+1
        a, b, c = intervals(n)
        self.assertEqual(a[0], 0)
        self.assertEqual(c[1], n)
        self.assertEqual(a[1], b[0])
        self.assertEqual(b[1], c[0])
        mid = sum(b)//2
        self.assertEqual(list(intervals(n, {1})), [a, (b[0], mid), (mid, b[1]), c])
        for count, split in [(0, ()), (n, {3}), (n, {-1}), (1, {0})]:
            with self.assertRaises(ValueError):
                list(intervals(count, split))

    def test_score_requires_complete_audio_and_generation_for_each_model(self):
        pcm = np.zeros(RATE, dtype="<f4")
        for mode, model in MODELS.items():
            result = dict(text="文本", generation_tokens=2, tokens=["文", "本"])
            w = dict(start=0, end=1, samples=RATE, pcm=hashlib.sha256(pcm.tobytes()).hexdigest(), result=result)
            raw = dict(id="dev", model=model, settings=settings(mode), windows=[w])
            check(raw, "dev", mode, pcm, (), "max_len=1024")
            for bad in [[], [w, w], [dict(w, pcm="other")], [dict(w, end=.8)],
                        [dict(w, result=dict(result, generation_tokens=320, tokens=["嗯"]*7))]]:
                with self.subTest(mode=mode, windows=len(bad)), self.assertRaises(ValueError):
                    check(dict(raw, windows=bad), "dev", mode, pcm, (), "max_len=1024")
