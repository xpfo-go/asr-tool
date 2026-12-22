from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/adapters/recognition/qwen"))
try:
    from draft_archive import attach_archive, fingerprint, pieces, playback_end, present_on_video_clock
finally:
    sys.path.pop(0)


class DraftArchiveTests(unittest.TestCase):
    def test_video_clock_covers_every_published_reference(self):
        def span():
            return dict(start=0, end=2.032)

        token = dict(start=.12, end=.2, text="甲")
        clip = dict(start_ms=50, end_ms=2032)
        cue = dict(start_ms=90, end_ms=120)
        turn = span()
        original = span()
        draft = dict(duration=2.032, source={}, windows=[span()], speaker_turns=[turn],
                     initial_speaker_turns=[span()], language_checks=[dict(span(), original=original)],
                     playback=dict(windows=[dict(tokens=[token])]),
                     paragraphs=[dict(start_ms=0, end_ms=2032, speaker_checks=[cue], fact_checks=[dict(clip=clip)])])
        with self.assertRaises(ValueError):
            present_on_video_clock(draft, 1978, dict(duration=1, sample_rate=48000))
        present_on_video_clock(draft, 1978, dict(duration=2.021333, sample_rate=48000))
        self.assertEqual(draft["source"]["audio_start_ms"], 1978)
        self.assertEqual((draft["decoded_duration"], draft["duration"]), (2.032, 3.999))
        for item in [draft["windows"][0], turn, draft["initial_speaker_turns"][0],
                     draft["language_checks"][0], original]:
            self.assertEqual((item["start"], item["end"]), (1.978, 3.999))
        self.assertAlmostEqual(token["start"], 2.098)
        self.assertEqual(draft["paragraphs"][0]["start_ms"], 1978)
        self.assertEqual(cue, dict(start_ms=2068, end_ms=2098))
        self.assertEqual(clip, dict(start_ms=2028, end_ms=3999))

    def test_long_clause_breaks_respect_numbers_and_token_boundaries(self):
        text = "预算1，000元，确认 API，安排发布。"
        window = dict(start=60, end=90, result=dict(text=text))
        tokens = [dict(start=t, end=t+1, text=s) for t, s in
                  [(60, "预算1"), (74, "000元"), (76, "确认"), (79, "API"), (87, "安排发布")]]
        entry = dict(status="aligned", tokens=tokens)
        parts = pieces(window, entry)
        self.assertEqual(parts, [(60, 76, "预算1，000元，"), (76, 90, "确认 API，安排发布。")])
        self.assertEqual("".join(s for _, _, s in parts), text)
        tokens[1:4] = [dict(start=74, end=80, text="000元确认API")]
        self.assertEqual(pieces(window, entry), [(60, 87, "预算1，000元，确认 API，"), (87, 90, "安排发布。")])

    def test_recover_exact_text_and_absolute_times(self):
        text = "预算 3.5 万。 OK! 结论不变。"
        window = dict(start=60, end=70, result=dict(text=text))
        entry = dict(status="aligned", tokens=[
            dict(start=60.2, end=64, text="预算35万"),
            dict(start=64, end=64, text="OK"),
            dict(start=66, end=69, text="结论不变")])
        parts = pieces(window, entry)
        self.assertEqual([(a, b) for a, b, _ in parts], [(60, 64), (64, 66), (66, 70)])
        self.assertEqual("".join(t for _, _, t in parts), text)
        entry["tokens"][1]["text"] = "O"
        self.assertEqual(pieces(window, entry), [(60, 70, text)])
        self.assertEqual(pieces(window, None), [(60, 70, text)])

    def test_skip_empty_windows_keep_unaligned_and_reject_source_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "录音.wav"
            path.write_bytes(b"original")
            windows = [dict(start=i, end=i+1, result=dict(text=t)) for i, t in enumerate(["", "甲", "乙"])]
            draft = dict(duration=3, windows=windows, text="甲 乙")
            expected = fingerprint(path)
            attach_archive(draft, path, expected)
            self.assertEqual(draft["source"], dict(file_name=path.name, sha256=expected))
            self.assertEqual(draft["text"], "甲 乙")
            self.assertEqual([(p["id"], p["start_ms"]) for p in draft["paragraphs"]], [(0, 1000), (1, 2000)])
            self.assertTrue(all(p["timing"] == "approximate" and p["speaker"] is None for p in draft["paragraphs"]))
            path.write_bytes(b"different")
            with self.assertRaisesRegex(ValueError, "changed"):
                attach_archive(draft, path, expected)

    @patch("draft_archive.subprocess.run")
    def test_only_trim_small_final_aac_padding(self, run):
        run.return_value.stdout = (b'{"streams":[{"codec_name":"aac","start_time":"0"'
            b',"duration":"58.460","sample_rate":"16000"}]}')
        self.assertEqual(playback_end(Path("speech.m4a"), 58.496), 58460)
        self.assertEqual(playback_end(Path("speech.m4a"), 59), 59000)
        self.assertEqual(playback_end(Path("speech.m4a"), 58), 58000)
        run.side_effect = FileNotFoundError()
        self.assertEqual(playback_end(Path("speech.m4a"), 58.496), 58496)
