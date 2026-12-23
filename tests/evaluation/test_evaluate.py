import unittest
from unittest import mock
from argparse import Namespace
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tarfile
import time

import psutil

from lab.validation import provenance
from lab.benchmarks import evaluate
from lab.benchmarks.candidates import native_hypothesis, validate_firered_aed_log, validate_nano_log, validate_qwen_log
from lab.benchmarks.evaluate import annotation, diarization_scores, score, score_diarization
from lab.datasets.fixtures import (ALI_MANUAL_CHOICES, ASCEND_SPEAKERS, alimeeting_textgrid,
                      prepare_alimeeting_manual, prepare_ascend_mixed, prepare_nonspeech_controls,
                      prepare_fleurs_mandarin, validate_selection)
from lab.metrics.metrics import (correction_scores, english_word_counts, error_counts, normalize,
                                 speaker_text_scores, summarize)
from lab.validation.provenance import (audio_frontend_fingerprint, finalize_resources, kernel_peak_rss,
                        memory_pressure_level, model_fingerprint, run_measured, sha256, validate_case)
from praatio import textgrid
import pyarrow as pa
import pyarrow.parquet as pq
import soundfile as sf


class EvaluationTest(unittest.TestCase):
    def test_qwen_meeting_scores_published_speakers_and_counts_abstentions(self):
        turns = [dict(start=0, end=2, speaker="A"), dict(start=1, end=3, speaker="B")]
        ref = dict(duration=3, turns=turns, words=[dict(turns[0], text="go now"),
                                                  dict(turns[1], text="no")])
        ps = [dict(start_ms=0, end_ms=500, text="go", speaker="speaker_1"),
              dict(start_ms=500, end_ms=2000, text="now", speaker="speaker_1"),
              dict(start_ms=2000, end_ms=3000, text="no", speaker=None, speaker_hint="speaker_2")]
        result = evaluate.meeting_paragraph_scores(ref, ps)
        self.assertEqual(result["paragraph_timeline"]["der"], .5)
        self.assertEqual(result["paragraph_unattributed_seconds"], 1)
        self.assertEqual(result["speaker_text"]["wer"]["assigned_errors"], 1)
        self.assertEqual(result["speaker_text"]["cer"]["unattributed_units"], 2)
        self.assertEqual(result["speaker_text"]["cer"]["errors_including_unattributed"], 4)
        for p in ps:
            p["speaker"] = None
        result = evaluate.meeting_paragraph_scores(ref, ps)
        self.assertEqual(result["paragraph_timeline"]["der"], 1)
        self.assertEqual(result["speaker_text"]["cer"]["error_rate_including_unattributed"], 2)

    def test_qwen_meeting_unknown_reference_never_counts_as_full_cpcer(self):
        t = dict(start=0, end=1, speaker="A")
        ref = dict(duration=1, turns=[t], words=[dict(t, text="甲"), dict(t, speaker=None, text="乙")])
        ps = [dict(start_ms=0, end_ms=1000, text="甲", speaker="speaker_1")]
        result = evaluate.meeting_paragraph_scores(ref, ps)
        self.assertEqual(result["unlabeled_reference_items"], 1)
        self.assertNotIn("speaker_text", result)
        self.assertEqual(result["speaker_text_known_reference"]["cer"]["reference_units"], 1)
        self.assertEqual(evaluate.meeting_paragraph_scores(dict(ref, speaker_scoring_applicable=False), ps),
                         {"speaker_scoring_applicable": False})

    def test_score_qwen_delivery_preserves_raw_and_published_text_separately(self):
        from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            audio_hash = "b" * 64
            reference = dict(id="case", split="dev", audio_sha256=audio_hash, duration=3,
                             turns=[], text="start now", language="en")
            settings = dict(backend="mlx", language="auto", temperature=0,
                            window_policy="fixed_nonoverlapping", window_seconds=60)
            raw = dict(duration=3, model=LARGE_ID, settings=settings, decoding_settings=settings,
                       source=dict(sha256=audio_hash), speakers_available=False, text="start now",
                       windows=[dict(start=0, end=3, samples=48000,
                                     result=dict(text="start now", lang=["English"]))],
                       paragraphs=[dict(id=0, start_ms=0, end_ms=3000, text="start")])
            ref = directory / "reference.json"
            ref.write_text(json.dumps(reference))
            draft = directory / "transcript.json"
            draft.write_text(json.dumps(raw))
            report = dict(input_duration_seconds=3, audio_sha256=audio_hash, transcript_sha256=sha256(draft),
                          qwen_language="auto", model=LARGE_ID, window_count=1, decoding_settings=settings)
            path = directory / "report.json"
            path.write_text(json.dumps(report))
            result = evaluate.score_delivery(ref, directory)
            self.assertEqual(result["cer"], 0)
            self.assertEqual(result["paragraph_wer"], .5)
            self.assertFalse(result["speaker_scoring_applicable"])
            self.assertNotIn("attributed_timeline", result)
            self.assertEqual(json.loads(draft.read_bytes()), raw)
            path.write_text(json.dumps(dict(report, window_count=2)))
            with self.assertRaisesRegex(ValueError, "delivery report disagree"):
                evaluate.score_delivery(ref, directory)

            turn = dict(start=0, end=3, speaker="A")
            ref.write_text(json.dumps(dict(reference, turns=[turn], words=[dict(turn, text="start now")])))
            raw.update(speakers_available=True, speaker_model="fixture")
            raw["paragraphs"][0].update(speaker="speaker_1")
            draft.write_text(json.dumps(raw))
            report.update(qwen_meeting=True, speakers_available=True, warnings=[],
                          speaker_model="fixture", transcript_sha256=sha256(draft))
            path.write_text(json.dumps(report))
            result = evaluate.score_delivery(ref, directory)
            self.assertEqual(result["paragraph_timeline"]["der"], 0)
            self.assertNotIn("attributed_timeline", result)
            self.assertEqual(result["speaker_text"]["wer"]["assigned_cp_error_rate"], .5)
            self.assertEqual(result["cer"], 0)
            path.write_text(json.dumps(dict(report, speaker_model="different")))
            with self.assertRaisesRegex(ValueError, "meeting report"):
                evaluate.score_delivery(ref, directory)

    def test_score_delivery_checks_the_recording_and_published_transcript(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            audio_hash = "a" * 64
            reference = {"id": "meeting", "split": "dev", "duration": 3, "text": "start now",
                         "audio_sha256": audio_hash, "language": "en", "turns": [
                             {"start": 0, "end": 2, "speaker": "a"}]}
            transcript = {"source": {"sha256": audio_hash}, "duration": 3,
                          "language": "en", "text": "start now", "segments": [
                              {"start": 0, "end": 2, "speaker": "x", "text": "start now"}],
                          "paragraphs": [
                              {"id": 0, "start_ms": 0, "end_ms": 1000, "speaker": "x",
                               "text": "start"}]}
            reference_path = directory / "reference.json"
            transcript_path = directory / "transcript.json"
            report_path = directory / "report.json"
            reference_path.write_text(json.dumps(reference))
            transcript_path.write_text(json.dumps(transcript))
            report = {"audio_sha256": audio_hash, "transcript_sha256": sha256(transcript_path),
                      "input_duration_seconds": 3}
            report_path.write_text(json.dumps(report))

            result = evaluate.score_delivery(reference_path, directory)
            self.assertEqual(result["paragraph_wer"], .5)
            self.assertEqual(result["paragraph_timeline"]["der"], .5)
            self.assertEqual(result["cer"], 0)
            self.assertEqual(result["audio_sha256"], audio_hash)
            self.assertEqual(result["transcript_sha256"], sha256(transcript_path))
            self.assertEqual(result["delivery_report_sha256"], sha256(report_path))
            self.assertEqual(result["reference_sha256"], sha256(reference_path))

            reference["speaker_scoring_applicable"] = False
            reference_path.write_text(json.dumps(reference))
            result = evaluate.score_delivery(reference_path, directory)
            self.assertFalse(result["speaker_scoring_applicable"])
            self.assertNotIn("paragraph_timeline", result)

            reference_path.write_text(json.dumps(dict(reference, audio_sha256="b" * 64)))
            with self.assertRaisesRegex(ValueError, "Reference audio"):
                evaluate.score_delivery(reference_path, directory)
            reference_path.write_text(json.dumps(reference))

            transcript["source"]["sha256"] = "b" * 64
            transcript_path.write_text(json.dumps(transcript))
            with self.assertRaisesRegex(ValueError, "Transcript checksum"):
                evaluate.score_delivery(reference_path, directory)
            report_path.write_text(json.dumps(dict(report, transcript_sha256=sha256(transcript_path))))
            with self.assertRaisesRegex(ValueError, "Transcript source"):
                evaluate.score_delivery(reference_path, directory)

    def test_scores_published_paragraphs_and_segment_attribution_separately(self):
        turns = [{"start": 0, "end": 2, "speaker": "a"}, {"start": 1, "end": 3, "speaker": "b"}]
        reference = {"id": "meeting", "split": "dev", "duration": 3, "text": "Let's start",
                     "language": "en", "turns": turns}
        hypothesis = {"text": "Let's start", "language": "en", "duration": 3, "segments": [
            dict(turns[0], text="Let's "), dict(turns[1], text="start")], "paragraphs": [
            {"id": 0, "text": "Let's", "start_ms": 0, "end_ms": 2000, "speaker": "x"},
            {"id": 1, "text": "stop", "start_ms": 1000, "end_ms": 3000, "speaker": None}]}
        report = score(reference, hypothesis)
        self.assertEqual(report["attributed_timeline"]["der"], 0)
        self.assertEqual(report["paragraph_timeline"]["der"], .5)
        self.assertEqual(report["paragraph_timeline"]["missed_seconds"], 2)
        self.assertEqual(report["chronological_wer"], 0)
        self.assertEqual(report["paragraph_wer"], .5)
        self.assertEqual(summarize([report])["meeting-en"]["paragraph_timeline"]["der"], .5)
        self.assertNotIn("paragraph_timeline", score(reference, hypothesis, speakers=False))
        hypothesis["paragraphs"][1]["end_ms"] = 3001
        with self.assertRaisesRegex(ValueError, "paragraph interval"):
            score(reference, hypothesis)

    def test_diarization_only_scores_overlap_and_unknown_without_text_claims(self):
        reference = {"id": "meeting", "split": "dev", "duration": 3, "domain": "meeting",
                     "text": "not transcribed", "turns": [
                         {"start": 0, "end": 2, "speaker": "a"},
                         {"start": 1, "end": 3, "speaker": "b"}]}
        hypothesis = {"duration": 3, "speaker_turns": [
            {"start": 0, "end": 2, "speaker": "x"},
            {"start": 1, "end": 3, "speaker": None}]}
        result = score_diarization(reference, hypothesis)
        self.assertEqual(result["raw_diarization"]["der"], .5)
        self.assertEqual(result["raw_diarization"]["missed_seconds"], 2)
        for name in ("cer", "speaker_text", "attributed_timeline"):
            self.assertNotIn(name, result)
        self.assertIsNone(summarize([result])["meeting"]["cer"]["error_rate"])
        for duration in (0, float("nan"), 4):
            with self.assertRaisesRegex(ValueError, "duration"):
                score_diarization(reference, dict(hypothesis, duration=duration))
        reference["speaker_scoring_applicable"] = False
        with self.assertRaisesRegex(ValueError, "cannot establish"):
            score_diarization(reference, hypothesis)

    def test_diarization_runner_rejects_text_options(self):
        for candidate in ("diarization", "sortformer"):
            for no_speakers, prompt in ((True, ""), (False, "terms")):
                with self.subTest(candidate=candidate, no_speakers=no_speakers):
                    with self.assertRaisesRegex(ValueError, "requires speakers"):
                        evaluate.run(Namespace(candidate=candidate, no_speakers=no_speakers, prompt=prompt))

    def test_sortformer_runner_scores_timelines_without_asr_fields(self):
        with tempfile.TemporaryDirectory() as root, mock.patch("sys.stdout", new_callable=io.StringIO):
            cache = Path(root)
            case = cache / "cases/fixture"
            case.mkdir(parents=True)
            (case / "audio.wav").write_bytes(b"audio")
            turns = [{"start": 0, "end": 1, "speaker": "a"}]
            reference = {"id": case.name, "corpus": "test", "domain": "meeting-en",
                         "duration": 1, "split": "dev", "turns": turns,
                         "audio_sha256": sha256(case / "audio.wav")}
            (case / "reference.json").write_text(json.dumps(reference))
            args = Namespace(binary=Path(sys.executable), candidate="sortformer", model_dir=cache,
                             label="sortformer", cases="*", deny_network=False,
                             no_speakers=False, prompt="", acceptance=False)

            def measured(command, log, **kwargs):
                Path(command[command.index("-o") + 1]).write_text(json.dumps({
                    "duration": 1, "speaker_turns": turns, "settings": {"threshold": .5}}))
                return {"elapsed_seconds": 1}

            with mock.patch.object(evaluate, "CACHE", cache), mock.patch(
                    "lab.benchmarks.evaluate.model_fingerprint", return_value={}), mock.patch(
                    "lab.benchmarks.evaluate.audio_frontend_fingerprint", return_value={}), mock.patch(
                    "lab.benchmarks.evaluate.run_measured", side_effect=measured):
                evaluate.run(args)
            report = json.loads((cache / "reports" / args.label / "report.json").read_text())[0]
            self.assertEqual(report["raw_diarization"]["der"], 0)
            self.assertEqual(report["decoding_settings"], {"threshold": .5})
            self.assertNotIn("cer", report)

    def test_model_fingerprint_accepts_onnx_only_and_rejects_empty_weights(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            (directory / "tokens.txt").write_text("tokens")
            with self.assertRaisesRegex(ValueError, "No model weight"):
                model_fingerprint(directory)
            (directory / "embedding.onnx").write_bytes(b"model")
            self.assertEqual(model_fingerprint(directory)["embedding.onnx"]["sha256"],
                             sha256(directory / "embedding.onnx"))

    def test_model_fingerprint_accepts_gguf_and_rejects_partial_downloads(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            model = directory / "model.gguf"
            model.write_bytes(b"GGUF-test-fixture")
            self.assertEqual(model_fingerprint(directory)[model.name]["sha256"], sha256(model))
            model.rename(directory / "model.gguf.part")
            with self.assertRaisesRegex(ValueError, "incomplete"):
                model_fingerprint(directory)

    def test_model_fingerprint_accepts_mlx_safetensors_weights(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            model = directory / "model.safetensors"
            model.write_bytes(b"safetensors-test-fixture")
            self.assertEqual(model_fingerprint(directory)[model.name]["sha256"],
                             sha256(model))

    def test_fleurs_uses_all_human_clips_in_frozen_order_without_speaker_claims(self):
        with tempfile.TemporaryDirectory() as root, mock.patch("sys.stdout", new_callable=io.StringIO):
            cache = Path(root)
            audio = io.BytesIO()
            sf.write(audio, [.25] * 16000, 16000, format="WAV", subtype="PCM_16")
            rows = [{"id": i // 2, "path": f"{i:02}.wav", "num_samples": 16000,
                     "raw_transcription": f"不要{i}，repeat repeat。", "transcription": "not the raw reference",
                     "audio": {"bytes": audio.getvalue(), "path": f"{i:02}.wav"}}
                    for i in reversed(range(25))]
            parquet = cache / "fleurs.parquet"
            pq.write_table(pa.Table.from_pylist(rows), parquet)
            prepare_fleurs_mandarin(cache, parquet, "https://example.invalid/fleurs", sha256(parquet))
            selection = json.loads((cache / "fleurs-mandarin-selection.json").read_text())
            self.assertEqual(selection["clips"], 25)
            self.assertEqual(selection["acceptance_recordings"], [])
            self.assertFalse(selection["speaker_disjointness_verified"])
            self.assertEqual(len(selection["reference_checksums"]), 2)
            case = cache / "cases/fleurs-cmn-00-replay-dev"
            reference = json.loads((case / "reference.json").read_text())
            self.assertEqual(reference["source_clips"][0]["path"], "00.wav")
            self.assertEqual(reference["source_clips"][-1]["path"], "23.wav")
            self.assertEqual(reference["words"][0]["text"], "不要0，repeat repeat。")
            self.assertEqual((reference["words"][0]["start"], reference["words"][0]["end"]), (1, 2))
            self.assertEqual(reference["duration"], 49)
            self.assertEqual(reference["turns"], [])
            self.assertFalse(reference["speaker_scoring_applicable"])
            self.assertTrue(all(w["speaker"] is None for w in reference["words"]))
            validate_case(case, reference, selection["reference_checksums"][case.name])
            samples, rate = sf.read(case / "audio.wav")
            self.assertEqual(rate, 16000)
            self.assertEqual(samples[:16000].max(), 0)
            self.assertEqual(samples[16000:32000].min(), .25)
            self.assertEqual(samples[32000:48000].max(), 0)
            original = selection["reference_checksums"]
            prepare_fleurs_mandarin(cache, parquet, "https://example.invalid/fleurs", sha256(parquet))
            self.assertEqual(original, json.loads((cache / "fleurs-mandarin-selection.json").read_text())[
                "reference_checksums"])

    def test_fleurs_rejects_changed_source_duplicate_clip_and_bad_manual_reference(self):
        with tempfile.TemporaryDirectory() as root, mock.patch("sys.stdout", new_callable=io.StringIO):
            cache = Path(root)
            audio = io.BytesIO()
            sf.write(audio, [0.] * 16000, 16000, format="WAV", subtype="PCM_16")
            row = {"id": 1, "path": "clip.wav", "num_samples": 16000, "raw_transcription": "不要12",
                   "audio": {"bytes": audio.getvalue(), "path": "clip.wav"}}
            parquet = cache / "fleurs.parquet"
            pq.write_table(pa.Table.from_pylist([row]), parquet)
            with self.assertRaisesRegex(ValueError, "checksum"):
                prepare_fleurs_mandarin(cache, parquet, "source", "changed")
            for rows, message in (([row, row], "Duplicate"),
                                  ([dict(row, num_samples=32000)], "sample count"),
                                  ([dict(row, raw_transcription="")], "human transcript")):
                pq.write_table(pa.Table.from_pylist(rows), parquet)
                with self.assertRaisesRegex(ValueError, message):
                    prepare_fleurs_mandarin(cache, parquet, "source", sha256(parquet))

    def test_fleurs_prepare_cli_routes_pinned_validation_source(self):
        args = Namespace(corpus="fleurs-mandarin", download=False)
        parquet = Path("fleurs.parquet")
        with mock.patch("lab.benchmarks.evaluate.source", return_value=parquet) as source, mock.patch(
                "lab.datasets.fixtures.prepare_fleurs_mandarin") as prepare:
            evaluate.prepare(args)
        source.assert_called_once_with("fleurs-cmn-validation.parquet", False)
        prepare.assert_called_once_with(evaluate.CACHE, parquet, *evaluate.SOURCES["fleurs-cmn-validation.parquet"])

    def test_fleurs_runner_rejects_a_changed_frozen_reference(self):
        with tempfile.TemporaryDirectory() as root:
            cache = Path(root)
            case = cache / "cases/fleurs-cmn-00-replay-dev"
            case.mkdir(parents=True)
            (case / "audio.wav").write_bytes(b"audio")
            reference = {"id": case.name, "corpus": "fleurs", "duration": 1, "split": "dev",
                         "speaker_scoring_applicable": False, "audio_sha256": sha256(case / "audio.wav")}
            (case / "reference.json").write_text(json.dumps(reference))
            (cache / "fleurs-mandarin-selection.json").write_text(json.dumps({
                "reference_checksums": {case.name: "original-frozen-checksum"}}))
            args = Namespace(binary=Path(sys.executable), candidate="whisper", model_dir=cache, label="guard",
                             cases="fleurs-*", deny_network=False, no_speakers=True, prompt="", acceptance=False)
            with mock.patch.object(evaluate, "CACHE", cache), mock.patch(
                    "lab.benchmarks.evaluate.model_fingerprint", return_value={}):
                with self.assertRaisesRegex(ValueError, "reference changed"):
                    evaluate.run(args)

    def test_nonspeech_controls_are_reproducible_and_have_empty_references(self):
        with tempfile.TemporaryDirectory() as root, mock.patch("sys.stdout", new_callable=io.StringIO):
            cache = Path(root)
            first = prepare_nonspeech_controls(cache, duration=1)
            second = prepare_nonspeech_controls(cache, duration=1)
            self.assertEqual([r["audio_sha256"] for r in first], [r["audio_sha256"] for r in second])
            self.assertEqual(len(first), 4)
            for reference in first:
                self.assertEqual(reference["text"], "")
                self.assertEqual(reference["turns"], [])
                self.assertFalse(reference["speaker_scoring_applicable"])
                case = cache / "cases" / reference["id"]
                validate_case(case, reference)
                samples, sample_rate = sf.read(case / "audio.wav")
                self.assertEqual((len(samples), sample_rate), (16000, 16000))
                if reference["id"] == "control-silence-dev":
                    self.assertTrue((samples == 0).all())

    def test_speaker_permutation_is_not_an_error(self):
        reference = [{"start": 0, "end": 1, "speaker": "A"},
                     {"start": 1, "end": 2, "speaker": "B"}]
        hypothesis = [{"start": 0, "end": 1, "speaker": "speaker_2"},
                      {"start": 1, "end": 2, "speaker": "speaker_1"}]
        self.assertEqual(diarization_scores(reference, hypothesis, 2)["der"], 0)

    def test_unknown_is_missed_speech(self):
        reference = [{"start": 0, "end": 2, "speaker": "A"}]
        hypothesis = [{"start": 0, "end": 2, "speaker": None}]
        self.assertEqual(diarization_scores(reference, hypothesis, 2)["der"], 1)

    def test_overlap_is_included(self):
        reference = [{"start": 0, "end": 2, "speaker": "A"},
                     {"start": 0, "end": 2, "speaker": "B"}]
        result = diarization_scores(reference, reference[:1], 2)
        self.assertEqual(result["der"], .5)
        self.assertEqual(result["missed_seconds"], 2)

    def test_malformed_times_fail(self):
        with self.assertRaises(ValueError):
            annotation([{"start": float("nan"), "end": 2, "speaker": "A"}], 2)
        with self.assertRaises(ValueError):
            annotation([{"start": 0, "end": 3, "speaker": "A"}], 2)

    def test_text_integrity_and_silence_insertions(self):
        reference = {"duration": 2, "id": "silence", "split": "dev", "turns": [], "text": ""}
        hypothesis = {"duration": 2, "language": "en", "segments": [], "text": "invented"}
        with self.assertRaises(ValueError):
            score(reference, hypothesis)
        hypothesis["segments"] = [{"start": 0, "end": 2, "speaker": None, "text": "invented"}]
        self.assertEqual(score(reference, hypothesis)["word_errors"], 1)

    def test_english_word_errors_in_mixed_text(self):
        reference = {"duration": 2, "id": "mixed", "split": "dev", "turns": [],
                     "text": "中文hello world don't use GPT4，１２次 [UNK]",
                     "language": "mixed", "domain": "mixed"}
        hypothesis = {"duration": 2, "language": "mixed",
                      "text": "中文helloworld don't use GPT4，１２次",
                      "segments": [{"start": 0, "end": 2, "speaker": None,
                                    "text": "中文helloworld don't use GPT4，１２次"}]}
        report = score(reference, hypothesis, speakers=False)
        self.assertEqual(report["english_word_errors"], 2)
        self.assertEqual(report["reference_english_words"], 5)
        self.assertEqual((report["english_insertions"], report["english_deletions"],
                          report["english_substitutions"]), (0, 1, 1))
        self.assertEqual(report["english_wer"], .4)
        self.assertEqual(summarize([report])["mixed"]["english_wer"]["errors"], 2)
        reference["text"] = "中文１２次"
        hypothesis["text"] = "中文１２次hello"
        hypothesis["segments"][0]["text"] = hypothesis["text"]
        report = score(reference, hypothesis, speakers=False)
        self.assertEqual(report["english_word_errors"], 1)
        self.assertEqual(report["reference_english_words"], 0)
        self.assertIsNone(report["english_wer"])

    def test_english_word_normalization_and_empty_reference(self):
        identical = english_word_counts("中文ＦＯＯ don’t use R2D2，１２次",
                                        "中文foo don't use r2d2，12次")
        self.assertEqual((identical["errors"], identical["length"]), (0, 4))
        insertion = english_word_counts("中文", "中文hello")
        self.assertEqual((insertion["insertions"], insertion["length"]), (1, 0))
        self.assertIsNone(insertion["error_rate"])

    def test_normalization_preserves_numbers_and_negation(self):
        self.assertEqual(normalize("NOT １２, don't 没有。"), "not 12 don't 没有")

    def test_empty_nonspeech_language_keeps_domain_and_scores_zero_insertions(self):
        reference = {"duration": 2, "id": "silence", "split": "dev", "turns": [],
                     "text": "", "language": None, "domain": "nonspeech-control"}
        hypothesis = {"duration": 2, "language": "", "segments": [], "text": ""}
        report = score(reference, hypothesis, speakers=False)
        self.assertEqual(report["domain"], "nonspeech-control")
        self.assertEqual((report["word_errors"], report["character_errors"]), (0, 0))
        del reference["domain"]
        self.assertEqual(score(reference, hypothesis, speakers=False)["domain"], "meeting-unknown")

    def test_speaker_text_global_permutation(self):
        reference = [{"start": 0, "end": 1, "speaker": "A", "text": "one two"},
                     {"start": 1, "end": 2, "speaker": "B", "text": "three four"}]
        hypothesis = [dict(reference[0], speaker="speaker_2"), dict(reference[1], speaker="speaker_1")]
        result = speaker_text_scores(reference, hypothesis)
        self.assertEqual(result["wer"]["assigned_errors"], 0)
        self.assertEqual(result["cer"]["assigned_errors"], 0)
        # Reassigning one fragment of a speaker cannot receive a new permutation.
        hypothesis.append({"start": 2, "end": 3, "speaker": "speaker_1", "text": " one two"})
        self.assertGreater(speaker_text_scores(reference, hypothesis)["wer"]["assigned_errors"], 0)

    def test_unknown_text_cannot_match_a_reference_speaker(self):
        reference = [{"start": 0, "end": 1, "speaker": "A", "text": "不要增加12"}]
        hypothesis = [dict(reference[0], speaker=None)]
        result = speaker_text_scores(reference, hypothesis)["cer"]
        self.assertEqual(result["assigned_cp_error_rate"], 1)
        self.assertEqual(result["unattributed_units"], 6)
        self.assertEqual(result["error_rate_including_unattributed"], 2)

    def test_merged_and_split_speaker_text_is_penalized(self):
        reference = [{"start": 0, "end": 1, "speaker": "A", "text": "one"},
                     {"start": 1, "end": 2, "speaker": "B", "text": "two"}]
        merged = [dict(reference[0], speaker="h"), dict(reference[1], speaker="h", text=" two")]
        self.assertGreater(speaker_text_scores(reference, merged)["wer"]["assigned_errors"], 0)
        same = [dict(reference[0], speaker="A"), dict(reference[1], speaker="A")]
        self.assertGreater(speaker_text_scores(same, reference)["wer"]["assigned_errors"], 0)

    def test_chinese_character_and_overlapping_speaker_text(self):
        reference = [{"start": 0, "end": 2, "speaker": "A", "text": "没有12"},
                     {"start": 0, "end": 2, "speaker": "B", "text": "对"}]
        result = speaker_text_scores(reference, reference[:1])["cer"]
        self.assertEqual(result["reference_units"], 5)
        self.assertEqual(result["assigned_errors"], 1)

    def test_hypothesis_token_fragments_do_not_invent_word_boundaries(self):
        reference = [{"start": 0, "end": 1, "speaker": "A", "text": "cat"}]
        hypothesis = [dict(reference[0], end=.5, text="ca"), dict(reference[0], start=.5, text="t")]
        self.assertEqual(speaker_text_scores(reference, hypothesis)["wer"]["assigned_errors"], 0)
        unknown = [dict(s, speaker=None) for s in hypothesis]
        self.assertEqual(speaker_text_scores(reference, unknown)["wer"]["unattributed_units"], 1)

    def test_silence_attribution_keeps_unknown_insertions(self):
        hypothesis = [{"start": 0, "end": 1, "speaker": None, "text": "invented"}]
        result = speaker_text_scores([], hypothesis)["wer"]
        self.assertIsNone(result["assigned_cp_error_rate"])
        self.assertEqual(result["errors_including_unattributed"], 1)
        self.assertEqual(error_counts("", "invented")["errors"], 1)

    def test_correction_benefits_and_harms_are_separate(self):
        reference = {"duration": 2, "text": "不要 12", "words": [
            {"start": 0, "end": 1, "speaker": "A", "text": "不要"},
            {"start": 1, "end": 2, "speaker": "A", "text": "12"}]}
        corrections = [{"start": 0, "end": 1, "original_text": "需要", "corrected_text": "不要"},
                       {"start": 1, "end": 2, "original_text": "12", "corrected_text": "13"}]
        result = correction_scores(reference, corrections)
        self.assertEqual((result["benefit"], result["harm"], result["unscored"]), (1, 1, 0))
        reference["text_timing"] = "utterance"
        corrections[0]["end"] = .5
        self.assertEqual(correction_scores(reference, corrections)["unscored"], 1)
        corrections[0]["start"] = float("nan")
        with self.assertRaises(ValueError):
            correction_scores(reference, corrections)

    def test_model_fingerprint_detects_drift_and_follows_coreml_symlinks(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / "models"
            directory.mkdir()
            (directory / "model.bin").write_bytes(b"model")
            external = Path(root) / "encoder.mlmodelc"
            external.mkdir()
            (external / "weights.bin").write_bytes(b"weights")
            (directory / "encoder.mlmodelc").symlink_to(external, target_is_directory=True)
            original = model_fingerprint(directory)
            self.assertIn("encoder.mlmodelc/weights.bin", original)
            (external / "weights.bin").write_bytes(b"changed")
            self.assertNotEqual(original, model_fingerprint(directory))
            (directory / "download.bin.part").touch()
            with self.assertRaises(ValueError):
                model_fingerprint(directory)

    def test_audio_frontend_detects_same_version_binary_replacement(self):
        with tempfile.TemporaryDirectory() as root:
            binary = Path(root) / "ffmpeg-real"
            binary.write_bytes(b"first build")
            link = Path(root) / "ffmpeg"
            link.symlink_to(binary)
            version = subprocess.CompletedProcess([], 0, stdout="ffmpeg version test\nlibavfilter 10\n")
            with mock.patch("lab.validation.provenance.shutil.which", return_value=str(link)), mock.patch(
                    "lab.validation.provenance.subprocess.run", return_value=version):
                first = audio_frontend_fingerprint()
                binary.write_bytes(b"rebuilt same version")
                second = audio_frontend_fingerprint()
            self.assertEqual(first["path"], str(binary.resolve()))
            self.assertEqual(first["version"], second["version"])
            self.assertNotEqual(first["sha256"], second["sha256"])

    def test_audio_frontend_requires_available_identified_ffmpeg(self):
        with mock.patch("lab.validation.provenance.shutil.which", return_value=None):
            with self.assertRaisesRegex(ValueError, "required"):
                audio_frontend_fingerprint()
        with mock.patch("lab.validation.provenance.shutil.which", return_value=sys.executable), mock.patch(
                "lab.validation.provenance.subprocess.run", return_value=subprocess.CompletedProcess([], 0, stdout="")):
            with self.assertRaisesRegex(ValueError, "Unrecognized"):
                audio_frontend_fingerprint()

    def test_runner_rejects_audio_frontend_change_before_scoring(self):
        with tempfile.TemporaryDirectory() as root:
            cache = Path(root)
            case = cache / "cases/fixture"
            case.mkdir(parents=True)
            (case / "audio.wav").write_bytes(b"audio")
            reference = {"id": case.name, "corpus": "test", "duration": 1, "split": "dev",
                         "audio_sha256": sha256(case / "audio.wav")}
            (case / "reference.json").write_text(json.dumps(reference))
            args = Namespace(binary=Path(sys.executable), candidate="whisper", model_dir=cache,
                             label="frontend-drift", cases="*", deny_network=False,
                             no_speakers=True, prompt="", acceptance=False)
            with mock.patch.object(evaluate, "CACHE", cache), mock.patch(
                    "lab.benchmarks.evaluate.model_fingerprint", return_value={}), mock.patch(
                    "lab.benchmarks.evaluate.audio_frontend_fingerprint",
                    side_effect=[{"sha256": "a"}, {"sha256": "b"}]), mock.patch(
                    "lab.benchmarks.evaluate.run_measured",
                    return_value={}) as measured, mock.patch("lab.benchmarks.evaluate.score") as score_case:
                with self.assertRaisesRegex(ValueError, "FFmpeg changed"):
                    evaluate.run(args)
                score_case.assert_not_called()
                self.assertEqual(measured.call_args.kwargs["max_rss_bytes"], 8 * 1024**3)
                self.assertTrue(measured.call_args.kwargs["stop_on_memory_pressure"])
            self.assertFalse((cache / "reports" / args.label / "report.json").exists())

    def test_reference_identity_and_checksum_drift(self):
        with tempfile.TemporaryDirectory() as root:
            case = Path(root) / "case"
            case.mkdir()
            (case / "audio.wav").write_bytes(b"audio")
            reference = {"id": "case", "duration": 1, "audio_sha256": sha256(case / "audio.wav")}
            (case / "reference.json").write_text(json.dumps(reference))
            checksum = validate_case(case, reference)
            (case / "reference.json").write_text(json.dumps(reference) + "\n")
            with self.assertRaises(ValueError):
                validate_case(case, reference, checksum)
            (case / "audio.wav").write_bytes(b"different")
            with self.assertRaises(ValueError):
                validate_case(case, reference)

    def test_sampled_resources_and_failure_exit(self):
        with tempfile.TemporaryFile(mode="w+") as log:
            result = run_measured([sys.executable, "-c", "import time; time.sleep(.1)"], log, timeout=2)
            self.assertGreater(result["samples"], 0)
            self.assertGreater(result["peak_sampled_tree_rss_bytes"], 0)
            with self.assertRaises(subprocess.CalledProcessError):
                run_measured([sys.executable, "-c", "raise SystemExit(1)"], log, timeout=2)
            with self.assertRaises(subprocess.TimeoutExpired):
                run_measured([sys.executable, "-c", "import time; time.sleep(5)"], log, timeout=.1)
        self.assertEqual(kernel_peak_rss("   12345  maximum resident set size\n"), 12345)

    def test_memory_budget_terminates_process_and_keeps_diagnostic(self):
        with tempfile.TemporaryFile(mode="w+") as log, mock.patch.object(
                provenance, "_stop_process_tree", wraps=provenance._stop_process_tree) as kill:
            with self.assertRaisesRegex(MemoryError, "exceeds.*1 bytes"):
                run_measured([sys.executable, "-c", "import time; time.sleep(5)"], log, timeout=2, max_rss_bytes=1)
            kill.assert_called_once()
            process, root = kill.call_args.args
            self.assertIsNotNone(process.poll())
            self.assertFalse(root.is_running())
            self.assertFalse(psutil.pid_exists(process.pid))
            log.seek(0)
            self.assertIn("exceeds evaluation memory budget of 1 bytes", log.read())

    def test_timeout_stops_child_in_separate_process_group(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile(mode="w+") as log:
            marker = Path(directory) / "survived"
            child = "import pathlib,sys,time; time.sleep(1); pathlib.Path(sys.argv[1]).touch()"
            parent = ("import subprocess,sys,time; "
                      "subprocess.Popen([sys.executable, '-c', sys.argv[1], sys.argv[2]], start_new_session=True); "
                      "time.sleep(5)")
            with self.assertRaises(subprocess.TimeoutExpired):
                run_measured([sys.executable, "-c", parent, child, str(marker)], log, timeout=.3)
            time.sleep(1.1)
            self.assertFalse(marker.exists(), "Detached child survived evaluation timeout")

    def test_host_memory_pressure_stops_below_rss_limit(self):
        with tempfile.TemporaryFile(mode="w+") as log, mock.patch(
                "lab.validation.provenance.memory_pressure_level",
                return_value=2), mock.patch.object(
                provenance, "_stop_process_tree", wraps=provenance._stop_process_tree) as kill:
            with self.assertRaisesRegex(MemoryError, "host memory pressure level 2"):
                run_measured([sys.executable, "-c", "import time; time.sleep(5)"], log, timeout=2,
                             max_rss_bytes=8 * 1024**3, stop_on_memory_pressure=True)
            kill.assert_called_once()
            process, root = kill.call_args.args
            self.assertIsNotNone(process.poll())
            self.assertFalse(root.is_running())
            self.assertFalse(psutil.pid_exists(process.pid))
            log.seek(0)
            diagnostic = log.read()
            self.assertIn("host memory pressure level 2", diagnostic)
            self.assertRegex(diagnostic, r"process-tree RSS: \d+ bytes, sampled peak: \d+ bytes")
            self.assertRegex(diagnostic, r"elapsed: \d+\.\d+ seconds")

    def test_memory_pressure_measurement_is_explicit(self):
        with mock.patch("lab.validation.provenance.sys.platform", "darwin"), mock.patch(
            "lab.validation.provenance.subprocess.run") as run:
            for level in (1, 2, 4):
                run.return_value.stdout = f"{level}\n"
                self.assertEqual(memory_pressure_level(), level)
            run.return_value.stdout = "0\n"
            with self.assertRaisesRegex(ValueError, "Unrecognized"):
                memory_pressure_level()
            run.side_effect = subprocess.CalledProcessError(1, "sysctl")
            with self.assertRaises(subprocess.CalledProcessError):
                memory_pressure_level()
        with mock.patch("lab.validation.provenance.sys.platform", "linux"), mock.patch(
            "lab.validation.provenance.subprocess.run") as run:
            self.assertIsNone(memory_pressure_level())
            run.assert_not_called()
        with tempfile.TemporaryFile(mode="w+") as log, mock.patch(
                "lab.validation.provenance.memory_pressure_level", return_value=1):
            result = run_measured([sys.executable, "-c", "import time; time.sleep(.1)"], log, timeout=2, stop_on_memory_pressure=True)
            self.assertEqual(result["memory_pressure_peak_level"], 1)
            self.assertGreater(result["memory_pressure_samples"], 0)

    def test_resource_timing_disagreement(self):
        measured = {"elapsed_seconds": 97.48, "peak_sampled_tree_rss_bytes": 12345}
        log = "  1823.54 real 275.38 user 3.77 sys\n  12345 maximum resident set size\n"
        result = finalize_resources(measured, log)
        self.assertEqual(result["elapsed_seconds"], 1823.54)
        self.assertEqual(result["monotonic_elapsed_seconds"], 97.48)
        self.assertEqual(result["kernel_peak_process_rss_bytes"], 12345)
        self.assertFalse(result["timing_consistent"])
        self.assertEqual(measured["elapsed_seconds"], 97.48)
        self.assertTrue(finalize_resources(measured, "97.40 real 275.38 user 3.77 sys\n")[
            "timing_consistent"])
        self.assertIsNone(finalize_resources(measured, "")["timing_consistent"])
        with self.assertRaises(ValueError):
            finalize_resources(measured, log + log)

    def test_summary_retains_timing_anomalies(self):
        cases = [{"id": "a", "domain": "zh", "duration": 1, "elapsed_seconds": 20,
                  "resources": {"timing_consistent": False}},
                 {"id": "b", "domain": "zh", "duration": 1, "elapsed_seconds": 2}]
        result = summarize(cases)["zh"]
        self.assertEqual(result["elapsed_seconds"], 22)
        self.assertEqual(result["timing_inconsistent_cases"], ["a"])
        self.assertEqual(result["timing_unchecked_cases"], ["b"])

    def test_summary_weights_by_reference_units(self):
        cases = [{"id": "a", "domain": "zh", "duration": 1, "cer": .1,
                  "reference_characters": 10, "character_errors": 1},
                 {"id": "b", "domain": "zh", "duration": 1, "cer": .5,
                  "reference_characters": 2, "character_errors": 1}]
        result = summarize(cases)["zh"]["cer"]
        self.assertEqual(result["error_rate"], 2 / 12)
        self.assertEqual(result["worst_case"], "b")

    def test_textgrid_preserves_speaker_text_and_overlap(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "manual.TextGrid"
            grid = textgrid.Textgrid()
            grid.addTier(textgrid.IntervalTier("speaker-A", [(0, 1, "不要12"), (1, 2, "")], 0, 2))
            grid.addTier(textgrid.IntervalTier("speaker-B", [(.5, 1.5, "yes")], 0, 2))
            grid.save(str(path), format="long_textgrid", includeBlankSpaces=True)
            units = alimeeting_textgrid(path, 2)
            self.assertEqual([w["text"] for w in units], ["不要12", "yes"])
            self.assertEqual({w["speaker"] for w in units}, {"speaker-A", "speaker-B"})
            self.assertEqual(diarization_scores(units, units, 2)["der"], 0)
            with self.assertRaises(ValueError):
                alimeeting_textgrid(path, .5)

    def test_frozen_selection_rejects_recording_and_speaker_leakage(self):
        reference = {"recording": "r1", "corpus": "ami", "duration": 1, "split": "dev",
                     "turns": [{"start": 0, "end": 1, "speaker": "A"}]}
        acceptance = dict(reference, split="acceptance")
        with self.assertRaises(ValueError):
            validate_selection([reference, acceptance])
        acceptance["recording"] = "r2"
        with self.assertRaises(ValueError):
            validate_selection([reference, acceptance])
        acceptance["turns"] = [{"start": 0, "end": 1, "speaker": "B"}]
        self.assertEqual(validate_selection([reference, acceptance])["shared_speakers"], [])

    def test_candidate_keeps_audio_window_timing_without_speaker_claims(self):
        raw = {"duration": 2, "settings": {"acoustic_timestamps": False}, "windows": [
            {"start": 0, "end": 1, "result": {"text": "不要12", "lang": "Chinese"}},
            {"start": 1, "end": 2, "result": {"text": "yes", "lang": "English"}}]}
        hypothesis = native_hypothesis(raw)
        self.assertEqual(hypothesis["text"], "不要12 yes")
        self.assertEqual(hypothesis["language"], "mixed")
        self.assertTrue(all(s["speaker"] is None for s in hypothesis["segments"]))
        reference = {"id": "candidate", "split": "dev", "duration": 2, "turns": [], "text": "不要12 yes"}
        report = score(reference, hypothesis, speakers=False)
        self.assertEqual(report["cer"], 0)
        self.assertNotIn("attributed_timeline", report)
        self.assertNotIn("speaker_text", report)
        raw["windows"][1]["start"] = .5
        with self.assertRaises(ValueError):
            native_hypothesis(raw)

    @mock.patch.dict(os.environ, ASR_OFFLINE="1")
    def test_offline_rejects_missing_dataset_without_download(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.object(evaluate, "CACHE", Path(root)), \
                mock.patch.object(evaluate, "download_source") as fetch:
            with self.assertRaisesRegex(ValueError, "Missing or invalid source"):
                evaluate.source("ascend-test.parquet", True)
            fetch.assert_not_called()

    @mock.patch.dict(os.environ, ASR_OFFLINE="0", HF_HUB_OFFLINE="0")
    def test_failed_download_keeps_partial_for_a_fresh_resume(self):
        with tempfile.TemporaryDirectory() as root:
            cache = Path(root)
            partial = cache / "sources" / "source.bin.part"
            partial.parent.mkdir()
            partial.write_bytes(b"partial")
            with mock.patch.object(evaluate, "CACHE", cache), mock.patch.dict(
                    evaluate.SOURCES, {"source.bin": ("https://example.invalid/source", "not-used")}), mock.patch(
                    "lab.benchmarks.evaluate.subprocess.run",
                    side_effect=subprocess.CalledProcessError(28, "curl")) as run:
                with self.assertRaises(subprocess.CalledProcessError):
                    evaluate.source("source.bin", True)
                self.assertEqual(partial.read_bytes(), b"partial")
                command = run.call_args.args[0]
                self.assertIn("--continue-at", command)
                self.assertNotIn("--retry", command)

    def test_candidate_empty_language_and_truncation_guard(self):
        raw = {"duration": 1, "settings": {}, "windows": [
            {"start": 0, "end": 1, "result": {"text": "yes", "lang": ""}}]}
        self.assertEqual(native_hypothesis(raw)["language"], "auto")
        validate_qwen_log("normal decoding output")
        for warning in ("Truncating audio placeholders", "Result is truncated",
                        "decode collapsed into a repetition loop", "leaves no room for audio",
                        "prompt scaffold exceeds max_total_len"):
            with self.assertRaisesRegex(ValueError, "truncated"):
                validate_qwen_log(warning)

    def test_sensevoice_identity_and_language_tags(self):
        raw = {"duration": 1, "settings": {"use_itn": False}, "windows": [
            {"start": 0, "end": 1, "result": {"text": "不要十二", "lang": "<|zh|>"}}]}
        hypothesis = native_hypothesis(raw, "sensevoice")
        self.assertEqual(hypothesis["language"], "zh")
        self.assertEqual(hypothesis["text"], "不要十二")
        self.assertFalse(hypothesis["decoding_settings"]["use_itn"])
        self.assertIsNone(hypothesis["segments"][0]["speaker"])
        raw["model"] = "some-other-model"
        with self.assertRaisesRegex(ValueError, "identity"):
            native_hypothesis(raw, "sensevoice")

    def test_nano_keeps_original_text_without_speaker_or_alignment_claims(self):
        raw = {"duration": 1, "settings": {"max_new_tokens": 256, "use_itn": False}, "windows": [
            {"start": 0, "end": 1, "result": {"text": "不要十二 repeat repeat", "tokens": ["不要", "十二"]}}]}
        log = ("max_total_len=1024\nGenerateText: starting prefill with context_len=100,\n"
               "GenerateText: generated 2 tokens:")
        self.assertEqual(validate_nano_log("qwen3_asr(max_total_len=2048)\n" + log, raw), 1024)
        hypothesis = native_hypothesis(raw, "funasr-nano")
        self.assertEqual(hypothesis["text"], "不要十二 repeat repeat")
        self.assertEqual(hypothesis["language"], "auto")
        self.assertIsNone(hypothesis["segments"][0]["speaker"])
        self.assertEqual(hypothesis["segments"][0]["review_reasons"], ["timing_approximate"])
        raw["model"] = "unverified-export"
        with self.assertRaisesRegex(ValueError, "identity"):
            native_hypothesis(raw, "funasr-nano")

    def test_nano_rejects_exhausted_output_or_context_budget(self):
        for context, count in ((100, 256), (1022, 2)):
            raw = {"settings": {"max_new_tokens": 256}, "windows": [
                {"result": {"tokens": ["x"] * count}}]}
            log = (f"max_total_len=1024\nGenerateText: starting prefill with context_len={context},\n"
                   f"GenerateText: generated {count} tokens:")
            with self.assertRaisesRegex(ValueError, "truncated"):
                validate_nano_log(log, raw)

    def test_nano_rejects_missing_mismatched_or_unpaired_diagnostics(self):
        raw = {"settings": {"max_new_tokens": 256}, "windows": [{"result": {"tokens": ["x"]}}]}
        prefix = "max_total_len=1024\n"
        context = "GenerateText: starting prefill with context_len=100,\n"
        output = "GenerateText: generated 1 tokens:\n"
        for log, message in ((context + output, "capacity"), (prefix + context, "Missing"),
                             (prefix + output + context, "Unpaired"),
                             (prefix + context + output.replace("1 tokens", "2 tokens"), "differ")):
            with self.assertRaisesRegex(ValueError, message):
                validate_nano_log(log, raw)
        validate_nano_log(prefix, {"settings": {"max_new_tokens": 256}, "windows": []})

    def test_nano_rejects_native_truncation_and_failed_logits(self):
        for warning in ("Truncating audio placeholders", "Falling back to keep last",
                        "Invalid max_seq_len", "Unexpected logits rank", "Invalid logits shape",
                        "ApplyKvDeltaInplace: pos0+S exceeds"):
            with self.assertRaisesRegex(ValueError, "truncated"):
                validate_nano_log(warning, {})

    def test_candidate_rejects_invalid_unicode_without_silent_repair(self):
        for text in ("bad\ufffd", "bad\ud800"):
            raw = {"duration": 1, "settings": {}, "windows": [
                {"start": 0, "end": 1, "result": {"text": text}}]}
            with self.assertRaises(ValueError):
                native_hypothesis(raw)
        raw = {"settings": {"max_new_tokens": 256}, "windows": [{"result": {"tokens": ["\ufffd"]}}]}
        log = ("max_total_len=1024\nGenerateText: starting prefill with context_len=100,\n"
               "GenerateText: generated 1 tokens:")
        with self.assertRaisesRegex(ValueError, "replacement"):
            validate_nano_log(log, raw)

    def test_firered_precision_identity_cannot_be_mislabeled(self):
        identities = {"firered-aed": "sherpa-onnx-fire-red-asr2-zh_en-int8-2026-02-26",
                      "firered-aed-fp32": "sherpa-onnx-fire-red-asr2-zh_en-2026-02-26"}
        for candidate, model in identities.items():
            raw = {"duration": 1, "settings": {}, "model": model, "windows": [
                {"start": 0, "end": 1, "result": {"text": "不要十二 repeat repeat"}}]}
            self.assertEqual(native_hypothesis(raw, candidate)["model"], model)
            other = next(name for name in identities if name != candidate)
            with self.assertRaisesRegex(ValueError, "identity"):
                native_hypothesis(raw, other)

    def test_mlx_qwen_identity_and_language_output_are_normalized(self):
        model = "mlx-community/Qwen3-ASR-0.6B-4bit@70ccd0ba0c24b0c78efc313ce81c1c78c64a3dd7"
        raw = {"duration": 1, "settings": {}, "model": model, "windows": [
            {"start": 0, "end": 1,
             "result": {"text": "不要延期", "lang": ["Chinese"]}}]}
        hypothesis = native_hypothesis(raw, "qwen3-mlx")
        self.assertEqual(hypothesis["model"], model)
        self.assertEqual(hypothesis["language"], "zh")
        self.assertEqual(hypothesis["text"], "不要延期")
        raw["model"] = "unverified-model"
        with self.assertRaisesRegex(ValueError, "identity"):
            native_hypothesis(raw, "qwen3-mlx")

    def test_qwen_output_cannot_overwrite_source_or_draft(self):
        from lab.experiments.recognition.mlx_qwen_candidate import publish, transcript
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "recording.wav"
            path.write_bytes(b"original")
            with self.assertRaises(FileExistsError):
                publish(path, "replace")
            self.assertEqual(path.read_bytes(), b"original")
            draft = Path(root) / "draft.txt"
            publish(draft, transcript([{"result": {"text": t}} for t in ["hello", "", "你好"]]))
            self.assertEqual(draft.read_text(), "hello 你好")
            self.assertEqual(set(Path(root).iterdir()), {path, draft})

    def test_mlx_cap_is_per_attempt_and_never_publishes_partial_text(self):
        from lab.experiments.recognition.mlx_qwen_candidate import decode_windows
        attempts = []

        class Model:
            def generate(self, audio, max_tokens, **kwargs):
                attempts.append((len(audio), max_tokens))
                return Namespace(segments=[{}], generation_tokens=min(12 * len(audio), max_tokens),
                                 text="x" if len(audio) > 50 else audio, language=["English"])

        audio = "a" * 60 + "b" * 10
        windows = decode_windows(Model(), audio, 1, 60, 640, lambda _: None)
        self.assertEqual(attempts, [(60, 640), (30, 640), (40, 640)])
        self.assertEqual("".join(w["result"]["text"] for w in windows), audio)
        self.assertEqual([w["retried"] for w in windows], [True, False])

    def test_mlx_cap_rejects_other_backends(self):
        with self.assertRaisesRegex(ValueError, "Token limit"):
            evaluate.run(Namespace(candidate="whisper", mlx_max_tokens=640))

    def test_mlx_retries_exhausted_window_without_losing_audio(self):
        from lab.experiments.recognition.mlx_qwen_candidate import decode_windows

        class Model:
            def generate(self, audio, max_tokens, **kwargs):
                failed = len(audio) > 10
                return Namespace(segments=[{}], generation_tokens=max_tokens if failed else 2,
                                 text="invalid" if failed else "".join(audio), language=["English"])

        windows = decode_windows(Model(), "abcdefghijklmnopqrst", 1, 20, 8192, lambda _: None)
        self.assertEqual([w["retried"] for w in windows], [True, False])
        self.assertEqual([w["samples"] for w in windows], [10, 10])
        self.assertEqual("".join(w["result"]["text"] for w in windows), "abcdefghijklmnopqrst")

    def test_mlx_q8_identity_is_distinct_from_q4(self):
        from lab.experiments.recognition.mlx_qwen_candidate import Q8_ID
        raw = {"duration": 1, "settings": {}, "model": Q8_ID, "windows": []}
        self.assertEqual(native_hypothesis(raw, "qwen3-mlx-8bit")["model"], Q8_ID)
        with self.assertRaisesRegex(ValueError, "identity"):
            native_hypothesis(raw, "qwen3-mlx")

    def test_qwen_model_size_must_match_declared_candidate(self):
        from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID, Q8_ID
        raw = {"duration": 1, "settings": {}, "model": LARGE_ID, "windows": []}
        self.assertEqual(native_hypothesis(raw, "qwen3-mlx-1.7b-8bit")["model"], LARGE_ID)
        for model in (Q8_ID, None):
            with self.assertRaisesRegex(ValueError, "identity"):
                native_hypothesis(dict(raw, model=model), "qwen3-mlx-1.7b-8bit")
        del raw["model"]
        with self.assertRaisesRegex(ValueError, "identity"):
            native_hypothesis(raw, "qwen3-mlx-1.7b-8bit")

    def test_mlx_digital_silence_keeps_timeline_and_quiet_speech(self):
        import numpy as np
        from lab.experiments.recognition.mlx_qwen_candidate import decode_windows, transcript
        from lab.experiments.meetings.overlap_errors import check_coverage

        for language in ("Chinese", "English", None):
            model = mock.Mock()
            model.generate.return_value = Namespace(
                segments=[{}], generation_tokens=2, text="嗯。", language=[language])
            audio = np.zeros(32001, dtype=np.float32)
            audio[31999] = -1 / 32768
            emitted, progress = [], []
            windows = decode_windows(model, audio, 16000, 1, 128, lambda _: None, language=language,
                                     on_window=emitted.append, progress=lambda *p: progress.append(p))
            model.generate.assert_called_once()
            np.testing.assert_array_equal(model.generate.call_args.args[0], audio[16000:32000])
            self.assertEqual(check_coverage(windows, len(audio))["windows"], 3)
            self.assertEqual(emitted, windows)
            self.assertEqual(progress, [("transcribing", i, len(audio)) for i in (16000, 32000, 32001)])
            self.assertEqual(transcript(windows), "嗯。")
            for w in (windows[0], windows[-1]):
                self.assertEqual(w["generation_tokens"], 0)
                self.assertEqual(w["result"], {"text": "", "lang": []})

    def test_mlx_retry_can_split_off_a_silent_prefix(self):
        from lab.experiments.recognition.mlx_qwen_candidate import decode_windows, transcript
        model = mock.Mock()
        model.generate.side_effect = [
            Namespace(segments=[{}], generation_tokens=128, text="discard"),
            Namespace(segments=[{}], generation_tokens=2, text="yes", language=["English"])]
        windows = decode_windows(model, [0, 0, 0, 1], 1, 4, 128, lambda _: None)
        self.assertEqual([c.args[0] for c in model.generate.call_args_list], [[0, 0, 0, 1], [0, 1]])
        self.assertEqual([(w["retried"], w["samples"]) for w in windows], [(True, 2), (False, 2)])
        self.assertEqual(transcript(windows), "yes")

    def test_mlx_quiet_cut_preserves_all_audio_and_handles_silent_tail(self):
        import numpy as np
        from lab.experiments.recognition.mlx_qwen_candidate import decode_windows
        audio = np.ones(2100, dtype=np.float32)
        audio[1700:1900] = 0
        audio[2000:] = 0
        pieces = []

        class Model:
            def generate(self, audio, **kwargs):
                pieces.append(audio)
                return Namespace(segments=[{}], generation_tokens=2, text="" if len(pieces) == 2 else "hello",
                                 language=[None] if len(pieces) == 2 else ["English"])

        windows = decode_windows(Model(), audio, 100, 20, 10, lambda _: None, pause_aware=True)
        np.testing.assert_array_equal(np.concatenate(pieces), audio)
        self.assertLess(windows[0]["end"], 20)
        self.assertEqual(windows[0]["end"], windows[1]["start"])
        self.assertEqual(windows[1]["result"]["lang"], [])
        with self.assertRaisesRegex(ValueError, "mono"):
            decode_windows(Model(), np.array([np.nan]), 100, 20, 10, lambda _: None, pause_aware=True)

    def test_mlx_longest_pause_preserves_pcm_and_prefers_latest_tie(self):
        import numpy as np
        from lab.experiments.recognition.mlx_qwen_candidate import decode_windows
        pieces = []

        class Model:
            def generate(self, audio, **kwargs):
                pieces.append(audio)
                return Namespace(segments=[{}], generation_tokens=1, text="好", language=["Chinese"])

        audio = np.ones(2200, dtype=np.float32)
        audio[1200:1300] = 0
        audio[1400:1500] = 0
        audio[1800:1850] = 0
        windows = decode_windows(Model(), audio, 100, 20, 10, lambda _: None, longest_pause=True)
        self.assertEqual(windows[0]["end"], 14.5)
        self.assertEqual(windows[1]["start"], 14.5)
        np.testing.assert_array_equal(np.concatenate(pieces), audio)
        flat = np.ones_like(audio)
        windows = decode_windows(Model(), flat, 100, 20, 10, lambda _: None, longest_pause=True)
        self.assertEqual(windows[0]["end"], 20)

    def test_mlx_unlabeled_speech_is_not_lost_or_given_a_language(self):
        from lab.experiments.recognition.mlx_qwen_candidate import decode_windows

        calls = []

        class Model:
            def generate(self, audio, **kwargs):
                calls.append(kwargs["language"])
                return Namespace(segments=[{}], generation_tokens=2, text=audio, language=[None])

        def decode(text, language=None):
            return decode_windows(Model(), text, 100, 20, 10, lambda _: None, language=language)

        self.assertEqual(decode("仍有正文")[0]["result"], {"text": "仍有正文", "lang": []})
        decode("English and 中文", "Chinese")
        self.assertEqual(calls, [None, "Chinese"])
        with self.assertRaisesRegex(ValueError, "metadata"):
            decode("language None<asr_text>无法解析")

    def test_native_candidate_rejects_invalid_language_values(self):
        raw = {"duration": 1, "settings": {}, "windows": [
            {"start": 0, "end": 1, "result": {"text": "hello", "lang": [None]}}]}
        with self.assertRaisesRegex(ValueError, "language"):
            native_hypothesis(raw)

    def test_mlx_candidate_rejects_unverifiable_generation(self):
        from lab.experiments.recognition.mlx_qwen_candidate import validate_generation
        validate_generation(Namespace(segments=[{}], generation_tokens=8191), 8192)
        for result in (Namespace(segments=[{}], generation_tokens=8192),
                       Namespace(segments=[{}, {}], generation_tokens=2)):
            with self.assertRaisesRegex(ValueError, "generation"):
                validate_generation(result, 8192)

    def test_mlx_candidate_decodes_bounded_audio_with_per_window_guard(self):
        from lab.experiments.recognition.mlx_qwen_candidate import decode_windows
        class FakeModel:
            def generate(self, audio, **kwargs):
                self.lengths.append(len(audio))
                return Namespace(segments=[{}], generation_tokens=len(audio),
                                 text=f"part{len(self.lengths)}", language=["English"])
        model = FakeModel()
        model.lengths = []
        windows = decode_windows(model, list(range(9)), sample_rate=2, window_seconds=2,
                                 max_tokens=10, evaluate=lambda _: None)
        self.assertEqual(model.lengths, [4, 4, 1])
        self.assertEqual([(w["start"], w["end"]) for w in windows],
                         [(0, 2), (2, 4), (4, 4.5)])
        self.assertEqual([w["generation_tokens"] for w in windows], [4, 4, 1])
        with self.assertRaisesRegex(ValueError, "generation"):
            decode_windows(model, list(range(4)), sample_rate=2, window_seconds=2,
                           max_tokens=4, evaluate=lambda _: None)

    def test_firered_rejects_duration_and_context_exhaustion(self):
        raw = {"settings": {"max_token_per_second": 8}, "windows": [
            {"start": 0, "end": 1, "samples": 16000,
             "result": {"tokens": ["x"] * 6}}]}
        self.assertEqual(validate_firered_aed_log("max_len=1024\n", raw), 1024)
        with self.assertRaisesRegex(ValueError, "truncated"):
            validate_firered_aed_log("max_len=12\n", raw)
        raw["windows"][0]["result"]["tokens"].append("x")
        with self.assertRaisesRegex(ValueError, "truncated"):
            validate_firered_aed_log("max_len=1024\n", raw)

    def test_firered_rejects_unverified_frame_and_token_inputs(self):
        raw = {"settings": {"max_token_per_second": 8}, "windows": [
            {"start": 1, "end": 2, "samples": 16000,
             "result": {"tokens": ["不要", "twelve"]}}]}
        for log in ("", "max_len=0\n", "max_len=12\nmax_len=1024\n"):
            with self.assertRaisesRegex(ValueError, "capacity"):
                validate_firered_aed_log(log, raw)
        for samples in (None, True, 399, 32000):
            raw["windows"][0]["samples"] = samples
            with self.assertRaises(ValueError):
                validate_firered_aed_log("max_len=1024\n", raw)
        raw["windows"][0]["samples"] = 16000
        raw["windows"][0]["result"]["tokens"] = ["\ufffd"]
        with self.assertRaisesRegex(ValueError, "replacement"):
            validate_firered_aed_log("max_len=1024\n", raw)

    def test_meeting_clips_use_matching_media_and_only_ami_annotations(self):
        for corpus in ("ami", "ali"):
            with self.subTest(corpus=corpus), mock.patch.object(
                    evaluate, "source", side_effect=lambda name, download: Path(name)) as fetch, mock.patch(
                    "lab.datasets.fixtures.prepare_meeting_clips") as prepare:
                evaluate.prepare(Namespace(corpus=corpus, download=False))
                media = Path(f"{corpus}-test-00.parquet")
                archive = Path("ami-annotations.zip") if corpus == "ami" else None
                expected = [mock.call(media.name, False)]
                if archive:
                    expected.append(mock.call(archive.name, False))
                self.assertEqual(fetch.call_args_list, expected)
                prepare.assert_called_once_with(evaluate.CACHE, corpus, media, archive, evaluate.SOURCES)

    def test_official_ali_prepare_cli_routes_pinned_source(self):
        args = Namespace(corpus="ali-manual", download=False)
        archive = Path("official.tar.gz")
        with mock.patch("lab.benchmarks.evaluate.source", return_value=archive) as source, mock.patch(
                "lab.datasets.fixtures.prepare_alimeeting_manual") as prepare:
            evaluate.prepare(args)
        source.assert_called_once_with("Eval_Ali.tar.gz", False)
        prepare.assert_called_once_with(evaluate.CACHE, archive, *evaluate.SOURCES["Eval_Ali.tar.gz"])

    def test_ascend_replay_uses_human_mixed_clips_and_disjoint_speakers(self):
        with tempfile.TemporaryDirectory() as root:
            cache = Path(root)
            sources = {}
            for split, speakers in ASCEND_SPEAKERS.items():
                rows = []
                for speaker in sorted(speakers):
                    audio = io.BytesIO()
                    level = .25 if speaker == 7 else speaker / 128
                    sf.write(audio, [level] * 16000, 16000, format="WAV", subtype="PCM_16")
                    for language, text in (("zh", "不能删掉"), ("mixed", "不要12 repeat repeat")):
                        rows.append({"id": str(len(rows)), "path": f"ses1_spk{speaker}_{language}.wav",
                                     "original_speaker_id": speaker, "session_id": 1,
                                     "duration": 1., "language": language, "transcription": text,
                                     "audio": {"bytes": audio.getvalue(), "path": "clip.wav"}})
                parquet = cache / (split + ".parquet")
                pq.write_table(pa.Table.from_pylist(rows), parquet)
                sources[split] = (parquet, "https://example.invalid/" + split, sha256(parquet))
            prepare_ascend_mixed(cache, sources)
            selection = json.loads((cache / "ascend-selection.json").read_text())
            self.assertEqual(selection["mixed_clips"], 5)
            self.assertEqual(selection["shared_speakers"], [])
            case = cache / "cases/ascend-spk7-ses1-mixed-dev"
            reference = json.loads((case / "reference.json").read_text())
            self.assertTrue(reference["synthetic_replay"])
            self.assertFalse(reference["speaker_scoring_applicable"])
            self.assertEqual(reference["text"], "不要12 repeat repeat")
            self.assertEqual(reference["words"][0]["start"], 1)
            self.assertEqual(reference["words"][0]["end"], 2)
            self.assertEqual(reference["duration"], 3)
            samples, rate = sf.read(case / "audio.wav")
            self.assertEqual(rate, 16000)
            self.assertEqual(samples[:16000].max(), 0)
            self.assertEqual(samples[16000:32000].min(), .25)
            self.assertEqual(samples[32000:].max(), 0)
            validate_case(case, reference, selection["reference_checksums"][case.name])
            sources["validation"] = (*sources["validation"][:2], "invalid-checksum")
            with self.assertRaisesRegex(ValueError, "checksum"):
                prepare_ascend_mixed(cache, sources)

    def test_replay_cannot_be_reported_as_a_speaker_benchmark(self):
        with tempfile.TemporaryDirectory() as root:
            cache = Path(root)
            case = cache / "cases/ascend-example-dev"
            case.mkdir(parents=True)
            (case / "reference.json").write_text(json.dumps({"id": case.name, "split": "dev",
                                                             "speaker_scoring_applicable": False}))
            args = Namespace(candidate="whisper", no_speakers=False, binary=Path(sys.executable),
                             model_dir=cache, deny_network=False, label="replay", cases="ascend-*", acceptance=False)
            with mock.patch.object(evaluate, "CACHE", cache), mock.patch(
                    "lab.benchmarks.evaluate.model_fingerprint", return_value={}):
                with self.assertRaisesRegex(ValueError, "cannot establish diarization"):
                    evaluate.run(args)

    def test_official_ali_preparation_uses_only_far_field_and_freezes_split(self):
        with tempfile.TemporaryDirectory() as root:
            cache = Path(root)
            archive = cache / "official.tar.gz"
            with tarfile.open(archive, "w:gz") as package:
                for i, recording in enumerate(ALI_MANUAL_CHOICES):
                    audio = io.BytesIO()
                    sf.write(audio, [[i/128, .25]] * 16000, 16000, format="WAV", subtype="PCM_16")
                    grid_path = cache / "manual.TextGrid"
                    grid = textgrid.Textgrid()
                    grid.addTier(textgrid.IntervalTier(f"N_SPK{i}", [(0, 1, "不要12")], 0, 1))
                    grid.save(str(grid_path), format="long_textgrid", includeBlankSpaces=True)
                    for name, data in [
                            (f"Eval_Ali/Eval_Ali_far/audio_dir/{recording}.wav", audio.getvalue()),
                            (f"Eval_Ali/Eval_Ali_far/textgrid_dir/{recording.rsplit('_', 1)[0]}.TextGrid",
                             grid_path.read_bytes()),
                            (f"Eval_Ali/Eval_Ali_near/audio_dir/{recording}.wav", b"not audio")]:
                        member = tarfile.TarInfo(name)
                        member.size = len(data)
                        package.addfile(member, io.BytesIO(data))
            prepare_alimeeting_manual(cache, archive, "https://example.invalid/official", sha256(archive))
            selection = json.loads((cache / "ali-manual-selection.json").read_text())
            self.assertEqual(selection["audio_seconds"], 8)
            self.assertEqual(len(selection["acceptance_recordings"]), 2)
            recording = next(iter(ALI_MANUAL_CHOICES))
            case = cache / "cases" / f"ali-{recording}-full-dev"
            reference = json.loads((case / "reference.json").read_text())
            self.assertEqual(reference["text_timing"], "utterance")
            self.assertEqual(reference["source_channels"], 2)
            samples, _ = sf.read(case / "audio.wav")
            self.assertEqual(samples.max(), 0)
            self.assertEqual(reference["text"], "不要12")

    def test_resume_only_accepts_verified_prefix(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            output, log = directory / "a.json", directory / "a.log"
            output.write_text("{}")
            log.write_text("measured")
            rows = [{"id": "a", "manifest_sha256": "m", "output_sha256": sha256(output),
                     "log_sha256": sha256(log)}]
            rows[0]["row_sha256"] = evaluate.row_checksum(rows[0])
            (directory / "report.json").write_text(json.dumps(rows))
            cases = [Path("a"), Path("b")]
            self.assertEqual(evaluate.completed_rows(directory, cases, "m"), rows)
            with self.assertRaisesRegex(ValueError, "order"):
                evaluate.completed_rows(directory, cases[::-1], "m")
            with self.assertRaisesRegex(ValueError, "identity"):
                evaluate.completed_rows(directory, cases, "new")
            (directory / "report.json").write_text(json.dumps([dict(rows[0], cer=0)]))
            with self.assertRaisesRegex(ValueError, "identity"):
                evaluate.completed_rows(directory, cases, "m")
            (directory / "report.json").write_text(json.dumps(rows))
            output.write_text("changed")
            with self.assertRaisesRegex(ValueError, "identity"):
                evaluate.completed_rows(directory, cases, "m")

    def test_stale_development_ledger_stops_before_reading_validation(self):
        with tempfile.TemporaryDirectory() as root:
            cache = Path(root)
            (cache / "cases/office-validation").mkdir(parents=True)
            (cache / "model.bin").write_bytes(b"test")
            ledger = cache / "old.json"
            ledger.write_text(json.dumps([dict(id="old", split="dev", corpus="office", recording="one")]))
            args = Namespace(candidate="whisper", no_speakers=False, binary=Path(sys.executable),
                             model_dir=cache, deny_network=False, label="validation-run", cases="*",
                             acceptance=False, validation=True, prior_sources=ledger)
            with mock.patch.object(evaluate, "CACHE", cache), mock.patch(
                "lab.benchmarks.evaluate.run_measured") as measured:
                with self.assertRaisesRegex(ValueError, "frozen development"):
                    evaluate.run(args)
                measured.assert_not_called()

    def test_runner_rejects_accidental_acceptance_and_changed_frozen_reference(self):
        with tempfile.TemporaryDirectory() as root:
            cache = Path(root)
            binary = cache / "binary"
            binary.write_bytes(b"binary")
            models = cache / "models"
            models.mkdir()
            (models / "model.bin").write_bytes(b"model")
            case = cache / "cases" / "ami-test-full-acceptance"
            case.mkdir(parents=True)
            (case / "audio.wav").write_bytes(b"audio")
            reference = {"id": case.name, "corpus": "ami", "duration": 1, "split": "acceptance",
                         "audio_sha256": sha256(case / "audio.wav")}
            (case / "reference.json").write_text(json.dumps(reference))
            (cache / "ami-expanded-selection.json").write_text(json.dumps({
                "reference_checksums": {case.name: "original-frozen-checksum"}}))
            args = Namespace(binary=binary, candidate="whisper", model_dir=models, label="guard-test",
                             cases="*", deny_network=False, no_speakers=False, prompt="", acceptance=False)
            with mock.patch.object(evaluate, "CACHE", cache):
                with self.assertRaisesRegex(ValueError, "Keep acceptance separate"):
                    evaluate.run(args)
                args.acceptance = True
                with self.assertRaisesRegex(ValueError, "prior-sources"):
                    evaluate.run(args)
                args.prior_sources = cache / "prior.json"
                args.prior_sources.write_text(json.dumps([
                    dict(id="a", split="dev", corpus="office", recording="one"),
                    dict(id="b", split="validation", corpus="office", recording="two")]))
                with mock.patch("lab.validation.split_guard.frozen_development", return_value={}), \
                        self.assertRaisesRegex(ValueError, "reference changed"):
                    evaluate.run(args)


if __name__ == "__main__":
    unittest.main()
