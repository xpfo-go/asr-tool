import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import soundfile as sf

from lab.experiments.microphone_array.beam_adaptive import adapt, reusable
from lab.experiments.microphone_array.beam_align import ALIGN_ID, LARGE_ID, digest
from lab.experiments.microphone_array.beam_evidence import probabilities
from lab.experiments.microphone_array.beam_phrases import phrases
from lab.experiments.microphone_array.beam_realign import partition


class DirectionEvidenceTests(unittest.TestCase):
    def test_recurrent_streams_keep_separate_context_and_reset_between_meetings(self):
        class Session:
            def __init__(self):
                self.blocks = []
                self.states = []

            def run(self, _, feed):
                self.blocks.append(feed["input"])
                self.states.append(feed["state"])
                self.assertions(feed)
                return np.array([[.25], [.75]], dtype="float32"), feed["state"]+1

            @staticmethod
            def assertions(feed):
                if feed["input"].shape != (2, 576) or feed["state"].shape != (2, 2, 128):
                    raise AssertionError("Unexpected batch geometry")

        session = Session()
        tracks = np.arange(2*2300, dtype=np.float32).reshape(2, -1)
        first = probabilities(session, tracks)
        np.testing.assert_array_equal(first, [[.25, .75], [.25, .75]])
        np.testing.assert_array_equal(session.blocks[0][:, :64], 0)
        np.testing.assert_array_equal(session.blocks[1][:, :64], tracks[:, 448:512])
        np.testing.assert_array_equal(session.states[3], 3)
        np.testing.assert_array_equal(probabilities(session, tracks), first)
        np.testing.assert_array_equal(session.states[4], 0)

    def test_evidence_only_extends_connected_weak_frames_in_selected_direction(self):
        prob = np.array([[.4, .4], [.2, .3], [.5, .55], [.31, .31], [.45, .41]])
        speech = np.array([[.9, .9], [.9, .1], [.5, .1], [.91, .7], [.91, .2]])
        mask, info = adapt(prob, speech)
        self.assertEqual(info["votes"], [2, 0])
        self.assertEqual(info["weak"], [2, 4])
        np.testing.assert_array_equal(mask, [[0, 0], [0, 0], [1, 1], [1, 0], [1, 0]])
        alt, _ = adapt(prob[:, ::-1], speech[:, ::-1])
        np.testing.assert_array_equal(alt[:, ::-1], mask)

    def test_ties_or_no_weak_frames_give_no_evidence(self):
        prob = np.array([[.3, .1], [.5, .9], [.45, .1]])
        mask, info = adapt(prob, np.ones_like(prob))
        np.testing.assert_array_equal(mask, prob >= .5)
        self.assertEqual(info["threshold"], [.5, .5])

    def test_linear_calibration_does_not_bridge_rejected_frame(self):
        prob = np.array([[.5, .1], [.48, .1], [.32, .1], [.49, .1]])
        speech = np.array([[.5, .1], [.6, .3], [.1, .9], [.4, .3]])
        mask, info = adapt(prob, speech)
        self.assertAlmostEqual(info["threshold"][0], 11/30)
        np.testing.assert_array_equal(mask[:, 0], [True, True, False, False])

    def test_invalid_evidence_is_rejected(self):
        prob = np.ones((4, 2))
        for v in [np.ones(4), np.ones((4, 3)), prob*np.nan, prob*1.1]:
            with self.assertRaises(ValueError):
                adapt(prob, v)
        with self.assertRaises(ValueError):
            adapt(prob, prob, low=.4, high=.4)


class ReuseTests(unittest.TestCase):
    @staticmethod
    def build(folder, spans, text, fingerprints):
        folder.mkdir()
        groups = []
        with (folder/"decode.jsonl").open("w") as stream:
            for i, (span, phrase, value) in enumerate(zip(spans, text, fingerprints, strict=True)):
                wav = folder/f"{i:05d}.wav"
                sf.write(wav, np.full(1600, value, np.float32), 16000, subtype="FLOAT")
                g = dict(direction=0, spans=[span], path=wav.name, sha256=digest(wav), separated=True)
                groups.append(g)
                print(json.dumps(dict(path=g["path"], sha256=g["sha256"], text=phrase,
                                      samples=1600, model=LARGE_ID)), file=stream)
        (folder/"groups.json").write_text(json.dumps(dict(source="wave", directions=2, samples=6400,
                                                           groups=groups)))
        return groups

    def test_reindex_only_identical_audio_and_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = root/"old"
            groups = self.build(old, [[1600, 3200]], ["再见"], [.2])
            record = dict(path="00000.wav", model=ALIGN_ID, transcript=digest(old/"decode.jsonl"),
                          sha256=groups[0]["sha256"], items=[])
            (root/"old.jsonl").write_text(json.dumps(record))
            for label, text in (("same", "再见"), ("changed", "再建")):
                after = root/label
                self.build(after, [[0, 1600], [1600, 3200]], ["新", text], [.1, .2])
                _, cached, fresh = partition(old, root, after)
                self.assertIn("00000.wav", fresh)
                if label == "same":
                    self.assertEqual(cached["00001.wav"]["reused_from"], "00000.wav")
                else:
                    self.assertFalse(cached)
                    self.assertIn("00001.wav", fresh)

    def test_different_samples_at_same_position_are_never_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp)/"old", Path(tmp)/"new"
            self.build(old, [[0, 1600]], ["这"], [.1])
            self.build(new, [[0, 1600]], ["这"], [.2])
            with self.assertRaisesRegex(ValueError, "different audio"):
                list(reusable(old, new))

    def test_replaced_waveform_always_gets_new_alignment_even_for_same_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old, new = root/"old", root/"new"
            groups = self.build(old, [[0, 1600]], ["好"], [.1])
            self.build(new, [[0, 1600]], ["好"], [.2])
            fingerprint = digest(old/"decode.jsonl")
            record = dict(path="00000.wav", model=ALIGN_ID, transcript=fingerprint,
                          sha256=groups[0]["sha256"], items=[])
            (root/"old.jsonl").write_text(json.dumps(record))
            path = new/"groups.json"
            meta = json.loads(path.read_text())
            path.write_text(json.dumps(dict(meta, replaced=[0], parent_decode=fingerprint)))
            _, cached, fresh = partition(old, root, new, changed_audio=True)
            self.assertEqual((cached, fresh), ({}, ["00000.wav"]))
            with self.assertRaisesRegex(ValueError, "different audio"):
                partition(old, root, new)
            for indices, parent in [([1], fingerprint), ([0, 0], fingerprint), ([0], "other")]:
                path.write_text(json.dumps(dict(meta, replaced=indices, parent_decode=parent)))
                with self.assertRaisesRegex(ValueError, "replacement list"):
                    partition(old, root, new, changed_audio=True)


class PhraseTests(unittest.TestCase):
    def test_equal_text_in_another_direction_or_time_is_not_a_timed_match(self):
        words = [dict(start=0, end=1, speaker="A", text="不会电商五十个左右。")]
        groups = [dict(direction=0, text=words[0]["text"], spans=[[0, 16000]]),
                  dict(direction=1, text="不会", spans=[[0, 16000]]),
                  dict(direction=1, text="电商", spans=[[16000, 32000]]),
                  dict(direction=1, text="五十个人左右", spans=[[32000, 40000]])]
        result = {r["phrase"]: r["status"] for r in phrases(words, groups, {"A": 1})}
        self.assertEqual(result, {"不会": "timed", "电商": "outside", "五十个左右": "unmatched"})

    def test_one_recognized_phrase_cannot_satisfy_two_occurrences(self):
        words = [dict(start=0, end=1, speaker="A", text="一个电商，电商。")]
        groups = [dict(direction=0, text="电商", spans=[[0, 16000]])]
        matches = list(phrases(words, groups, {"A": 0}))
        self.assertEqual(sorted(m["status"] for m in matches), ["timed", "unmatched"])
        self.assertTrue(all(r["category"] == "term" for r in matches))


class ChangeTests(unittest.TestCase):
    @staticmethod
    def group(text, start=0, direction=0):
        return dict(path="00000.wav", direction=direction, text=text, starts=None,
                    spans=[[start*16000, (start+1)*16000]])

    def test_repeated_phrases_are_paired_once_and_in_the_same_direction(self):
        from lab.experiments.microphone_array.beam_changes import changes
        old = [self.group("没有，没有。")]
        new = [self.group("没有"), self.group("没有", direction=1)]
        rows = list(changes(old, new, 0))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["side"], "before")
        self.assertEqual(len(rows[0]["nearby"]), 1)
        self.assertEqual(rows[0]["timing"], "uniform")

    def test_same_phrase_elsewhere_does_not_suppress_a_warning(self):
        from lab.experiments.microphone_array.beam_changes import changes
        rows = list(changes([self.group("停车位")], [self.group("停车位", 3)], 0))
        self.assertEqual([r["side"] for r in rows], ["before", "after"])
        self.assertFalse(any(r["nearby"] for r in rows))

    def test_simultaneous_peer_does_not_cancel_a_dispute(self):
        from lab.experiments.microphone_array.beam_changes import changes
        other = self.group("五十个", direction=1)
        old = [self.group("五十个"), other, self.group("五十个", 4, direction=1)]
        row, = changes(old, [self.group("我说个"), other], 0)
        self.assertEqual(row["side"], "before")
        self.assertEqual([p["direction"] for p in row["peers"]], [1])

    def test_changed_quantity_is_flagged_in_both_drafts_without_rewriting(self):
        from lab.experiments.microphone_array.beam_changes import changes
        old = self.group("一个月，五十个。")
        new = self.group("一个月，一百五十个。")
        rows = list(changes([old], [new], 0))
        self.assertEqual([r["phrase"] for r in rows], ["五十个", "一百五十个"])
        self.assertEqual(rows[1]["nearby"][0]["text"], old["text"])
        self.assertEqual(rows[0]["text"], "一个月，五十个。")


class RelistenTests(unittest.TestCase):
    def test_clips_use_original_samples_at_both_edges(self):
        from lab.experiments.microphone_array.beam_relisten import windows
        self.assertEqual(list(windows(0, 160000)), [(0, 28000), (0, 40000), (0, 64000)])
        self.assertEqual(list(windows(9.5, 160000)), [(140000, 160000), (128000, 160000), (104000, 160000)])
        with self.assertRaises(ValueError):
            list(windows(10, 160000))

    def test_only_the_same_timed_quantity_counts(self):
        from lab.experiments.microphone_array.beam_relisten import support
        row = dict(phrase="五十个", category="quantity", start=5.)
        self.assertTrue(support(row, "五十个。", [1, 1.1, 1.2], 4))
        self.assertFalse(support(row, "五十个。", [1, 1.1, 1.2], 5))
        self.assertFalse(support(row, "一百五十个。", [0, .2, .4, .6, .8], 4.5))
        with self.assertRaises(ValueError):
            support(row, "五十个", [.5], 4.5)


class CutAuditTests(unittest.TestCase):
    def test_one_step_tie_moves_only_continuation_and_keeps_source(self):
        from lab.experiments.microphone_array.beam_cut_audit import continuation_first, individual
        pieces = [dict(segment=0, direction=1, start=0, begin=0, text="甲"),
                  dict(segment=1, direction=0, start=2, begin=0, text="乙"),
                  dict(segment=0, direction=1, start=2.08, begin=1, text="丙")]
        view, moved = continuation_first(pieces, 80)
        self.assertEqual(moved, 1)
        self.assertEqual([p["text"] for p in view], ["甲", "丙", "乙"])
        row, = individual(pieces, "甲丙乙")
        self.assertEqual(row["change"], -2)
        self.assertEqual(row["interruptions"], ["乙"])
        pieces[2]["start"] = 2.081
        self.assertEqual(continuation_first(pieces, 80), (pieces, 0))

    def test_never_jump_over_another_continuation_or_the_same_direction(self):
        from lab.experiments.microphone_array.beam_cut_audit import continuation_first
        for begin, direction in [(1, 0), (0, 1)]:
            pieces = [dict(begin=begin, direction=direction, start=1),
                      dict(begin=1, direction=1, start=1.02)]
            self.assertEqual(continuation_first(pieces, 80), (pieces, 0))
