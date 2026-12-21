import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/adapters/recognition/qwen"))
try:
    import moss_meeting as meeting
finally:
    sys.path.pop(0)


class JointMeetingTests(unittest.TestCase):
    def test_nested_interruptions_keep_both_speakers_and_words(self):
        raw = ("[0.00][S01]预算 1,200，不延期。[4.00]\n[1.1][S02]不是。[1.8]"
               "[2][S03]What's next?[3][4][S02]好。[5]")
        ps = meeting.paragraphs(raw, 5000)
        self.assertEqual([p["id"] for p in ps], list(range(4)))
        self.assertEqual([p["overlap"] for p in ps], [True, True, True, False])
        self.assertEqual([p["speaker"] for p in ps], ["speaker_1", "speaker_2", "speaker_3", "speaker_2"])
        self.assertEqual(ps[0]["text"], "预算 1,200，不延期。")
        self.assertEqual(ps[1]["start_ms"], 1100)
        self.assertEqual(ps[2]["text"], "What's next?")

    def test_overlapping_timestamps_for_one_voice(self):
        ps = meeting.paragraphs("[0][S01]对[1.4][1.38][S01]好[2.01]", 2000)
        self.assertFalse(any(p["overlap"] for p in ps))
        self.assertEqual(ps[-1]["end_ms"], 2000)

    def test_reject_malformed_output_instead_of_partial_success(self):
        ok = "[1][S01]hello[2]"
        for bad in ("", "text", ok + "tail", ok + "[2][S01]missing", ok + "[2][S02]  [3]",
                    "[1][S02]bad[0]", "[1][S00]bad[2]", "[1][S01]bad[1]", "[0][S01]bad[3.03]",
                    "[3][S01]bad[3.01]", ok + "[0][S02]bad[1]", "[0][S01]partial[1][S02]bad[2]"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                meeting.paragraphs(bad, 3000)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.audio = self.root / "test.wav"
        self.audio.write_bytes(b"original")
        self.output = self.root / "draft.json"
        self.result = SimpleNamespace(text="[0][S01]不改[1]", generation_tokens=18)
        fake = patch.object(meeting, "read_audio", return_value=range(16000))
        self.addCleanup(fake.stop)
        fake.start()
        infer = patch.object(meeting, "recognize", return_value=self.result)
        self.addCleanup(infer.stop)
        self.generate = infer.start()

    def run_trial(self):
        meeting.transcribe(self.audio, self.root, self.output)

    def test_archive_binds_original_and_raw_and_refuses_overwrite(self):
        self.run_trial()
        doc = json.loads(self.output.read_text())
        self.assertEqual(doc["source"]["sha256"], meeting.fingerprint(self.audio))
        self.assertEqual(doc["raw_output"], self.result.text)
        self.assertEqual(doc["text"], doc["paragraphs"][0]["text"])
        self.assertEqual(doc["text"], "不改")
        with self.assertRaises(FileExistsError):
            self.run_trial()
        self.generate.assert_called_once()

    def test_cannot_publish_truncated_output(self):
        self.result.generation_tokens = meeting.MAX_TOKENS
        with self.assertRaisesRegex(ValueError, "limit"):
            self.run_trial()
        self.assertFalse(self.output.exists())

    def test_changed_audio(self):
        def change(*_):
            self.audio.write_bytes(b"changed")
            return self.result
        self.generate.side_effect = change
        with self.assertRaisesRegex(ValueError, "changed"):
            self.run_trial()
        self.assertFalse(self.output.exists())

    def test_late_conflict_preserves_other_file(self):
        def save(*_):
            self.output.write_text("existing")
            return self.result
        self.generate.side_effect = save
        with self.assertRaises(FileExistsError):
            self.run_trial()
        self.assertEqual(self.output.read_text(), "existing")
