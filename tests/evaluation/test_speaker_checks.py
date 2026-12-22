from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/adapters/recognition/qwen"))
try:
    from speaker_checks import LARGE_ID, add_checks, disagreements, review_draft
finally:
    sys.path.pop(0)


def turn(start, end, speaker, text):
    return dict(start_ms=start, end_ms=end, speaker=speaker, text=text, overlap=False)


class SpeakerChecksTests(unittest.TestCase):
    def test_window_local_ids_duplicate_phrase_and_unchanged_paragraphs(self):
        first = turn(0, 600, "speaker_1", "明天开会好的")
        second = turn(600, 800, None, "好的")
        draft = dict(paragraphs=[first, second],
                     windows=[dict(start=0, end=.8, result=dict(text="明天开会好的好的"))],
                     playback=dict(windows=[dict(status="aligned", tokens=[
                         dict(start=i/10, end=(i+1)/10, text=c)
                         for i, c in enumerate("明天开会好的好的")])]))
        original = deepcopy(draft)
        add_checks(draft, [(0, 800, [turn(0, 800, "speaker_9", "明天开会好的好的")])])
        self.assertEqual(second.pop("speaker_checks"), [dict(start_ms=600, end_ms=800, candidate="speaker_1")])
        with self.assertRaises(ValueError):
            add_checks(draft, [])
        draft.pop("speaker_check_model")
        self.assertEqual(draft, original)
        with self.assertRaises(ValueError):
            add_checks(draft, [])
        second["text"] = "改过"
        with self.assertRaisesRegex(ValueError, "unedited"):
            add_checks(draft, [(0, 800, [])])

    def test_failure_after_first_window_never_leaks_partial_checks(self):
        draft = dict(model=LARGE_ID, settings=dict(language="Chinese"), speakers_available=True,
                     paragraphs=[turn(0, 600, "speaker_1", "明天开会好的"), turn(600, 800, None, "好的")],
                     windows=[dict(start=0, end=.8, result=dict(text="明天开会好的好的"))],
                     playback=dict(windows=[dict(status="aligned", tokens=[
                         dict(start=i/10, end=(i+1)/10, text=c)
                         for i, c in enumerate("明天开会好的好的")])]))
        original = deepcopy(draft)

        def broken(*args):
            yield 0, 800, [turn(0, 800, "speaker_9", "明天开会好的好的")]
            raise ValueError("incomplete")

        with patch("speaker_checks.local_model"), patch("speaker_checks.recognize", broken):
            with self.assertRaisesRegex(ValueError, "incomplete"):
                review_draft(draft, [0] * 16000, None, lambda *_: None)
        self.assertEqual(draft, original)

    def test_tie_overlap_missing_time_and_partial_match_abstain(self):
        words = [(0, 200, "甲乙", dict(speaker="speaker_1", overlap=False)),
                 (200, 300, "好", dict(speaker=None, overlap=True)),
                 (300, 400, "行", dict(speaker=None, overlap=False)),
                 (400, 500, "丙丁", dict(speaker=None, overlap=False))]
        self.assertFalse(list(disagreements(words, [turn(0, 300, "s", "甲乙好行丙")], 0)))
        self.assertFalse(list(disagreements(words, [turn(0, 500, "s", "甲乙好行丙")], 500)))
        words[3][3]["speaker"] = "speaker_2"
        self.assertFalse(list(disagreements(words, [turn(0, 500, "s", "甲乙好行丙丁")], 0)))
