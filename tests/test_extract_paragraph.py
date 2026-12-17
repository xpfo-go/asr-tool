"""Exercise paragraph export with actual FFmpeg and a known waveform."""

import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import wave


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "extract-paragraph.py"
RATE = 16000


class ExtractParagraphTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        root = Path(workspace.name)
        self.audio = root / "会议 original.wav"
        self.transcript = root / "meeting.json"
        self.output = root / "excerpt.wav"
        with wave.open(str(self.audio), "wb") as audio:
            audio.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            for amplitude in (500, 1500, 2500):
                audio.writeframes(struct.pack("<h", amplitude) * RATE)
        self.document = {
            "source": {"sha256": hashlib.sha256(self.audio.read_bytes()).hexdigest()},
            "duration": 3,
            "paragraphs": [{"id": 0, "start_ms": 1250, "end_ms": 2250}],
        }

    def run_command(self):
        self.transcript.write_text(json.dumps(self.document))
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.transcript), str(self.audio), "0", str(self.output)],
            capture_output=True, text=True, timeout=15,
        )

    def test_exports_the_referenced_samples(self):
        result = self.run_command()
        self.assertEqual(result.returncode, 0, result.stderr)
        with wave.open(str(self.output), "rb") as excerpt:
            self.assertEqual(excerpt.getframerate(), RATE)
            self.assertEqual(excerpt.getnframes(), RATE)
            expected = struct.pack("<h", 1500) * 12000 + struct.pack("<h", 2500) * 4000
            self.assertEqual(excerpt.readframes(RATE), expected)

    def test_rejects_changed_recording(self):
        with self.audio.open("ab") as stream:
            stream.write(b"changed")
        result = self.run_command()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("fingerprint", result.stderr)
        self.assertFalse(self.output.exists())

    def test_never_overwrites_an_existing_output(self):
        self.output.write_bytes(b"prior excerpt")
        result = self.run_command()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("already exists", result.stderr)
        self.assertEqual(self.output.read_bytes(), b"prior excerpt")

    def test_rejects_duplicate_paragraph_id(self):
        self.document["paragraphs"].append(dict(self.document["paragraphs"][0]))
        result = self.run_command()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("one paragraph", result.stderr)
        self.assertFalse(self.output.exists())

    def test_rejects_empty_interval(self):
        self.document["paragraphs"][0]["end_ms"] = self.document["paragraphs"][0]["start_ms"]
        result = self.run_command()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("interval", result.stderr)
        self.assertFalse(self.output.exists())

    def test_rejects_multiple_audio_tracks(self):
        multi = self.audio.with_suffix(".mkv")
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", str(self.audio),
             "-map", "0:a", "-map", "0:a", "-c:a", "pcm_s16le", str(multi)],
            check=True, timeout=15,
        )
        self.audio = multi
        self.document["source"]["sha256"] = hashlib.sha256(multi.read_bytes()).hexdigest()
        result = self.run_command()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("exactly one audio track", result.stderr)
        self.assertFalse(self.output.exists())

    def test_does_not_publish_if_audio_ends_early(self):
        self.document["duration"] = 4
        self.document["paragraphs"][0]["end_ms"] = 3500
        result = self.run_command()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("interval", result.stderr)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
