import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import wave

from lab.experiments.meetings.boundary_probe import (
    LARGE_ID, RATE, apply_edits, bridge, compare, identity, ranges, read_pcm, score)


class BoundaryTest(unittest.TestCase):
    def test_anchor_repair_uses_original_offsets_across_changes(self):
        parts = ["甲乙丙", "丁戊己庚辛壬错", "癸子丑"]
        text, report = compare(parts, ["甲乙丙补丁戊己", "庚辛壬癸子丑"])
        self.assertEqual(text, "甲乙丙补丁戊己庚辛壬癸子丑")
        self.assertEqual(report["anchored"], 2)
        self.assertEqual([(e["before"], e["after"]) for e in report["edits"]], [("", "补"), ("错", "")])
        self.assertEqual(apply_edits("".join(parts), report["edits"], keep_length=True),
                         "甲乙丙补丁戊己庚辛壬错癸子丑")
        self.assertEqual(parts[1], "丁戊己庚辛壬错")

    def test_single_window_remains_in_the_score(self):
        text, details = compare(["没有切点"], [])
        self.assertEqual(text, "没有切点")
        self.assertEqual(details, dict(anchored=0, conflicts=[], edits=[]))

    def test_missing_ambiguous_reversed_and_overlong_bridges_are_skipped(self):
        for review in ["甲乙丙", "甲乙丙甲乙丙丁戊己", "丁戊己甲乙丙", "甲乙丙" + "字"*13 + "丁戊己"]:
            self.assertIsNone(bridge("甲乙丙", "丁戊己", review))
        self.assertIsNone(bridge("甲甲甲甲", "丁戊己", "甲甲甲丁戊己"))
        with self.assertRaisesRegex(ValueError, "Missing"):
            compare(["甲乙丙", "丁戊己"], [])

    def test_short_middle_window_cannot_supply_overlapping_anchors(self):
        parts = ["甲乙丙", "丁戊己", "庚辛壬"]
        text, report = compare(parts, ["甲乙丙一丁戊己", "丁戊己二庚辛壬"])
        self.assertEqual(text, "".join(parts))
        self.assertEqual(report["conflicts"], [0, 1])
        self.assertEqual(report["edits"], [])

    def test_metadata_pcm_generation_and_boundary_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio, draft, review = (Path(tmp)/name for name in ("test.wav", "draft.json", "review.json"))
            with wave.open(str(audio), "wb") as stream:
                stream.setparams((1, 2, RATE, 0, "NONE", ""))
                stream.writeframes(bytes(4*RATE))
            pcm = read_pcm(audio)
            windows = [dict(start=i, end=i+1, samples=RATE, pcm=hashlib.sha256(pcm[:RATE].tobytes()).hexdigest(),
                            result=dict(text=s, generation_tokens=3)) for i, s in enumerate(["甲乙丙", "丁戊己"])]
            data = dict(model=LARGE_ID, settings=dict(language="Chinese", max_tokens=320), windows=windows)
            draft.write_text(json.dumps(data))
            self.assertEqual(ranges(data, pcm), [(0, RATE, 2*RATE)])
            clip = dict(start=0, cut=RATE, end=2*RATE, text="甲乙丙补丁戊己", tokens=6, seconds=.3)
            meta = identity(audio, draft)
            ref = dict(id="test", text=clip["text"], words=[dict(text=clip["text"], start=0, end=2)], turns=[])

            def run(settings, row):
                review.write_text(json.dumps(dict(meta=settings, clips=[row])))
                return score(ref, audio, draft, review)

            report = run(meta, clip)
            self.assertEqual(report["original"]["errors"], 1)
            self.assertEqual(report["candidate"]["errors"], 0)
            for settings, row in [(dict(meta, audio_sha256="wrong"), clip), (meta, dict(clip, cut=RATE+1)),
                                  (meta, dict(clip, tokens=320))]:
                with self.assertRaises(ValueError):
                    run(settings, row)
            with self.assertRaisesRegex(ValueError, "Wrong window PCM"):
                ranges(data, pcm+1)
            windows[0]["result"]["generation_tokens"] = 320
            with self.assertRaisesRegex(ValueError, "Incomplete draft"):
                ranges(data, pcm)
