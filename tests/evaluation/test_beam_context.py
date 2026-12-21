import copy
import unittest

import numpy as np

from lab.experiments.microphone_array.beam_context import support_gain
from lab.experiments.microphone_array.beam_guard import conflicts
from lab.experiments.microphone_array.beam_misses import changes
from lab.experiments.microphone_array.beam_seek_tail import prefix_only, probe
from lab.experiments.microphone_array.beam_words import word_spans


class ContextTests(unittest.TestCase):
    def test_restoration_mask_uses_relative_samples_and_smooth_edges(self):
        gain = support_gain([[8000, 9000], [11000, 12000]], 4000)
        self.assertEqual(gain.dtype, np.float32)
        self.assertEqual((gain[0], gain[2000], gain[-1]), (1, 0, 1))
        self.assertTrue(0 < gain[1320] < 1)
        np.testing.assert_array_equal(gain, gain[::-1])

    def test_asymmetric_context_is_clipped_and_merged_once(self):
        items = [dict(text="好", start=.16, end=.24), dict(text="的", start=.88, end=.96)]
        original = [[4000, 20000]]
        self.assertEqual(word_spans(items, "好的", original, 560, context_ms=(80, 240)),
                         ([[5280, 11680], [16800, 20000]], False))
        for left in (320, 400):
            self.assertEqual(word_spans(items, "好的", original, 560, context_ms=(left, 320)),
                             (original, False))
        with self.assertRaises(ValueError):
            word_spans(items, "好的", original, 560, context_ms=(-1, 160))

    def test_speaker_seconds_include_overlaps_and_exclude_empty_text(self):
        turns = [dict(start=0, end=2), dict(start=1, end=3)]
        old = [dict(text="好", spans=[[0, 32000]]), dict(text="。", spans=[[16000, 48000]])]
        new = [dict(text="嗯", spans=[[16000, 48000]]), dict(text="好", spans=[[16000, 32000]])]
        self.assertEqual(changes(turns, old, new),
                         dict(before=2, after=1, added=1, recovered=2, added_overlap=0, recovered_overlap=1))

    def test_final_out_of_bounds_token_is_not_used_for_playback(self):
        items = [dict(text="好", start=0, end=.16), dict(text="的", start=.16, end=.24)]
        self.assertEqual(prefix_only(items, "好的。", 2560), [0])
        self.assertEqual(prefix_only(items, "好吧", 2560), [])
        self.assertEqual(prefix_only(items, "好的", 2400), [])
        items[0]["start"] = -.08
        self.assertEqual(prefix_only(items, "好的", 2560), [])

    def test_timing_correction_requires_four_valid_characters(self):
        group = dict(spans=[[16000, 64000]], text="今天开会", starts=None, prefix=[0, 1.28, 1.44])
        self.assertEqual(probe(group, 0)["corrected"], 1)
        group["prefix"].append(1.6)
        self.assertAlmostEqual(probe(group, 0)["corrected"], 2.12)
        self.assertEqual(probe(group, 0)["forced"], 1)
        group["prefix"][-1] = 2.4
        self.assertEqual(probe(group, 0)["corrected"], 1)


class CrossTalkTests(unittest.TestCase):
    def setUp(self):
        self.old = [dict(path="a", direction=0, spans=[[0, 10], [30, 50]], separated=True, text="是的"),
                    dict(path="b", direction=1, spans=[[10, 30]], separated=True, text="今天，不开会。")]
        self.new = copy.deepcopy(self.old)
        self.new[0]["text"] = "今天不开会了"

    def test_new_phrase_from_simultaneous_peer_reverts_whole_group(self):
        self.assertEqual(conflicts(self.old, self.new), {0: [1]})
        self.old[0]["text"] = "今天不开会了。"
        self.assertEqual(conflicts(self.old, self.new), {})

    def test_touching_or_same_direction_is_not_a_peer(self):
        for groups in (self.old, self.new):
            groups[1]["spans"] = [[50, 60]]
        self.assertFalse(conflicts(self.old, self.new))
        for groups in (self.old, self.new):
            groups[1].update(spans=[[10, 30]], direction=0)
        self.assertFalse(conflicts(self.old, self.new))

    def test_short_agreement_does_not_discard_new_words(self):
        self.new[0]["text"] = "不开会，明天再说"
        self.assertFalse(conflicts(self.old, self.new))

    def test_mismatched_sources_fail_before_selection(self):
        self.new[1]["text"] = "错误"
        with self.assertRaisesRegex(ValueError, "continuous"):
            conflicts(self.old, self.new)
        self.new[1]["direction"] = 2
        with self.assertRaisesRegex(ValueError, "geometry"):
            conflicts(self.old, self.new)
        with self.assertRaises(ValueError):
            conflicts(self.old, self.new[:1])


class ExtensionTests(unittest.TestCase):
    def test_extra_audio_stops_at_same_direction_or_file_boundary(self):
        from lab.experiments.microphone_array.beam_extend import extensions
        groups = [dict(direction=0, spans=[[0, 16000]], starts=[.84]),
                  dict(direction=1, spans=[[16000, 20000]], starts=[.16]),
                  dict(direction=0, spans=[[18000, 24000]], starts=[.32])]
        self.assertEqual(extensions(groups, 25000), [2000, 5000, 1000])

    def test_no_extension_for_uncertain_or_contiguous_segments(self):
        from lab.experiments.microphone_array.beam_extend import extensions
        groups = [dict(direction=0, spans=[[0, 16000]], starts=[.96]),
                  dict(direction=0, spans=[[16000, 20000]], starts=None),
                  dict(direction=0, spans=[[24000, 32000]], starts=[.24])]
        self.assertEqual(extensions(groups, 48000), [0, 0, 0])
        groups[1]["spans"][0][0] -= 1
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            extensions(groups, 48000)


class TimeConstrainedTests(unittest.TestCase):
    def test_same_text_too_far_away_counts_as_deletion_and_insertion(self):
        from lab.experiments.microphone_array.beam_timed_text import constrained
        words = [dict(start=0., end=.32, speaker="A", text="你好")]
        groups = [dict(direction=0, spans=[[48000, 64000]], text="你好", starts=[0, .16])]
        strict = constrained(words, groups, 1)
        self.assertEqual((strict["length"], strict["insertions"], strict["deletions"]), (2, 2, 2))
        self.assertEqual(constrained(words, groups, 5)["errors"], 0)

    def test_spoken_characters_share_token_clock_and_keep_failed_groups(self):
        from lab.experiments.microphone_array.beam_timed_text import characters
        groups = [dict(direction=0, spans=[[0, 16000]], text="API。", starts=[.16]*3),
                  dict(direction=1, spans=[[16000, 32000]], text="好的。", starts=None)]
        rows = list(characters(groups))
        self.assertEqual("".join(r["words"] for r in rows), "api好的")
        self.assertEqual([r["start_time"] for r in rows], [.16, .16, .16, 1.25, 1.75])
        groups[0]["starts"][-1] = 1.
        with self.assertRaisesRegex(ValueError, "Invalid character"):
            list(characters(groups))


class TailGateTests(unittest.TestCase):
    def test_weak_or_silent_direction_cannot_add_a_phrase(self):
        from lab.experiments.microphone_array.beam_tail_gate import decision
        old = dict(direction=1, text="开")
        trial = dict(text="开会了", spans=[[0, 400]])
        for amplitude, result in ((0., "weak"), (.49, "weak"), (.5, "take")):
            tracks = np.array([[1., -1.], [amplitude, -amplitude]])
            self.assertEqual(decision(old, trial, [], tracks, .5), result)
        self.assertEqual(decision(old, trial, [], np.zeros((2, 10)), 0.), "weak")

    def test_novel_text_is_compared_with_peers_over_the_extended_span(self):
        from lab.experiments.microphone_array.beam_tail_gate import decision
        old = dict(direction=0, text="明天", spans=[[0, 100]])
        trial = dict(text="明天再开会", spans=[[0, 400]])
        peer = dict(text="明天再开会吗", direction=1, spans=[[200, 300]])
        self.assertEqual(decision(old, trial, [peer], np.ones((2, 100)), .5), "duplicate")
        self.assertEqual(decision(old, trial, [old], np.ones((2, 100)), .5), "take")


class PooledCandidateTests(unittest.TestCase):
    def test_weight_rates_by_reference_characters_and_speaker_seconds(self):
        from lab.experiments.microphone_array.beam_candidate import aggregate

        def report(key, length, seconds):
            return dict(id=key, chronological=dict(length=length, errors=1), cp=dict(errors=1),
                        nonempty=dict(reference_speaker_seconds=seconds, missed_seconds=1,
                                      false_alarm_seconds=1, confusion_seconds=0),
                        joint=dict(matching_in_interval=3), playback=dict(rows=[]))

        first, second = report("a", 5, 10), report("b", 15, 40)
        result = aggregate([first, second])
        self.assertEqual((result["cer"], result["der"], result["timed"]), (.1, .08, 6))
        with self.assertRaises(ValueError):
            aggregate([first, first])


class NegationReviewTests(unittest.TestCase):
    def test_local_polarity_edit_is_visible_even_if_another_marker_is_added(self):
        from lab.experiments.microphone_array.beam_negation import removed
        self.assertEqual(removed("不会的，你线上", "会的，你线上"), [0])
        self.assertEqual(removed("我没有，明天到。", "我有，明天不到。"), [1])
        self.assertEqual(removed("不想去", "不想去了"), [])
        self.assertEqual(removed("没事儿", "没事"), [])
