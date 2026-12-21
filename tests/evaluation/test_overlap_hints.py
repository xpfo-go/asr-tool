"""A local second listen may suggest an owner but cannot change the transcript."""

from contextlib import nullcontext
from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/adapters/recognition/qwen"))
try:
    import overlap_hints as hints
    import speaker_draft
    import speaker_review
finally:
    sys.path.pop(0)


def sample():
    parts = [dict(id=i, start_ms=6000 + i * 500, end_ms=6500 + i * 500,
                  speaker=None if i == 1 else "speaker_2", overlap=i == 1, text=text)
             for i, text in enumerate(("我们", "不会", "变更。"))]
    return dict(paragraphs=parts, speaker_turns=[
        dict(start=6, end=7.5, speaker="speaker_2", confidence=.8)])


class OverlapHintsTests(unittest.TestCase):
    def test_verified_context_never_assigns_a_speaker_or_changes_text(self):
        original = sample()
        doc = deepcopy(original)
        model = Mock()
        model.generate.return_value = SimpleNamespace(text="[5.25][S01]我们不会变更。[6.75]",
                                                      generation_tokens=30)
        progress = Mock()
        with patch.object(hints, "local_model", return_value=nullcontext(model)):
            hints.review(doc, np.ones(16000 * 15), None, progress)
        self.assertEqual(len(model.generate.call_args.args[0]), 16000 * 12)
        self.assertEqual(doc.pop("overlap_review")["hints"], 1)
        self.assertEqual(doc["paragraphs"][1].pop("speaker_hint"), "speaker_2")
        self.assertEqual(doc, original)
        progress.assert_called_once_with("analyzing_speakers", 99, 100)

    def test_missing_or_ambiguous_support_is_not_a_hint(self):
        for text, count in [("[5][S01]我们会变更[7]", 14), ("[5][S01]不会[7]", 14),
                            ("[0][S01]我们不会变更[2]", 14), ("[5][S01]我们不会变更[7]", hints.MAX_TOKENS),
                            ("[5][S01]我们不会变更[7][6][S02]不会[6.5]", 30), ("bad", 1)]:
            with self.subTest(text=text):
                model = Mock()
                model.generate.return_value = SimpleNamespace(text=text, generation_tokens=count)
                doc = sample()
                with patch.object(hints, "local_model", return_value=nullcontext(model)):
                    hints.review(doc, np.ones(16000 * 15), None, None)
                self.assertEqual(doc.pop("overlap_review")["hints"], 0)
                self.assertEqual(doc, sample())

    def test_no_model_on_unrelated_speakers_boundaries_and_turn_gaps(self):
        for i, change in [(0, dict(speaker="speaker_1")), (0, dict(text="我们。")),
                          (1, dict(overlap=False)), (1, dict(speaker="speaker_1")),
                          (2, dict(overlap=True)), (2, dict(start_ms=7600, end_ms=8000)),
                          (None, dict(confidence=-.1)), (None, dict(end=7))]:
            doc = sample()
            target = doc["speaker_turns"][0] if i is None else doc["paragraphs"][i]
            target.update(change)
            with patch.object(hints, "local_model") as load:
                hints.review(doc, np.ones(16000 * 15), None, None)
                load.assert_not_called()

    def test_managed_directory_and_manual_link_both_enable_review(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / "overlap-model"
            directory.mkdir()
            with (patch.object(speaker_draft, "__file__", str(root / "asr/speaker_draft.py")),
                  patch.object(speaker_draft, "analyze", return_value=(sample()["speaker_turns"], "local")),
                  patch.object(speaker_draft, "attach_speakers"),
                  patch.object(speaker_review, "review", return_value=None),
                  patch.object(hints, "review") as review):
                speaker_draft.analyze_draft(sample(), None, None, None)
                review.assert_called_once()
                directory.rename(root / "model")
                directory.symlink_to(root / "model")
                speaker_draft.analyze_draft(sample(), None, None, None)
                self.assertEqual(review.call_count, 2)
                directory.unlink()
                speaker_draft.analyze_draft(sample(), None, None, None)
                self.assertEqual(review.call_count, 2)

    def test_failed_optional_model_preserves_first_pass_and_finishes_progress(self):
        doc = sample()
        events = []
        with (patch.object(Path, "is_dir", return_value=True),
              patch.object(speaker_draft, "analyze", return_value=(doc["speaker_turns"], "local")),
              patch.object(speaker_draft, "attach_speakers"), patch.object(speaker_review, "review", return_value=None),
              patch.object(hints, "local_model", side_effect=ValueError("unverified"))):
            speaker_draft.analyze_draft(doc, None, np.ones(16000 * 15), lambda *e: events.append(e))
        self.assertEqual(doc.pop("warnings"), ["overlap_review_unavailable"])
        self.assertEqual(doc, sample())
        self.assertEqual(events[-1], ("analyzing_speakers", 100, 100))
