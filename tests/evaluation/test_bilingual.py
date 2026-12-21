import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/adapters/recognition/qwen"))
try:
    from bilingual import select
finally:
    sys.path.pop(0)


def window(text, start=0, length=60, language="English"):
    return dict(start=start, end=start + length, samples=length * 16000, retried=False,
                result=dict(text=text, lang=[language]))


class BilingualTest(unittest.TestCase):
    def setUp(self):
        self.base = window("This week we must not change the release date.", 60)
        self.mixed = "本周的发布日期请大家不要改动。Please check again."
        self.other = window(self.mixed, language="Chinese")

    def test_preserves_primary_and_restores_absolute_time(self):
        chosen, check = select(self.base, lambda: self.mixed, lambda: [self.other])
        self.assertTrue(check["replaced"])
        self.assertEqual(check["original"], self.base)
        self.assertEqual(chosen, dict(self.other, start=60, end=120))
        self.assertEqual(self.other["start"], 0)

    def test_unnecessary_checks_never_run(self):
        for raw in (window(""), window("中文 test"), window("hello", length=14),
                    window("test", language="French"), window("42")):
            self.assertEqual(select(raw, self.fail, self.fail), (raw, None))
        chosen, check = select(self.base, lambda: "Only English 加一点中文", self.fail)
        self.assertIs(chosen, self.base)
        self.assertFalse(check["replaced"])

    def test_wrong_language_repetition_or_weak_match_keeps_auto(self):
        for heard, candidate in [(self.mixed, "本周的发布日期请大家不要改动"),
                                 ("确认了" * 8, "确认了" * 8 + " Please check again"),
                                 ("本周的发布管理系统升级完成", self.mixed),
                                 ("我们今天上午只是简单开个短会", self.mixed)]:
            chosen, check = select(self.base, lambda: heard, lambda: [window(candidate)])
            self.assertIs(chosen, self.base)
            self.assertFalse(check["replaced"])

    def test_digit_disagreement_keeps_original(self):
        primary = window("Do not change 1.5 to 15.")
        for digits in ("15 15", "1.5", "15 1.5", "1.5 15 22"):
            chosen, check = select(primary, lambda: self.mixed, lambda: [window(self.mixed + digits)])
            self.assertIs(chosen, primary)
            self.assertFalse(check["replaced"])

    def test_invalid_retry_and_worker_error_never_erase_text(self):
        for result in ([], [self.other, self.other], [dict(self.other, samples=9)],
                       [dict(self.other, retried=True)], [dict(self.other, start=1)],
                       [dict(self.other, end=65)]):
            chosen, check = select(self.base, lambda: self.mixed, lambda: result)
            self.assertIs(chosen, self.base)
            self.assertEqual(check["error"], "ValueError")

        def timeout():
            raise subprocess.TimeoutExpired("preview", 30)
        chosen, check = select(self.base, timeout, self.fail)
        self.assertIs(chosen, self.base)
        self.assertEqual(check["error"], "TimeoutExpired")

    def test_pipeline_checks_exact_audio_and_continues_after_failure(self):
        from unittest.mock import patch
        import numpy as np
        import bilingual

        waveform = np.repeat(np.array([.1, .2, .3], dtype=np.float32), 15 * 16000)
        drafts = [window("Please check", 0, 15), window("中文", 15, 15), window("Hi", 30, 15)]
        calls = []
        updates = []

        def listen(worker, pcm):
            calls.append(pcm)
            if len(calls) == 1:
                raise FileNotFoundError()
            return self.mixed

        def decode(samples, **kwargs):
            if "on_window" in kwargs:
                for w in drafts:
                    kwargs["on_window"](w)
                return drafts.copy()
            self.assertEqual(kwargs["language"], "Chinese")
            np.testing.assert_array_equal(samples, waveform[30 * 16000:])
            return [window(self.mixed, 0, 15, "Chinese")]

        with patch.object(bilingual, "preview", listen):
            chosen, checks, original = bilingual.review(
                "worker", waveform, decode, lambda *args: updates.append(args), align=True)
        self.assertEqual(original, "Please check 中文 Hi")
        self.assertEqual(len(calls), 2)
        np.testing.assert_array_equal(calls[0], waveform[:15 * 16000])
        np.testing.assert_array_equal(calls[1], waveform[30 * 16000:])
        self.assertEqual(chosen[:2], drafts[:2])
        self.assertEqual(checks[0]["error"], "FileNotFoundError")
        self.assertTrue(checks[1]["replaced"])
        self.assertEqual(chosen[2], window(self.mixed, 30, 15, "Chinese"))
        self.assertEqual(updates, [("reviewing", n, 6) for n in range(4)])
