import copy
import unittest

import numpy as np

from lab.experiments.microphone_array.beam_growth import grow
from lab.experiments.microphone_array.beam_turns import reading_order


class ReadingViewTests(unittest.TestCase):
    def setUp(self):
        self.data = dict(estimated_directions=4, segments=[
            dict(direction=1, start=0., end=3., text="出发，明天。"),
            dict(direction=4, start=.6, end=1., text="好。")],
            playback=dict(status="available", segments=[
                dict(segment=0, status="aligned", tokens=[
                    dict(text="出发", start=.08, end=.4),
                    dict(text="明天", start=1.36, end=1.8)]),
                dict(segment=1, status="aligned", tokens=[dict(text="好", start=.72, end=.88)])]))

    def test_interruption_keeps_original_index_text_and_offsets(self):
        before = copy.deepcopy(self.data)
        view = reading_order(self.data)
        self.assertEqual(view["text"], "方向 1　出发，\n方向 4　好。\n方向 1　明天。")
        self.assertEqual([p["start"] for p in view["pieces"]], [.08, .72, 1.36])
        for piece in view["pieces"]:
            source = before["segments"][piece["segment"]]
            self.assertEqual(source["text"][piece["begin"]:piece["stop"]], piece["text"])
        self.assertEqual(before, self.data)

    def test_long_first_token_is_not_a_pause(self):
        self.data["playback"]["segments"][0]["tokens"][0]["end"] = 1.
        self.assertEqual(len(reading_order(self.data)["pieces"]), 2)

    def test_with_no_interruption_retain_the_whole_statement(self):
        self.data["segments"].pop()
        self.data["playback"]["segments"].pop()
        view = reading_order(self.data)
        self.assertEqual(len(view["pieces"]), 1)
        self.assertEqual(view["pieces"][0]["text"], "出发，明天。")
        self.assertEqual(view["pieces"][0]["stop"], 6)

    def test_dont_split_an_unpunctuated_phrase_or_isolated_character(self):
        self.data["segments"][0]["text"] = "出发明天。"
        self.assertEqual(len(reading_order(self.data)["pieces"]), 2)
        self.data["segments"][0]["text"] = "出发，嗯。"
        self.data["playback"]["segments"][0]["tokens"][-1]["text"] = "嗯"
        self.assertEqual(len(reading_order(self.data)["pieces"]), 2)

    def test_empty_or_failed_groups_remain_at_their_original_clock(self):
        for text, status in [("", "empty"), ("出发，明天。", "window_only")]:
            self.data["segments"][0]["text"] = text
            self.data["playback"]["segments"][0].update(status=status, tokens=[])
            view = reading_order(self.data)
            self.assertEqual(len(view["pieces"]), 2)
            self.assertEqual(view["pieces"][0]["start"], 0)
            self.assertEqual(view["pieces"][0]["text"], text)

    def test_refuse_wrong_geometry_missing_index_and_changed_source(self):
        for field in [dict(estimated_directions=2), dict(playback=dict(status="unavailable"))]:
            with self.assertRaises(ValueError):
                reading_order(dict(self.data, **field))
        self.data["segments"][0]["text"] = "不能出发"
        with self.assertRaisesRegex(ValueError, "mismatch"):
            reading_order(self.data)
        self.data["playback"]["segments"][0]["segment"] = 2
        with self.assertRaisesRegex(ValueError, "order"):
            reading_order(self.data)

    def test_reject_malformed_timestamps(self):
        for t in [-.1, .2, float("inf"), float("nan"), 3.]:
            self.data["playback"]["segments"][0]["tokens"][1]["start"] = t
            with self.assertRaisesRegex(ValueError, "timing"):
                reading_order(self.data)


class ActivityExtensionTests(unittest.TestCase):
    def test_retain_only_weak_frames_connected_to_a_seed_in_same_direction(self):
        prob = np.array([[.31, .42], [.5, .3], [.3, .29], [.2, .51], [.45, .4]])
        np.testing.assert_array_equal(grow(prob, .3),
                                      [[1, 0], [1, 0], [1, 0], [0, 1], [0, 1]])
        np.testing.assert_array_equal(grow(prob, .5), prob >= .5)

    def test_invalid_activity_and_threshold_are_rejected(self):
        for prob, cutoff in [(np.ones(4), .4), (np.array([[np.nan]]), .5),
                             (np.ones((2, 2)), .6), (np.ones((2, 2)), 0)]:
            with self.assertRaises(ValueError):
                grow(prob, cutoff)


class OrderingAuditTests(unittest.TestCase):
    def test_link_crossings_count_distinct_links_not_repeated_characters(self):
        from lab.experiments.microphone_array.beam_timing import crossing_pairs
        self.assertEqual(crossing_pairs([[2, 2], [1, 1]]),
                         dict(merged=0, split=0, both=0, other=1))
        self.assertEqual(crossing_pairs([[0, 2], [1]])["split"], 1)
        self.assertEqual(crossing_pairs([[0], [1], [0]])["merged"], 1)
        self.assertEqual(crossing_pairs([[0, 1], [0]])["both"], 1)

    def test_combined_view_keeps_speaker_time_and_original_text(self):
        from lab.experiments.microphone_array.beam_align import ALIGN_ID
        from lab.experiments.microphone_array.beam_combined import combine
        meta = dict(directions=4, source="hash", samples=48000, groups=[
            dict(path="a", direction=0, spans=[[0, 48000]], text="今天，出发。", sha256="x", separated=True),
            dict(path="b", direction=2, spans=[[16000, 24000]], text="好。", sha256="y", separated=True)])
        rows = [dict(path="a", sha256="x", model=ALIGN_ID, transcript="t",
                     items=[dict(text="今天", start=.08, end=.48), dict(text="出发", start=1.6, end=2.)]),
                dict(path="b", sha256="y", model=ALIGN_ID, transcript="t",
                     items=[dict(text="好", start=.16, end=.32)])]
        baseline, _ = combine(meta, rows, "t")
        actual, _ = combine(meta, rows, "t", pause_ms=960)
        self.assertEqual([g["text"] for g in actual["groups"]], ["今天，", "好。", "出发。"])
        self.assertEqual([g["source_group"] for g in actual["groups"]], [0, 1, 0])
        for direction in (0, 2):
            def covered(data):
                mask = np.zeros(48000, dtype=int)
                for g in data["groups"]:
                    if g["direction"] == direction:
                        for a, b in g["spans"]:
                            mask[a:b] += 1
                return mask
            np.testing.assert_array_equal(covered(baseline), covered(actual))
