import unittest

import numpy as np

from lab.experiments.microphone_array.spatial_filter import BLOCK, FFT, cluster, features, separate
from lab.experiments.microphone_array.spatial_meeting import select
from lab.experiments.microphone_array.spatial_score import deduplicate, route, stream_errors


class SpatialTests(unittest.TestCase):
    def test_direction_clustering_is_deterministic_and_rejects_silence(self):
        signal = np.random.default_rng(7).normal(size=(10, BLOCK)).astype("float32")
        data = np.stack([np.roll(signal, k, axis=1) for k in range(8)], axis=-1)
        x = features(np.vstack([data, data[:, :, ::-1]]))
        scores = cluster(x, 2)
        np.testing.assert_allclose(cluster(x, 2), scores)
        labels = scores.argmax(axis=1)
        self.assertTrue((labels[:10] == labels[0]).all())
        self.assertTrue((labels[10:] != labels[0]).all())
        with self.assertRaises(ValueError):
            cluster(np.zeros_like(x), 2)

    def test_masked_overlap_add_preserves_exact_length_and_alignment(self):
        cov = np.tile(np.eye(8, dtype=np.complex64), (2, FFT//2+1, 1, 1))
        for n in (511, 512, 16001):
            samples = np.zeros((n, 8), dtype=np.float32)
            samples[[0, n//2, -1], 0] = 1
            tracks = separate(samples, cov)
            self.assertEqual(tracks.shape, (2, n))
            self.assertTrue(np.isfinite(tracks).all())
            np.testing.assert_allclose(tracks[0], tracks[1])
            np.testing.assert_allclose(tracks[0], samples[:, 0] / np.sqrt(8), atol=1e-5)

    def test_duplicate_tracks_are_charged_as_insertions(self):
        result = stream_errors(["甲乙丙丁"], ["甲乙丙丁", "甲乙丙丁"])
        self.assertEqual((result["errors"], result["insertions"]), (4, 4))
        self.assertEqual((result["hit4"], result["hyp4"]), (1, 2))
        self.assertEqual(stream_errors(["甲乙", "丙丁"], ["丙丁", "甲乙"])["errors"], 0)
        self.assertEqual(stream_errors(["甲乙", "丙丁"], ["甲乙"])["deletions"], 2)

    def test_guard_retains_short_separate_answers(self):
        text = ["原稿", "我们周一开一次会", "我们周一开一次会", "对"]
        self.assertEqual(deduplicate([1, 2, 3], text, [1, .2, .4, .1]), [2, 3])
        self.assertEqual(deduplicate([1, 2], text, [1, .2, .4, .1]), [0])
        scores = np.array([[.8, .1, .2], [.3, .4, .1], [.1, .8, .2]])
        self.assertEqual(route(scores, 0, 1, text), [0])
        self.assertEqual(route(scores, 0, 1.5, text), [1, 2])

    def test_holdout_excerpts_disjoint_within_recording(self):
        words = [dict(start=10*i, end=10*i+5, speaker="a", text="说话") for i in range(7)]
        self.assertEqual([c["start"] for c in select(words)], [0, 10])
        self.assertEqual([c["start"] for c in select(words, followup=True)], [20, 30, 40, 50])


class ContinuousSpatialTests(unittest.TestCase):
    def test_intervals_cover_input_and_fold_short_tail(self):
        from lab.experiments.microphone_array.spatial_continuous import intervals
        self.assertEqual(list(intervals(21*16000)), [(0, 160000), (160000, 336000)])
        self.assertEqual(list(intervals(23*16000)), [(0, 160000), (160000, 320000), (320000, 368000)])

    def test_spatial_gate_preserves_context_in_absolute_time(self):
        from lab.experiments.microphone_array.spatial_continuous import restrict
        scores = np.zeros((8, 2))
        scores[4, 1] = .8
        data = np.ones((2, 4*BLOCK), dtype=np.float32)
        filtered = restrict(data, scores, 2*BLOCK)
        self.assertEqual(filtered.shape, data.shape)
        self.assertTrue((filtered[0] == 0).all())
        self.assertTrue((filtered[1, 2*BLOCK-100:3*BLOCK+100] == 1).all())
        self.assertTrue((filtered[1, :BLOCK] == 0).all())
        self.assertTrue((filtered[1, -BLOCK//2:] == 0).all())

    def test_contained_echo_is_filtered_without_removing_short_agreement(self):
        texts = ["原音", "今天我们要一起讨论下个月的采购计划和预算", "一起讨论下个月的采购计划和预算", "一起讨论"]
        self.assertEqual(deduplicate([1, 2, 3], texts, [1, .5, .2, .3], nested=True), [1, 3])
        self.assertEqual(deduplicate([1, 2], texts, [1, .5, .2], nested=True), [0])

    def test_direction_count_stops_when_another_cluster_adds_little(self):
        from unittest.mock import patch
        from lab.experiments.microphone_array.spatial_filter import estimate_scores
        with patch("lab.experiments.microphone_array.spatial_filter.cluster", side_effect=[
                np.full((10, 2), .51), np.full((10, 3), .62), np.full((10, 4), .65)]) as fit:
            result = estimate_scores(np.ones((10, 2)))
        self.assertEqual(result.shape, (10, 3))
        self.assertEqual(fit.call_count, 3)

    def test_quiet_blocks_excluded_only_from_direction_count(self):
        from unittest.mock import patch
        from lab.experiments.microphone_array.spatial_filter import estimate_count
        levels = np.array([.01]*5 + [.3]*20)
        feat = np.arange(50).reshape(25, 2)
        with patch("lab.experiments.microphone_array.spatial_filter.estimate_scores",
            return_value=np.zeros((20, 3))) as fit:
            self.assertEqual(estimate_count(feat, levels), 3)
        np.testing.assert_array_equal(fit.call_args.args[0], feat[5:])
        with self.assertRaises(ValueError):
            estimate_count(feat, np.zeros(25))

    def test_reuse_verifies_old_file_and_exact_model_input(self):
        from lab.experiments.microphone_array.spatial_decode import verified_reuse
        from lab.validation.provenance import sha256
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as tmp:
            first = Path(tmp) / "track.wav"
            second = Path(tmp) / "new" / first.name
            second.parent.mkdir()
            first.write_bytes(b"old header")
            second.write_bytes(b"new header")
            row = dict(sha256=sha256(first), samples=2)
            args = (second, sha256(second), first.with_name("decode.jsonl"), row)
            def load(path, sr):
                return np.array([0, 1])
            self.assertEqual(verified_reuse(*args, load)["source_sha256"], row["sha256"])
            self.assertIsNone(verified_reuse(*args, lambda path, sr: np.array([0, int(path == str(first))])))
            first.write_bytes(b"changed")
            self.assertIsNone(verified_reuse(*args, load))


class WholeRecordingTests(unittest.TestCase):
    def test_partial_direction_block_preserves_pcm_tail(self):
        from lab.experiments.microphone_array.spatial_filter import restrict
        scores = np.array([[0, .8], [.8, 0]])
        samples = np.ones((2, 10), dtype="float32")
        filtered = restrict(samples, scores, 2*BLOCK)
        np.testing.assert_array_equal(filtered[0], samples[0])
        with self.assertRaises(ValueError):
            restrict(samples, scores, 3*BLOCK)

    def test_activity_includes_simultaneous_and_last_partial_block(self):
        from lab.experiments.microphone_array.spatial_activity import turns
        mask = np.array([[True, False], [True, True], [False, True]])
        result = turns(mask, 3*BLOCK + 100)
        self.assertEqual(result, [dict(start=0, end=2*BLOCK/16000, speaker="0"),
                                  dict(start=BLOCK/16000, end=(3*BLOCK+100)/16000, speaker="1")])
        with self.assertRaises(ValueError):
            turns(mask, 2*BLOCK)

    def test_bridge_does_not_modify_original_mask(self):
        from lab.experiments.microphone_array.spatial_activity import activity
        result = activity(np.array([[.9, .1], [.2, .5], [.7, .2]]))
        self.assertEqual(result["supported"][1].tolist(), [False, True])
        self.assertEqual(result["bridged"][1].tolist(), [True, True])

    def test_mono_gate_falls_back_to_original_not_downsampled(self):
        from lab.experiments.meetings.mono_separation import apply_gate
        texts = ["原音", "降采样", "成本太高", "考虑搬家"]
        self.assertEqual(apply_gate([.9, .08], texts), [0])
        self.assertEqual(apply_gate([.9, .1], texts), [2, 3])
        self.assertEqual(apply_gate([.9, .1], texts[:-1]+[""]), [0])
        with self.assertRaises(ValueError):
            apply_gate([np.nan, .1], texts)


class BeamActivityTests(unittest.TestCase):
    def test_scoring_includes_overlapping_turns_and_partial_block(self):
        from lab.experiments.microphone_array.beam_activity import exact_error, timeline
        grid = timeline([dict(speaker="a", start=0, end=2.2),
                         dict(speaker="b", start=.5, end=1.5)], 35200, 16000)
        metrics = exact_error(grid, np.array([[True, True], [True, False]]))
        self.assertAlmostEqual(metrics["missed_seconds"], .5)
        self.assertAlmostEqual(metrics["false_alarm_seconds"], .5)
        self.assertAlmostEqual(metrics["der"], 1/3.2)

    def test_grouping_preserves_overlapping_directions_and_silent_gaps(self):
        from lab.experiments.microphone_array.beam_transcript import speech_groups
        from lab.experiments.microphone_array.beam_levels import HOP
        mask = np.array([[True, False], [False, True], [True, True]])
        n = HOP*3+12
        self.assertEqual(speech_groups(mask, n), [(0, [(0, HOP), (2*HOP, n)]), (1, [(HOP, n)])])

    def test_long_turn_has_no_missing_or_duplicate_samples(self):
        from lab.experiments.microphone_array.beam_transcript import speech_groups
        from lab.experiments.microphone_array.beam_levels import HOP
        n = 29*16000+70
        mask = np.ones((n//HOP, 1), dtype=bool)
        groups = speech_groups(mask, n)
        self.assertEqual([x for k, spans in groups for x in spans],
                         [(0, 224000), (224000, 448000), (448000, n)])

    def test_correlated_streams_use_phase_bridge(self):
        from lab.experiments.microphone_array.beam_activity import adaptive_activity
        values = np.arange(24, dtype=float)+1
        mask = adaptive_activity(np.column_stack([values, values*2]),
                                 np.array([[.9, .1],[0.,.9],[.8,0.]]), .18, .6, 3)
        self.assertTrue(mask[:,0].all())
        self.assertEqual(mask[:,1].sum(), 8)

    def test_exact_error_counts_overlap_silence_and_confusion(self):
        from lab.experiments.microphone_array.beam_activity import exact_error, timeline
        grid = timeline([dict(speaker="a", start=0, end=2), dict(speaker="b", start=2, end=3)], 64000, 16000)
        metrics = exact_error(grid, np.array([[True,False],[False,True],[False,True],[False,True]]))
        self.assertAlmostEqual(metrics["confusion_seconds"], 1.)
        self.assertAlmostEqual(metrics["false_alarm_seconds"], 1.)
        self.assertAlmostEqual(metrics["der"], 2/3)

    def test_full_alignment_does_not_remap_each_minute(self):
        from lab.validation.stream_audit import audit
        words = [dict(speaker="a", start=0, end=2, text="一二三四五六七八九十"),
                 dict(speaker="b", start=61, end=63, text="甲乙丙丁戊己")]
        result = audit(dict(words=words, turns=words), ["一二三四五六七八九十甲乙丙丁戊己"])
        self.assertEqual(result["buckets"]["minute-1"]["lost"], 1)
        self.assertEqual(result["insertions"], 6)
        self.assertEqual(result["errors"], 12)

    def test_timing_mapping_cannot_reassign_swapped_text(self):
        from lab.experiments.microphone_array.beam_timing import joint
        ref = dict(words=[dict(start=0, end=1, speaker="a", text="甲"),
                          dict(start=2, end=3, speaker="b", text="乙")])
        groups = [dict(direction=0, spans=[[0,16000]], text="乙"),
                  dict(direction=1, spans=[[32000,48000]], text="甲")]
        result = joint(ref, groups)
        self.assertEqual(result["matching"], 0)
        self.assertEqual(result["time_assigned_errors"], 2)
        self.assertEqual(result["mapping"], {"a": 0, "b": 1})
        self.assertEqual(joint(ref, [])["time_assigned_errors"], 2)

    def test_right_words_wrong_interval_do_not_get_timing_credit(self):
        from lab.experiments.microphone_array.beam_timing import joint
        ref = dict(words=[dict(start=0, end=1, speaker="a", text="甲乙"),
                          dict(start=2, end=3, speaker="a", text="丙")])
        groups = [dict(direction=0, spans=[[32000,48000]], text="甲乙丙")]
        result = joint(ref, groups)
        self.assertEqual(result["matching"], 3)
        self.assertEqual(result["matching_in_interval"], 1)

    def test_phrase_review_preserves_missed_and_other_direction_candidates(self):
        from lab.experiments.microphone_array.beam_review import review
        ref = dict(words=[dict(start=0, end=2, speaker="a", text="五十个工位"),
                          dict(start=1, end=1.5, speaker="b", text="房租太贵"),
                          dict(start=3, end=4, speaker="a", text="有点堵车")])
        groups = [dict(direction=0, spans=[[0,32000]], text="需要五十个工位")]
        rows = list(review(ref, groups, ["房租", "堵车"]))
        self.assertEqual(len(rows), 2)
        self.assertFalse(rows[0]["candidates"][0]["expected"])
        self.assertEqual(rows[1]["candidates"], [])

    def test_conservative_mono_fallback_when_one_stream_explains_original(self):
        from lab.experiments.meetings.mono_separation import conservative_gate
        a = "下午两点在北门见面"
        self.assertEqual(conservative_gate([1, .5], [a, "", a, "明天取消开会"]), [0])
        self.assertEqual(conservative_gate([1, .5], ["下午两点在北门见面明天取消开会", "", a, "明天取消开会"]), [2,3])
        self.assertEqual(conservative_gate([1, .5], ["嗯", "", a, "明天取消开会"]), [0])

    def test_array_draft_preserves_regions_and_overlapping_groups(self):
        from lab.experiments.microphone_array.array_draft import draft
        data = dict(source="hash", samples=48000, directions=2, groups=[
            dict(direction=1, spans=[[16000, 32000]], separated=True, text="对"),
            dict(direction=0, spans=[[0, 20000], [30000, 48000]], separated=True, text="今天开会")])
        out = draft(data)
        self.assertEqual(out["text"], "方向 1　今天开会\n方向 2　对")
        self.assertEqual(out["segments"][0]["regions"][1], dict(start=1.875, end=3.0))
        self.assertFalse(out["speaker_identity_verified"])
        self.assertTrue(all(g["needs_review"] for g in out["segments"]))

    def test_array_draft_existing_output_and_mono_refused_before_inference(self):
        from lab.experiments.microphone_array.array_draft import transcribe
        from pathlib import Path
        import tempfile
        import soundfile as sf
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            wav = directory / "test.wav"
            sf.write(wav, np.zeros(16000), 16000)
            output = directory / "new.json"
            with self.assertRaises(FileExistsError):
                transcribe(wav, wav, Path(sys.executable), directory)
            with self.assertRaisesRegex(ValueError, "microphones"):
                transcribe(wav, output, Path(sys.executable), directory)
            self.assertFalse(output.exists())

    def test_split_only_at_interrupted_pause_with_context(self):
        from lab.experiments.microphone_array.beam_pauses import partitions
        spans = [[0, 32000], [40000, 80000]]
        main = dict(direction=0, spans=spans)
        other = dict(direction=1, spans=[[31000, 36000]])
        self.assertEqual(partitions([main, other]),
                         [(main, spans[:1]), (other, other["spans"]), (main, spans[1:])])
        self.assertEqual(len(partitions([main, other], minimum=2.5)), 2)
        self.assertEqual(len(partitions([main, other], gap=.6)), 2)
        other["spans"] = [[1000, 31000], [42000, 50000]]
        self.assertEqual(len(partitions([main, other])), 2)

    def test_assemble_checks_time_model_and_file_identity(self):
        import json
        from pathlib import Path
        import tempfile
        from lab.experiments.microphone_array.beam_transcript import assemble, LARGE_ID, sha256
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav = root / "00000.wav"
            wav.write_bytes(b"track")
            group = dict(direction=0, spans=[[0, 100]], path=wav.name, sha256=sha256(wav))
            row = dict(path=wav.name, sha256=sha256(wav), model=LARGE_ID, text="有", samples=100)

            def read(track, decoded):
                meta = dict(directions=2, samples=100, groups=[track])
                (root/"groups.json").write_text(json.dumps(meta))
                (root/"decode.jsonl").write_text(json.dumps(decoded))
                return assemble(root)

            self.assertEqual(read(group, row)["groups"][0]["text"], "有")
            for spans in ([], [[0, 101]], [[0, 70], [60, 100]], [[0, 0]]):
                with self.assertRaises(ValueError):
                    read(dict(group, spans=spans), row)
            for field in (dict(model="wrong"), dict(samples=10), dict(sha256="wrong")):
                with self.assertRaises(ValueError):
                    read(group, dict(row, **field))
            wav.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                read(group, row)

    def test_order_control_rejects_changed_number(self):
        from lab.experiments.microphone_array.beam_pauses import unchanged_only
        main = dict(direction=0, spans=[[0, 32000], [40000, 80000]], path="a", text="需要两三天")
        other = dict(direction=1, spans=[[31000, 36000]], path="b", text="嗯")
        meta = dict(source="source", samples=80000, directions=2, groups=[main, other])
        first = dict(main, spans=main["spans"][:1], text="需要")
        last = dict(main, spans=main["spans"][1:], text="两三千")
        candidate = dict(meta, groups=[first, other, last])
        self.assertEqual(unchanged_only(meta, candidate), meta)
        last["text"] = "两三天。"
        self.assertEqual(unchanged_only(meta, candidate), candidate)
        last["direction"] = 1
        with self.assertRaises(ValueError):
            unchanged_only(meta, candidate)
