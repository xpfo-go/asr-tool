import copy
from types import SimpleNamespace
import unittest

import numpy as np

from lab.experiments.microphone_array.beam_align import ALIGN_ID, validated_times
from lab.experiments.microphone_array.beam_align_score import attach, clocks, order
from forced_qwen import alignment_index, playback_entry
from draft_archive import pieces
from fact_review import playback_hints


class ForcedAlignmentTests(unittest.TestCase):
    def test_last_token_at_cut_keeps_verified_sentence_times_only(self):
        text = "预算不变。下周确认。OK!"
        tokens = [dict(text=w, start=a, end=b) for w, a, b in
                  [("预算", .1, .5), ("不", .6, .7), ("变", .8, 1.1),
                   ("下周", 2, 2.8), ("确认", 3, 4.9), ("OK", 5, 5)]]
        window = dict(start=60, end=65, result=dict(text=text))
        for start, end in [(5, 5), (4.96, 5.2)]:
            tokens[-1].update(start=start, end=end)
            with self.assertRaisesRegex(ValueError, "outside"):
                validated_times(tokens, text, 80000)
            entry = dict(window=0, **playback_entry(tokens, text, 960000, 1040000))
            self.assertEqual(entry["status"], "partial")
            self.assertEqual(entry["untimed_suffix"], "OK")
            self.assertEqual(len(entry["tokens"]), 5)
            parts = pieces(window, entry)
            self.assertEqual(parts, [(60, 62, "预算不变。"), (62, 65, "下周确认。OK!")])
            doc = dict(windows=[window], playback=dict(windows=[entry]),
                       paragraphs=[dict(id=i, text=t) for i, (_, _, t) in enumerate(parts)])
            hints = playback_hints(doc)
            self.assertEqual(hints[0][2], (60600, 60700))
            self.assertEqual(hints[1][-2:], [(63000, 64900), None])
            for invalid in ("", "NO"):
                entry["untimed_suffix"] = invalid
                self.assertEqual(pieces(window, entry), [(60, 65, text)])
                self.assertEqual(playback_hints(doc), {})

    def test_partial_playback_cannot_hide_other_errors(self):
        items = [dict(text="甲", start=0, end=.2), dict(text="乙", start=.2, end=.4),
                 dict(text="丙", start=.5, end=.8)]
        for index, changes in [(0, dict(end=.3)), (1, dict(start=.5, end=.5)),
                               (2, dict(start=.6)), (2, dict(end=float("nan"))),
                               (2, dict(text="丁")), (1, dict(text=""))]:
            broken = copy.deepcopy(items)
            broken[index].update(changes)
            self.assertEqual(playback_entry(broken, "甲乙丙", 0, 8000)["status"], "window_only")
        self.assertEqual(playback_entry(items[-1:], "丙", 0, 8000)["status"], "window_only")

    def test_one_failed_window_keeps_surrounding_seek_points_and_progress(self):
        class Model:
            def generate(self, *, audio, text, language):
                if text == "乙":
                    raise RuntimeError("unsupported utterance")
                token = SimpleNamespace(text=text, start_time=.08, end_time=.40)
                return SimpleNamespace(items=[token])

        windows = [dict(start=i, end=i+1, samples=16000, result={"text": text})
                   for i, text in enumerate("甲乙丙")]
        progress = []
        index = alignment_index(Model(), np.zeros(48000), windows,
                                progress=lambda *event: progress.append(event))
        entries = index["windows"]
        self.assertEqual([e["status"] for e in entries], ["aligned", "window_only", "aligned"])
        self.assertEqual(entries[1]["tokens"], [])
        self.assertEqual(entries[2]["tokens"][0]["start"], 2.08)
        self.assertEqual(progress, [("reviewing", i, 3) for i in range(1, 4)])

    def test_mixed_tokens_share_a_start_and_do_not_replace_text(self):
        items = [dict(text="开", start=0, end=.16), dict(text="API", start=.24, end=.48)]
        self.assertEqual(validated_times(items, "开 ＡＰＩ。", 8000), [0, .24, .24, .24])
        with self.assertRaisesRegex(ValueError, "changed"):
            validated_times(items, "开 App", 8000)

    def test_invalid_model_output_is_never_a_timestamp(self):
        for start, end in [(-.08, .16), (.24, .16), (float("nan"), .2), (0, float("inf")),
                           (.5, .5), (.16, .59)]:
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                validated_times([dict(text="好", start=start, end=end)], "好", 8000)
        with self.assertRaisesRegex(ValueError, "sequence"):
            validated_times([dict(text="好", start=0, end=.4),
                             dict(text="的", start=.32, end=.48)], "好的", 8000)

    def test_index_preserves_empty_and_failed_windows_and_uses_absolute_seconds(self):
        class FakeModel:
            def generate(self, *, audio, text, language):
                if language != "Chinese" or len(audio) != 8000:
                    raise AssertionError
                token = SimpleNamespace(text="好", start_time=.08, end_time=.56)
                return SimpleNamespace(items=[token])

        windows = [dict(start=i/2, end=(i+1)/2, samples=8000, result={"text": text})
                   for i, text in enumerate(["", "好。", "不"])]
        original = copy.deepcopy(windows)
        audio = np.zeros(24000)
        entries = alignment_index(FakeModel(), audio, windows)["windows"]
        self.assertEqual(windows, original)
        self.assertEqual([e["status"] for e in entries], ["empty", "aligned", "window_only"])
        self.assertEqual(entries[1]["tokens"], [dict(text="好", start=.58, end=1.)])
        self.assertEqual(entries[2]["tokens"], [])
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            alignment_index(FakeModel(), audio, windows[:-1])
        with self.assertRaisesRegex(ValueError, "Misaligned"):
            alignment_index(FakeModel(), audio, windows[1:])

    def test_earlier_speech_can_move_a_group_but_preserves_text(self):
        groups = [dict(path="a", direction=0, sha256="x", text="甲。", spans=[[0, 16000]]),
                  dict(path="b", direction=1, sha256="y", text="乙。", spans=[[1600, 8000]])]
        rows = [dict(model=ALIGN_ID, transcript="log", path=g["path"], sha256=g["sha256"],
                     items=[dict(text=g["text"][0], start=t, end=t+.08)])
                for g, t in zip(groups, [.48, 0], strict=True)]
        attached, failures = attach(groups, rows, "log")
        self.assertFalse(failures)
        self.assertEqual(order(attached, "group"), ("甲。 乙。", 0))
        self.assertEqual(order(attached, "forced"), ("乙。 甲。", 2))
        with self.assertRaisesRegex(ValueError, "frozen"):
            attach(groups, rows, "wrong")
        with self.assertRaises(ValueError):
            attach(groups, rows[:-1], "log")
        rows[0]["items"][0]["end"] = 2
        attached, failures = attach(groups, rows, "log")
        self.assertEqual(sum(failures.values()), 1)
        self.assertEqual(clocks(attached[0], 0)["forced"], 0)
        self.assertEqual(order(attached, "forced"), ("甲。 乙。", 0))


class InterleaveTests(unittest.TestCase):
    def test_preserve_characters_and_punctuation_when_inserting_a_reply(self):
        from lab.experiments.microphone_array.beam_interleave import interleave
        groups = [dict(direction=0, text="等一下，我们走。", spans=[[0, 32000]],
                       starts=[0, .16, .32, .8, 1., 1.2]),
                  dict(direction=1, text="好。", spans=[[6400, 11200]], starts=[.08])]
        self.assertEqual([x[2] for x in interleave(groups)], ["等一下，", "好。", "我们走。"])
        self.assertEqual(len(interleave(groups, .72)), 2)
        self.assertEqual(len(interleave(groups[:1])), 1)
        groups[0]["starts"] = None
        self.assertEqual(len(interleave(groups)), 2)


class WordTimingTests(unittest.TestCase):
    def test_bridge_tests_the_unpadded_gap_and_keeps_times_in_original_audio(self):
        from lab.experiments.microphone_array.beam_words import word_spans
        items = [dict(text="好", start=0, end=.16), dict(text="的", start=.8, end=1.04)]
        spans = [[16000, 18000], [24000, 32000]]
        self.assertEqual(word_spans(items, "好的", spans, 560),
                         ([[16000, 19840], [27520, 32000]], False))
        self.assertEqual(word_spans(items, "好的", spans, 960), ([[16000, 32000]], False))
        self.assertEqual(word_spans(items, "不行", spans, 960), (spans, True))

    def test_point_estimate_has_context_even_for_short_utterance(self):
        from lab.experiments.microphone_array.beam_words import word_spans
        original = [[123, 1147]]
        self.assertEqual(word_spans([dict(text="嗯", start=0, end=0)], "嗯", original, 560),
                         (original, False))

    def test_array_playback_uses_original_file_clock_without_modifying_segments(self):
        from lab.experiments.microphone_array.beam_align import playback_index
        group = dict(path="a", sha256="x", text="嗯", spans=[[16000, 24000]])
        row = dict(model=ALIGN_ID, transcript="log", path="a", sha256="x",
                   items=[dict(text="嗯", start=.16, end=.4)])
        data = playback_index([group], [row], "log")
        self.assertEqual(data["segments"][0], dict(segment=0, status="aligned",
                                                    tokens=[dict(text="嗯", start=1.16, end=1.4)]))
        self.assertEqual(group["spans"], [[16000, 24000]])


class JointCandidateTests(unittest.TestCase):
    def test_reply_gets_own_piece_without_overwriting_the_original_audio(self):
        from lab.experiments.microphone_array.beam_combined import combine
        original = dict(directions=2, samples=32000, groups=[
            dict(direction=0, text="等一下，我们走。", spans=[[0, 32000]], path="a", sha256="x"),
            dict(direction=1, text="好。", spans=[[6400, 11200]], path="b", sha256="y")])
        rows = [dict(model=ALIGN_ID, transcript="frozen", path=g["path"], sha256=g["sha256"],
                     items=[dict(text=c, start=t, end=t+.08) for c, t in zip(text, starts, strict=True)])
                for g, text, starts in zip(original["groups"], ["等一下我们走", "好"],
                                           [[0, .16, .32, .8, 1., 1.2], [.08]], strict=True)]
        result, fallback = combine(original, rows, "frozen")
        self.assertEqual(fallback, 0)
        self.assertEqual([g["source_group"] for g in result["groups"]], [0, 1, 0])
        self.assertEqual([g["text"] for g in result["groups"]], ["等一下，", "好。", "我们走。"])
        left, _, right = result["groups"]
        self.assertEqual(left["spans"][-1][1], right["spans"][0][0])
        self.assertEqual(original["groups"][0]["spans"], [[0, 32000]])

    def test_annotation_sensitivity_retains_original_words(self):
        from lab.experiments.microphone_array.beam_reference_order import adjacent_units
        words = [dict(start=0, end=2, text="甲", speaker="a"),
                 dict(start=1, end=3, text="乙", speaker="b"),
                 dict(start=2, end=4, text="丙", speaker="a")]
        frozen = copy.deepcopy(words)
        unit, joins, pairs = adjacent_units(words)
        self.assertEqual((joins, pairs), (1, 1))
        self.assertEqual([u["text"] for u in unit], ["甲丙", "乙"])
        self.assertEqual(words, frozen)
