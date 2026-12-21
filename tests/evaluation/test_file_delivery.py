import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import wave

from evaluation.benchmarks.file_delivery import measure_file_delivery, qwen_delivery_hypothesis, validate_transcript
from research.recognition.mlx_qwen_candidate import LARGE_ID
from evaluation.validation.provenance import sha256
from evaluation.validation.split_guard import record, source_digest


class QwenDeliveryTest(unittest.TestCase):
    def setUp(self):
        settings = dict(backend="mlx", language="Chinese", window_policy="fixed_nonoverlapping",
                        window_seconds=60, temperature=0)
        self.draft = dict(duration=61, source={"sha256": "a" * 64}, text="你好",
                          model=LARGE_ID, settings=settings, decoding_settings=settings.copy(),
                          speakers_available=False,
                          paragraphs=[dict(id=0, start_ms=0, end_ms=1000, text="你好")],
                          windows=[dict(start=0, end=60, samples=960000, result={"text": "你好"}),
                                   dict(start=60, end=61, samples=16000, result={"text": ""})])

    def test_empty_tail_still_counts_toward_delivery(self):
        draft = qwen_delivery_hypothesis(self.draft, "zh")
        self.assertEqual(draft["text"], "你好")
        self.assertEqual(draft["paragraphs"], self.draft["paragraphs"])
        self.draft["windows"].pop()
        with self.assertRaisesRegex(ValueError, "cover the decoded audio"):
            qwen_delivery_hypothesis(self.draft, "zh")

    def test_rejects_gap_and_false_clock(self):
        for bad in [dict(start=60.1), dict(end=60.9), dict(samples=15999), dict(samples=0)]:
            windows = self.draft["windows"]
            raw = dict(self.draft, windows=[windows[0], dict(windows[1], **bad)])
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "window"):
                qwen_delivery_hypothesis(raw, "zh")

    def test_rejects_model_language_and_draft_mismatch(self):
        for raw, language in [(dict(self.draft, model="another"), "zh"), (self.draft, "auto"),
                              (dict(self.draft, text="修改过"), "zh"),
                              (dict(self.draft, decoding_settings={"language": "Chinese"}), "zh")]:
            with self.assertRaises(ValueError):
                qwen_delivery_hypothesis(raw, language)

    def test_meeting_requires_attribution_or_explicit_analysis_failure(self):
        with self.assertRaisesRegex(ValueError, "attribution"):
            qwen_delivery_hypothesis(self.draft, "zh", meeting=True)
        self.draft.update(warnings=["speaker_analysis_unavailable"])
        result = qwen_delivery_hypothesis(self.draft, "zh", meeting=True)
        self.assertEqual(result["text"], self.draft["text"])
        self.draft.update(speakers_available=True, speaker_model="fixture", warnings=[])
        with self.assertRaisesRegex(ValueError, "attribution"):
            qwen_delivery_hypothesis(self.draft, "zh", meeting=True)
        self.draft["paragraphs"][0]["speaker"] = "speaker_1"
        with self.assertRaisesRegex(ValueError, "settings"):
            qwen_delivery_hypothesis(self.draft, "zh")
        qwen_delivery_hypothesis(self.draft, "zh", meeting=True)
        for bad in ("", "unknown", "speaker_0", True):
            self.draft["paragraphs"][0]["speaker"] = bad
            with self.assertRaisesRegex(ValueError, "attribution"):
                qwen_delivery_hypothesis(self.draft, "zh", meeting=True)

    def test_video_offset_is_verified_and_not_counted_as_audio(self):
        raw = self.draft
        raw.update(duration=62.978, decoded_duration=61.0003125)
        raw["source"]["audio_start_ms"] = 1978
        raw["paragraphs"][0].update(start_ms=1978, end_ms=2978)
        raw["windows"][0].update(start=1.978, end=61.978)
        raw["windows"][1].update(start=61.978, end=62.978, samples=16005)
        validate_transcript(raw, "a" * 64, 61, 1978)
        qwen_delivery_hypothesis(raw, "zh")
        with self.assertRaisesRegex(ValueError, "audio start"):
            validate_transcript(raw, "a" * 64, 61, 1977)
        raw["paragraphs"][0]["start_ms"] = 0
        with self.assertRaisesRegex(ValueError, "paragraph interval"):
            validate_transcript(raw, "a" * 64, 61, 1978)


FAKE_TASK = r'''
import hashlib
import json
import os
from pathlib import Path
import sys

operation = sys.argv[2]
task = {"id": "a" * 32, "state": "succeeded"}
directory = Path(os.environ["ASR_TASK_DIRECTORY"])
if operation == "run":
    directory.mkdir()
    audio = Path(sys.argv[3])
    document = {
        "duration": 7200 if audio.name == "two-hours.wav" else 3600,
        "source": {"sha256": ("0" * 64 if audio.name == "wrong-source.wav"
                             else hashlib.sha256(audio.read_bytes()).hexdigest())},
        "paragraphs": [{"id": 0, "start_ms": 0, "end_ms": 1000, "text": "交付稿"}],
        "model": "fixture-model",
        "decoding_settings": {"requested_language": "auto"},
    }
    if audio.name == "wrong-duration.wav":
        document["duration"] = 300
    if audio.name == "duration-boundary.wav":
        document["duration"] = 3600.75
    if audio.name == "audio.wav":
        assert (directory.parent / "sources.json").is_file()
        document.update(duration=1, text="交付稿", language="zh", segments=[
            dict(start=0, end=1, speaker=None, text="交付稿")])
    if audio.name == "bad-reference.wav":
        document["paragraphs"][0]["end_ms"] = 3600001
    encoded = json.dumps(document, ensure_ascii=False).encode()
    if audio.name == "invalid.wav":
        encoded = encoded.replace("交付稿".encode(), b"broken\xe6")
    if audio.name == "nonfinite.wav":
        encoded = encoded.replace(b'"text":', b'"confidence": NaN, "text":')
    (directory / "transcript.json").write_bytes(encoded)
    print(json.dumps(dict(task, state="queued")))
    print(json.dumps(task))
elif operation == "result":
    assert sys.argv[3] == task["id"]
    sys.stdout.buffer.write((directory / "transcript.json").read_bytes())
'''


@unittest.skipUnless(sys.platform == "darwin", "macOS file task benchmark")
class FileDeliveryTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.directory = Path(scratch.name)
        self.binary = self.directory / "fixture"
        self.binary.write_text(f"#!{sys.executable}\n{FAKE_TASK}")
        self.binary.chmod(0o700)
        self.output = self.directory / "run"

    def measure(self, filename):
        audio = self.directory / filename
        seconds = {"two-hours.wav": 7200, "duration-boundary.wav": 3600.4}.get(filename, 3600)
        with wave.open(str(audio), "wb") as stream:
            stream.setparams((1, 1, 1000, 0, "NONE", "not compressed"))
            stream.writeframes(bytes(round(1000 * seconds)))
        return measure_file_delivery(self.binary, audio, self.output)

    def independent_inputs(self):
        audio = self.directory / "audio.wav"
        with wave.open(str(audio), "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            stream.writeframes(b"\x01\x00" * 16000)
        ref = self.directory / "reference.json"
        turn = dict(start=0, end=1, speaker="A")
        ref.write_text(json.dumps(dict(id=self.directory.name, split="validation", corpus="office",
                                       recording="one", duration=1, text="交付稿", turns=[turn],
                                       words=[dict(turn, text="交付稿")], audio_sha256=sha256(audio),
                                       speaker_scoring_applicable=False)))
        dev = dict(id="dev", split="dev", corpus="office", recording="development")
        prior = self.directory / "prior.json"
        prior.write_text(json.dumps([dev]))
        frozen = mock.patch("evaluation.validation.split_guard.frozen_development", return_value={"dev": source_digest(dev)})
        frozen.start()
        self.addCleanup(frozen.stop)
        return audio, dict(stage="validation", reference=ref, prior_sources=prior)

    def test_independent_delivery_freezes_reference_and_sources_before_running(self):
        from evaluation.benchmarks.evaluate import score_delivery
        audio, options = self.independent_inputs()
        report = measure_file_delivery(self.binary, audio, self.output, **options)
        ref = options["reference"]
        ledger = self.output / "sources.json"
        self.assertEqual(report["sources_sha256"], sha256(ledger))
        self.assertEqual(json.loads(ledger.read_bytes())[-1],
                         dict(record(self.directory), reference_sha256=sha256(ref)))
        result = score_delivery(ref, self.output)
        self.assertEqual(result["cer"], 0)
        self.assertEqual(result["sources_sha256"], sha256(ledger))
        original = ref.read_bytes()
        ref.write_bytes(original + b" ")
        with self.assertRaisesRegex(ValueError, "Reference changed"):
            score_delivery(ref, self.output)
        ref.write_bytes(original)
        ledger.write_text("[]")
        with self.assertRaisesRegex(ValueError, "ledger changed"):
            score_delivery(ref, self.output)

    def test_independent_delivery_rejects_relabeling_before_task_start(self):
        audio, options = self.independent_inputs()
        prior = options["prior_sources"]
        dev = json.loads(prior.read_bytes())[0]
        current = record(self.directory)
        for field in ("recording", "turns", "pcm_sha256", "audio_sha256"):
            row = dict(dev, **{field: current[field]})
            prior.write_text(json.dumps([row]))
            with mock.patch("evaluation.validation.split_guard.frozen_development", return_value={"dev": source_digest(row)}), \
                    self.subTest(field=field), self.assertRaisesRegex(ValueError, "Cross-split"):
                measure_file_delivery(self.binary, audio, self.output, **options)
            self.assertFalse(self.output.exists())
        prior.write_text(json.dumps([dev]))
        with self.assertRaisesRegex(ValueError, "Incomplete prior"):
            measure_file_delivery(self.binary, audio, self.output, **dict(options, stage="acceptance"))
        for missing in options:
            with self.assertRaisesRegex(ValueError, "together"):
                measure_file_delivery(self.binary, audio, self.output, **dict(options, **{missing: None}))
        self.assertFalse(self.output.exists())

    def test_acceptance_carries_validation_sources_and_rejects_reuse(self):
        from evaluation.benchmarks.evaluate import score_delivery
        audio, options = self.independent_inputs()
        measure_file_delivery(self.binary, audio, self.output, **options)
        validation = self.output / "sources.json"
        ref = options["reference"]
        data = json.loads(ref.read_bytes())
        data.update(id="final", split="acceptance", recording="two")
        data["turns"][0]["speaker"] = data["words"][0]["speaker"] = "B"
        ref.write_text(json.dumps(data))
        options.update(stage="acceptance", prior_sources=validation)
        out = self.directory / "final"
        with self.assertRaisesRegex(ValueError, "Cross-split audio"):
            measure_file_delivery(self.binary, audio, out, **options)
        with wave.open(str(audio), "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            stream.writeframes(b"\x02\x00" * 16000)
        with self.assertRaisesRegex(ValueError, "Reference audio"):
            measure_file_delivery(self.binary, audio, out, **options)
        ref.write_text(json.dumps(dict(data, audio_sha256=sha256(audio))))
        measure_file_delivery(self.binary, audio, out, **options)
        self.assertEqual(score_delivery(ref, out)["split"], "acceptance")
        self.assertEqual(json.loads((out / "sources.json").read_bytes())[:-1],
                         json.loads(validation.read_bytes()))

    def test_failed_task_keeps_exposed_sources_without_publishing_a_report(self):
        audio, options = self.independent_inputs()
        with mock.patch("evaluation.benchmarks.file_delivery.run_measured", side_effect=RuntimeError("interrupted")), \
                self.assertRaisesRegex(RuntimeError, "interrupted"):
            measure_file_delivery(self.binary, audio, self.output, **options)
        self.assertTrue((self.output / "sources.json").is_file())
        self.assertFalse((self.output / "report.json").exists())

    def test_legacy_result_cannot_be_promoted_to_independent_score(self):
        from evaluation.benchmarks.evaluate import score_delivery
        self.measure("meeting.wav")
        ref = self.directory / "reference.json"
        for stage in ("validation", "acceptance"):
            ref.write_text(json.dumps(dict(split=stage, audio_sha256=sha256(self.directory / "meeting.wav"))))
            with self.assertRaisesRegex(ValueError, "source ledger"):
                score_delivery(ref, self.output)

    def test_measures_success_only_after_readable_result(self):
        report = self.measure("meeting.wav")

        self.assertNotIn("delivery_limit_seconds", report)
        self.assertTrue(report["timing_comparable"])
        self.assertEqual(report["paragraph_count"], 1)
        self.assertEqual(report["input_duration_seconds"], 3600)
        self.assertGreaterEqual(report["delivery_seconds"], report["resources"]["elapsed_seconds"])
        saved = json.loads((self.output / "transcript.json").read_text())
        self.assertEqual(saved["paragraphs"][0]["text"], "交付稿")
        self.assertEqual(json.loads((self.output / "report.json").read_text()), report)

    def test_slow_offline_result_is_still_measurable(self):
        with mock.patch("evaluation.benchmarks.file_delivery.time.clock_gettime", side_effect=[10, 100, 1210, 1300]):
            report = self.measure("two-hours.wav")
        self.assertTrue(report["timing_comparable"])
        self.assertNotIn("within_delivery_limit", report)
        self.assertAlmostEqual(report["realtime_factor"], 1200 / 7200)

    def test_preserves_exact_duration(self):
        report = self.measure("duration-boundary.wav")
        self.assertEqual(report["input_duration_seconds"], 3600.4)
        self.assertNotIn("delivery_limit_seconds", report)

    def test_suspend_during_delivery_keeps_the_draft_and_invalidates_timing_verdict(self):
        with mock.patch("evaluation.benchmarks.file_delivery.time.clock_gettime", side_effect=[10, 100, 14, 161]):
            report = self.measure("meeting.wav")

        self.assertEqual(report["delivery_seconds"], 61)
        self.assertEqual(report["awake_delivery_seconds"], 4)
        self.assertEqual(report["suspended_seconds"], 57)
        self.assertFalse(report["timing_comparable"])
        self.assertTrue((self.output / "transcript.json").is_file())

    def test_rejects_corrupt_clis_result_despite_succeeded_status(self):
        with self.assertRaises(UnicodeDecodeError):
            self.measure("invalid.wav")

        self.assertFalse((self.output / "report.json").exists())
        self.assertIn(b"broken\xe6", (self.output / "transcript.json").read_bytes())

    def test_rejects_a_transcript_from_another_recording(self):
        with self.assertRaisesRegex(ValueError, "submitted recording"):
            self.measure("wrong-source.wav")

        self.assertFalse((self.output / "report.json").exists())

    def test_rejects_nonfinite_json_numbers(self):
        with self.assertRaisesRegex(ValueError, "non-finite JSON"):
            self.measure("nonfinite.wav")

    def test_rejects_a_transcript_missing_most_of_the_recording_duration(self):
        with self.assertRaisesRegex(ValueError, "duration.*input audio"):
            self.measure("wrong-duration.wav")

        self.assertFalse((self.output / "report.json").exists())

    def test_rejects_a_paragraph_beyond_the_end_of_the_recording(self):
        with self.assertRaisesRegex(ValueError, "Invalid paragraph interval at index 0"):
            self.measure("bad-reference.wav")

        self.assertFalse((self.output / "report.json").exists())


if __name__ == "__main__":
    unittest.main()
