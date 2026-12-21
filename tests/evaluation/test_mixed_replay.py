import hashlib
import io
from pathlib import Path
import tempfile
import unittest

import numpy as np
import soundfile as sf

from lab.benchmarks.mixed_replay import (LARGE_ID, RATE, assemble, language_error_counts, longest_run,
                          score_run, timed_row, verify_audio)


class MixedReplayTests(unittest.TestCase):
    def test_character_edits_follow_reference_language_and_insertion_anchor(self):
        words = [dict(language="en", text="cat"), dict(language="mixed", text="中英")]
        counts = language_error_counts(words, "cat 中英", "cut 中英语")
        self.assertEqual(counts["en"], dict(reference=3, deletions=0, insertions=0,
                                             substitutions=1, errors=1, error_rate=1/3))
        self.assertEqual(counts["mixed"]["reference"], 2)
        self.assertEqual(counts["mixed"]["errors"], 1)
        self.assertEqual(sum(v["errors"] for v in counts.values()), 2)


    def test_history_exhaustion_is_read_from_run_end_and_verified(self):
        from lab.benchmarks.mixed_replay import history_exhaustions
        records = [dict(history=3, history_tokens=32, history_preview=True), {}]
        owner = dict(utterance_id=1, start=0, received_samples=RATE, history_accepted=False)
        entry = dict(utterance_id=1, end_sample=RATE, final=True)
        self.assertIsNone(history_exhaustions([{}, {}], [owner]))
        for items in (None, [entry, entry], [dict(entry, final=False)], [dict(entry, end_sample=RATE+1)]):
            records[-1]["history_exhausted"] = items
            with self.assertRaisesRegex(ValueError, "history exhaustion"):
                history_exhaustions(records, [owner])
        records[-1]["history_exhausted"] = [entry]
        self.assertEqual(history_exhaustions(records, [owner]), [entry])
        with self.assertRaisesRegex(ValueError, "history exhaustion"):
            history_exhaustions(records, [dict(owner, history_accepted=True)])

    def test_split_needs_a_local_reference_and_adjacent_finals(self):
        from lab.benchmarks.mixed_replay import split_candidates
        words = [dict(text="Environmental issues", start=0, end=2)]
        finals = [dict(text="environment。", end=1), dict(text="al impact", start=1)]
        self.assertEqual(len(split_candidates(words, finals)), 1)
        self.assertEqual(split_candidates([dict(words[0], start=1)], finals), [])
        finals[1]["start"] = 1.1
        self.assertEqual(split_candidates(words, finals), [])

    def test_longest_with_mixed_includes_exact_second_gap_and_breaks_ties_early(self):
        def clip(start, length, lang):
            return dict(offset=start, length=length, language=lang)

        rows = [clip(0, 4*RATE, "zh"), clip(6*RATE, RATE, "en"),
                clip(8*RATE, RATE, "mixed"), clip(10*RATE+1, 3*RATE, "mixed")]
        self.assertEqual(longest_run(reversed(rows)), rows[1:3])
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            longest_run(rows + [clip(1, RATE, "mixed")])

    def test_source_names_and_identity(self):
        row = dict(path="ses3_spk7_1_L19688_12.9200_7.4000.wav",
                   original_speaker_id=7, session_id=3, duration=7.4)
        self.assertEqual(timed_row(row)["offset"], 206720)
        for changes in (dict(session_id=2), dict(original_speaker_id=12), dict(duration=7.5)):
            with self.assertRaises(ValueError):
                timed_row(dict(row, **changes))

    def test_replay_preserves_rounding_samples_and_inserts_only_gap(self):
        data = io.BytesIO()
        sf.write(data, np.array([3, -4, 5], dtype=np.int16), RATE, format="WAV", subtype="PCM_16")
        row = dict(offset=1, length=2, audio=dict(bytes=data.getvalue()), id="a",
                   language="mixed", transcription="hi 好")
        ref, audio = assemble("sample", [row, dict(row, id="b", offset=5)])
        self.assertEqual(audio.tolist(), [3, -4, 5, 0, 0, 3, -4, 5])
        self.assertEqual(ref["words"][1]["start"], 5/RATE)
        with tempfile.TemporaryDirectory() as folder:
            wav = Path(folder) / "sample.wav"
            sf.write(wav, audio, RATE)
            np.testing.assert_array_equal(verify_audio(wav, audio), audio / 32768)
            with self.assertRaisesRegex(ValueError, "differs"):
                verify_audio(wav, audio + 1)

    def test_mixed_settings_and_unrelated_pcm_are_rejected(self):
        from lab.benchmarks.continuous_replay import verified_settings
        from lab.experiments.recognition.mlx_qwen_candidate import Q8_ID
        pcm = np.zeros(RATE, dtype="<f4")
        start = dict(paced=True, model=LARGE_ID, probe_sha256="a"*64,
                     pcm_f32_sha256=hashlib.sha256(pcm.tobytes()).hexdigest())
        with self.assertRaisesRegex(ValueError, "Mixed settings"):
            score_run({}, pcm, [dict(start, model=Q8_ID)], verified_settings(start, pcm))
        with self.assertRaisesRegex(ValueError, "Expected paced"):
            score_run({}, pcm, [dict(start, model="unknown")], None)
        with self.assertRaisesRegex(ValueError, "Mixed settings"):
            score_run({}, pcm, [start], dict(history=3))
        with self.assertRaisesRegex(ValueError, "PCM digest"):
            score_run({}, pcm + 1, [start], None)


class PauseScreenTests(unittest.TestCase):
    def test_silero_reactivation_cancels_pending_endpoint(self):
        from lab.experiments.recognition.pause_screen import endpoints, STEP
        scores = [(i*STEP, p) for i, p in enumerate([.8, .2, .4, .6, .2, .4, .1, .2], 1)]
        self.assertEqual(list(endpoints(scores, 8*STEP, 64, 10)),
                         [(0, 7*STEP/RATE), (7*STEP/RATE, 8*STEP/RATE)])

    def test_limit_rounds_down_and_retains_unvoiced_tail(self):
        from lab.experiments.recognition.pause_screen import endpoints, STEP
        scores = [(i*STEP, .1) for i in range(1, 63)] + [(32000, .1)]
        self.assertEqual(list(endpoints(scores, 32000, 128, 2)), [(0, 1.984), (1.984, 2)])

    def test_context_and_state_do_not_include_future_audio(self):
        from lab.experiments.recognition.pause_screen import probabilities, STEP

        class Session:
            def run(self, names, inputs):
                seen.append(inputs)
                return np.array([.5]), inputs["state"] + 1

        seen = []
        data = np.arange(STEP+10, dtype="float32")
        self.assertEqual(list(probabilities(Session(), data)), [(STEP, .5), (STEP+10, .5)])
        np.testing.assert_array_equal(seen[0]["input"][0], np.pad(data[:STEP], (64, 0)))
        np.testing.assert_array_equal(seen[1]["input"][0], np.pad(data[STEP-64:], (0, STEP-10)))
        self.assertTrue((seen[1]["state"] == 1).all())
