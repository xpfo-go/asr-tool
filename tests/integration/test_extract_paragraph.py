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


SCRIPT = Path(__file__).resolve().parents[2] / "src/domains/transcripts" / "extract-paragraph.py"
sys.path.insert(0, str(SCRIPT.parent))
try:
    from paragraph_audio import probe_command, truncated_gapless_mp3
finally:
    sys.path.pop(0)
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

    def run_command(self, *options):
        self.transcript.write_text(json.dumps(self.document))
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.transcript), str(self.audio), "0", str(self.output), *options],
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

    def test_gapless_mp3_uses_decoded_sample_clock(self):
        mp3 = self.audio.with_suffix(".mp3")
        encoders = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], text=True)
        if "libmp3lame" not in encoders:
            self.skipTest("MP3 test fixture needs the libmp3lame encoder")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(self.audio), "-ar", "44100",
                        "-ac", "2", "-c:a", "libmp3lame", "-q:a", "4", str(mp3)], check=True)
        self.audio = mp3
        self.document["source"]["sha256"] = hashlib.sha256(mp3.read_bytes()).hexdigest()
        decoded = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(mp3),
                                           "-ac", "1", "-ar", "16000", "-f", "s16le", "-"])
        metadata = json.loads(subprocess.check_output(probe_command(mp3)))
        self.assertFalse(truncated_gapless_mp3(metadata, len(decoded) / (2 * RATE)))
        self.assertTrue(truncated_gapless_mp3(metadata, 1))
        metadata.pop("packets")
        self.assertFalse(truncated_gapless_mp3(metadata, 1))
        result = self.run_command()
        self.assertEqual(result.returncode, 0, result.stderr)
        with wave.open(str(self.output)) as excerpt:
            self.assertEqual(excerpt.getnframes(), RATE)
            self.assertEqual(excerpt.readframes(RATE), decoded[1250*32:2250*32])

    def test_delayed_aac_requires_matching_presentation_clock_and_clips_context(self):
        media = self.audio.with_suffix(".mp4")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=s=32x32:r=5:d=6",
                        "-itsoffset", "2", "-i", str(self.audio), "-c:v", "mpeg4", "-c:a", "aac",
                        "-ar", "48000", str(media)], check=True)
        self.audio = media
        self.document["source"]["sha256"] = hashlib.sha256(media.read_bytes()).hexdigest()
        track, = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "a",
            "-show_entries", "stream=start_time,duration", "-of", "json", str(media)]))["streams"]
        offset = round(float(track["start_time"]) * 1000)
        self.assertGreater(offset, 1500)
        self.document["duration"] = offset/1000 + float(track["duration"])
        self.document["paragraphs"][0].update(start_ms=offset+500, end_ms=offset+1000)
        self.assertNotEqual(self.run_command().returncode, 0)
        self.document["source"]["audio_start_ms"] = offset-1
        self.assertNotEqual(self.run_command().returncode, 0)
        self.document["source"]["audio_start_ms"] = offset
        result = self.run_command("--include-context")
        self.assertEqual(result.returncode, 0, result.stderr)
        pcm = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(media),
                                       "-ac", "1", "-ar", "16000", "-f", "s16le", "-"])
        with wave.open(str(self.output)) as excerpt:
            self.assertEqual(excerpt.readframes(excerpt.getnframes()), pcm[:2500*32])

    def test_delayed_container_still_rejected(self):
        shifted = self.audio.with_suffix(".mkv")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-itsoffset", "0.025",
                        "-i", str(self.audio), "-c:a", "copy", str(shifted)], check=True)
        self.audio = shifted
        self.document["source"]["sha256"] = hashlib.sha256(shifted.read_bytes()).hexdigest()
        result = self.run_command()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("zero-based", result.stderr)
        self.assertFalse(self.output.exists())

    def test_extract_one_fact_including_context_across_paragraph(self):
        self.document["paragraphs"][0]["fact_checks"] = [
            {}, {"clip": {"start_ms": 500, "end_ms": 1500}}]
        result = self.run_command("--fact-index", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        with wave.open(str(self.output), "rb") as excerpt:
            self.assertEqual(excerpt.getnframes(), RATE)
            self.assertEqual(excerpt.readframes(RATE),
                             struct.pack("<h", 500)*8000 + struct.pack("<h", 1500)*8000)

    def test_reject_outside_or_unavailable_fact_audio(self):
        for clip in [None, {"start_ms": 10, "end_ms": 1100}, {"start_ms": 1000, "end_ms": 3001},
                     {"start_ms": False, "end_ms": 1800}, {"start_ms": 2000, "end_ms": 1500}]:
            self.document["paragraphs"][0]["fact_checks"] = [{"clip": clip}]
            result = self.run_command("--fact-index", "0")
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(self.output.exists())

    def test_rejects_changed_recording(self):
        with self.audio.open("ab") as stream:
            stream.write(b"changed")
        result = self.run_command()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("fingerprint", result.stderr)
        self.assertFalse(self.output.exists())

    def test_context_is_bounded_on_both_sides(self):
        with wave.open(str(self.audio), "wb") as audio:
            audio.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            for amplitude in range(6):
                audio.writeframes(struct.pack("<h", amplitude) * RATE)
        self.document["source"]["sha256"] = hashlib.sha256(self.audio.read_bytes()).hexdigest()
        self.document["duration"] = 6
        self.document["paragraphs"][0].update(start_ms=2250, end_ms=2500)
        result = self.run_command("--include-context")
        self.assertEqual(result.returncode, 0, result.stderr)
        with wave.open(str(self.output)) as excerpt, wave.open(str(self.audio)) as original:
            original.setpos(12000)
            self.assertEqual(excerpt.getnframes(), 52000)
            self.assertEqual(excerpt.readframes(52000), original.readframes(52000))

    def test_context_cannot_turn_empty_reference_into_audio(self):
        self.document["paragraphs"][0].update(start_ms=500, end_ms=500)
        result = self.run_command("--include-context")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("interval", result.stderr)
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
