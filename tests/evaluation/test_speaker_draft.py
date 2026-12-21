import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from threading import Event

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/adapters/recognition/qwen"))
try:
    import speaker_review
    from speaker_draft import analyze_draft, attach_speakers, background_analysis, labels, paragraphs_for
finally:
    sys.path.pop(0)


def turn(start, end, speaker, confidence=.8):
    return dict(start=start, end=end, speaker=speaker, confidence=confidence)


def draft():
    return dict(duration=3, speakers_available=False, text="确认 API。好！",
                windows=[dict(start=0, end=3, result=dict(text="确认 API。好！"))],
                playback=dict(windows=[dict(window=0, status="aligned", tokens=[
                    dict(text="确", start=.2, end=.4), dict(text="认", start=.4, end=.6),
                    dict(text="API", start=.7, end=1), dict(text="好", start=1.5, end=1.7)])]),
                paragraphs=[dict(id=0, start_ms=0, end_ms=3000, speaker=None)])


class SpeakerDraftTests(unittest.TestCase):
    def test_background_and_serial_assign_the_same_turns_after_alignment(self):
        started, release = Event(), Event()
        first = [turn(0, 2, "speaker_1"), turn(1, 1.5, "speaker_2")]
        revised = [turn(0, 2, "speaker_2")]
        events = []

        def acoustic(worker, audio, callback):
            callback("analyzing_speakers", 1, 2)
            started.set()
            self.assertTrue(release.wait(3))
            return first, "model"

        with (patch("speaker_draft.analyze", side_effect=acoustic) as analyze,
              patch.object(speaker_review, "review", return_value=revised),
              patch.object(Path, "is_symlink", return_value=False)):
            current, baseline = draft(), draft()
            with background_analysis(None, None) as finish:
                self.assertTrue(started.wait(3))
                self.assertEqual(current, baseline)
                release.set()
                analyze_draft(current, None, None, lambda *e: events.append(e), pending=finish)
            self.assertEqual(analyze.call_count, 1)
            analyze_draft(baseline, None, None, None)
            self.assertEqual(current, baseline)
            self.assertEqual(events[0], ("analyzing_speakers", 0, 100))
            self.assertEqual(events[-1], ("analyzing_speakers", 100, 100))
            self.assertEqual(current["initial_speaker_turns"], first)

    def test_optional_cpu_failure_does_not_change_raw_draft(self):
        current = draft()
        with (patch("speaker_draft.analyze", side_effect=ValueError("unavailable")),
              background_analysis(None, None) as finish):
            with self.assertRaisesRegex(ValueError, "unavailable"):
                analyze_draft(current, None, None, None, pending=finish)
        self.assertEqual(current, draft())

    def test_abandoned_alignment_joins_analysis_before_closing_reader(self):
        from concurrent.futures import CancelledError

        started, finished = Event(), Event()

        def acoustic(worker, audio, callback):
            started.set()
            try:
                for n in range(100):
                    finished.wait(.01)
                    callback("analyzing_speakers", n, 100)
            except CancelledError:
                finished.set()
                raise

        with patch("speaker_draft.analyze", side_effect=acoustic):
            with background_analysis(None, None):
                self.assertTrue(started.wait(3))
            self.assertTrue(finished.is_set())

    def test_background_progress_before_join_is_not_published(self):
        started, visible = Event(), Mock()

        def acoustic(worker, audio, callback):
            callback("analyzing_speakers", 20, 100)
            started.set()
            return [turn(0, 2, "speaker_1")], "model"

        with (patch("speaker_draft.analyze", side_effect=acoustic),
              patch.object(speaker_review, "review", return_value=None),
              patch.object(Path, "is_symlink", return_value=False),
              background_analysis(None, None) as finish):
            self.assertTrue(started.wait(3))
            analyze_draft(draft(), None, None, visible, pending=finish)
        self.assertEqual([call.args for call in visible.call_args_list],
                         [("analyzing_speakers", 0, 100), ("analyzing_speakers", 100, 100)])

    def test_thread_unavailable_uses_serial_path(self):
        with (patch("concurrent.futures.ThreadPoolExecutor.submit", side_effect=RuntimeError()),
              background_analysis(None, None) as pending):
            self.assertIsNone(pending)

    def test_partial_window_keeps_sentences_without_guessing_speakers(self):
        doc = draft()
        doc["duration"] = 6
        doc["paragraphs"][-1]["end_ms"] = 6000
        doc["windows"].append(dict(start=3, end=6, result=dict(text="同意。明天发。")))
        doc["playback"]["windows"].append(dict(
            window=1, status="partial", untimed_suffix="发",
            tokens=[dict(text="同意", start=3, end=4), dict(text="明天", start=4.5, end=5.8)]))
        attach_speakers(doc, [turn(0, 6, "speaker_1")], "local")
        self.assertEqual([(p["text"], p["start_ms"], p["end_ms"], p["speaker"])
                          for p in doc["paragraphs"][-2:]],
                         [("同意。", 3000, 4500, None), ("明天发。", 4500, 6000, None)])

    def test_split_aligner_tokens_do_not_break_prices_or_identifiers(self):
        for value in ["￥1,200.50", "2026-12-19", "X2.1", "user@example.com"]:
            window = dict(start=0, end=4, result=dict(text="确认" + value + "。"))
            tokens = [dict(text="确认", start=0, end=.4)]
            for i, c in enumerate(c for c in value if c.isalnum()):
                tokens.append(dict(text=c, start=.6 + .2*i, end=.7 + .2*i))
            parts = paragraphs_for(window, dict(status="aligned", tokens=tokens),
                                   [turn(0, .4, "speaker_1"), turn(.6, .97, "speaker_2"),
                                    turn(.97, 4, "speaker_3")])
            self.assertEqual([p["text"] for p in parts], ["确认", value + "。"])

    def test_ownership_preserves_draft_and_uses_word_boundaries(self):
        doc = draft()
        original = copy.deepcopy(doc)
        attach_speakers(doc, [turn(.1, 1.2, "speaker_1"), turn(1.4, 2, "speaker_2")], "local")
        self.assertTrue(doc["speakers_available"])
        self.assertEqual(doc["speaker_model"], "local")
        self.assertEqual([(p["id"], p["speaker"], p["text"], p["start_ms"], p["end_ms"])
                          for p in doc["paragraphs"]],
                         [(0, "speaker_1", "确认 API。", 200, 1000), (1, "speaker_2", "好！", 1500, 1700)])
        for key in ("windows", "text", "playback"):
            self.assertEqual(doc[key], original[key])

    def test_no_assignment_on_competing_turns_or_weak_support(self):
        spans = [(0, 1000, "甲"), (1000, 2000, "乙"), (2000, 3000, "丙"), (3000, 4000, "丁")]
        turns = [turn(0, .8, "speaker_1"), turn(.5, 1, "speaker_2"),
                 turn(1, 2, "speaker_1", -.1), turn(2, 2.5, "speaker_2"), turn(3, 4, None)]
        self.assertEqual([(s, o) for *_, s, o in labels(spans, turns)],
                         [(None, True), (None, False), (None, False), (None, False)])

    def test_unaligned_windows_keep_text_without_guessing(self):
        doc = draft()
        doc["duration"] = 6
        doc["paragraphs"][-1]["end_ms"] = 6000
        doc["windows"].append(dict(start=3, end=6, result=dict(text="保留。")))
        doc["playback"]["windows"].append(dict(window=1, status="window_only", tokens=[]))
        attach_speakers(doc, [turn(0, 6, "speaker_1")], "local")
        self.assertIsNone(doc["paragraphs"][-1]["speaker"])
        self.assertEqual(doc["paragraphs"][-1]["text"], "保留。")

    def test_zero_duration_tokens_and_malformed_alignment(self):
        doc = draft()
        w, e = doc["windows"][0], doc["playback"]["windows"][0]
        e["tokens"][0].update(start=.4, end=.4)
        parts = paragraphs_for(w, e, [turn(0, 3, "speaker_1")])
        self.assertEqual("".join(p["text"] for p in parts), doc["text"])
        for token in [dict(text="错"), dict(start=5), dict(end=float("nan"))]:
            broken = copy.deepcopy(doc)
            broken["playback"]["windows"][0]["tokens"][0].update(token)
            before = copy.deepcopy(broken["paragraphs"])
            with self.assertRaises(ValueError):
                attach_speakers(broken, [turn(0, 3, "speaker_1")], "local")
            self.assertEqual(broken["paragraphs"], before)
            self.assertFalse(broken["speakers_available"])

    def test_bad_or_unavailable_turns_do_not_destroy_playback(self):
        for turns in [[], [turn(0, 5, "speaker_1")], [turn(0, 1, "speaker_0")],
                      [turn(0, 1, None)], [turn(.2, 1, "speaker_1", float("nan"))],
                      [turn(1, 2, "speaker_1"), turn(0, 1, "speaker_2")]]:
            doc = draft()
            with self.assertRaises(ValueError):
                attach_speakers(doc, turns, "local")
            self.assertEqual(doc, draft())
