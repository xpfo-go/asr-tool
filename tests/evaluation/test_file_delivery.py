import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import wave

from file_delivery import measure_file_delivery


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

    def test_measures_success_only_after_readable_result(self):
        report = self.measure("meeting.wav")

        self.assertEqual(report["delivery_limit_seconds"], 360)
        self.assertTrue(report["within_delivery_limit"])
        self.assertEqual(report["paragraph_count"], 1)
        self.assertEqual(report["input_duration_seconds"], 3600)
        self.assertGreaterEqual(report["delivery_seconds"], report["resources"]["elapsed_seconds"])
        saved = json.loads((self.output / "transcript.json").read_text())
        self.assertEqual(saved["paragraphs"][0]["text"], "交付稿")
        self.assertEqual(json.loads((self.output / "report.json").read_text()), report)

    def test_applies_the_two_hour_limit(self):
        self.assertEqual(self.measure("two-hours.wav")["delivery_limit_seconds"], 900)

    def test_selects_the_limit_from_the_input_at_a_rounding_boundary(self):
        report = self.measure("duration-boundary.wav")
        self.assertEqual(report["input_duration_seconds"], 3600.4)
        self.assertEqual(report["delivery_limit_seconds"], 360)

    def test_suspend_during_delivery_keeps_the_draft_and_invalidates_timing_verdict(self):
        with mock.patch("file_delivery.time.clock_gettime", side_effect=[10, 100, 14, 161]):
            report = self.measure("meeting.wav")

        self.assertEqual(report["delivery_seconds"], 61)
        self.assertEqual(report["awake_delivery_seconds"], 4)
        self.assertEqual(report["suspended_seconds"], 57)
        self.assertIsNone(report["within_delivery_limit"])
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
