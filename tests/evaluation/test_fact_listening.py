import base64
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import wave

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/domains/transcripts"))
try:
    from fact_listening import cues, export, unflagged
finally:
    sys.path.pop(0)


def example():
    check = dict(kinds=["negation"], primary="同意</script><b>", alternate="不同意",
                 clip=dict(start_ms=1300, end_ms=1900))
    return dict(duration=5, source=dict(sha256="a"*64), fact_review=dict(count=2),
                paragraphs=[dict(id=0, start_ms=1500, end_ms=2300, text="不会泄露全文",
                                 fact_checks=[check, dict(kinds=["number"], primary="十", alternate="四")])])


class FactListeningTests(unittest.TestCase):
    def test_fact_indices_context_and_audio_clock(self):
        doc = example()
        doc["source"]["audio_start_ms"] = 1200
        rows = cues(doc)
        self.assertTrue(rows[0]["uncertain"])
        doc["paragraphs"][0]["speaker"] = "speaker_1"
        self.assertFalse(cues(doc)[0]["uncertain"])
        doc["paragraphs"][0]["overlap"] = True
        self.assertTrue(cues(doc)[0]["uncertain"])
        self.assertEqual([(r["paragraph_id"], r["fact_index"], r["whole"], r["start_ms"], r["end_ms"])
                          for r in rows], [(0, 0, False, 1300, 1900), (0, 1, True, 1200, 3800)])

    def test_reject_wrong_count_malformed_clip_and_wrong_source(self):
        doc = example()
        doc["fact_review"]["count"] = 3
        with self.assertRaises(ValueError):
            cues(doc)
        for clip in [None, {}, dict(start_ms=100, end_ms=200), dict(start_ms=1300, end_ms=5400)]:
            doc = example()
            doc["paragraphs"][0]["fact_checks"][0]["clip"] = clip
            with self.assertRaises(ValueError):
                cues(doc)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root/"other.wav"
            source.write_bytes(b"unrelated")
            docfile = root/"doc.json"
            docfile.write_text(json.dumps(example()))
            with self.assertRaisesRegex(ValueError, "does not match"):
                export(docfile, source, root/"review.html")
            self.assertFalse((root/"review.html").exists())

    def test_unflagged_audio_keeps_gaps_excludes_clips_and_their_owners(self):
        doc = example()
        p = doc["paragraphs"][0]
        doc["source"]["audio_start_ms"] = 1500
        doc["duration"] = 44.5
        # A cue near a boundary covers two cells. Its paragraph spans a third.
        p.update(start_ms=21000, end_ms=24000)
        p["fact_checks"] = [dict(kinds=["negation"], primary="没有", alternate="有",
                                 clip=dict(start_ms=11000, end_ms=21100))]
        doc["fact_review"]["count"] = 1
        doc["paragraphs"].append(dict(id=1, start_ms=31800, end_ms=33500, text="甲"))
        rows = unflagged(doc, 2, seed=42)
        self.assertEqual([(r["start_ms"], r["end_ms"]) for r in rows], [(31500, 41500), (41500, 44500)])
        self.assertEqual([r["paragraph_ids"] for r in rows], [[1], []])
        self.assertEqual(rows[0]["primary"], "#1  甲")
        self.assertEqual(rows[1]["primary"], "")
        with self.assertRaisesRegex(ValueError, "Only 2"):
            unflagged(doc, 3, seed=42)

    def test_unflagged_uses_time_not_transcript_density(self):
        doc = example()
        doc.update(duration=120, paragraphs=[], fact_review={"count": 0})
        rows = unflagged(doc, 3, seed=8)
        self.assertEqual([r["start_ms"]//40000 for r in rows], [0, 1, 2])
        doc["paragraphs"] = [dict(id=0, start_ms=0, end_ms=120000, text="中文")]
        self.assertEqual([r["start_ms"] for r in rows],
                         [r["start_ms"] for r in unflagged(doc, 3, seed=8)])
        with self.assertRaises(ValueError):
            unflagged(doc, 0, seed=8)
        with self.assertRaises(ValueError):
            unflagged(dict(doc, fact_review=None), 1, seed=8)
        with self.assertRaises(ValueError):
            unflagged(dict(doc, fact_review={"count": 1}), 1, seed=8)
        with self.assertRaises(ValueError):
            unflagged(dict(doc, warnings=["fact_review_unavailable"]), 1, seed=8)

    def test_unflagged_rejects_unsafe_keys_and_bad_clocks(self):
        doc = dict(example(), paragraphs=[], fact_review={"count": 0})
        for seed in (-1, 2**53, 5.5, False):
            with self.assertRaisesRegex(ValueError, "Seed"):
                unflagged(doc, 1, seed=seed)
        for duration in (0, -1, float("nan"), float("inf"), 10**15):
            with self.assertRaisesRegex(ValueError, "clock"):
                unflagged(dict(doc, duration=duration), 1, seed=0)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_unflagged_export_with_no_disagreements_and_partial_tail(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            wav, transcript, page = root/"1.wav", root/"doc.json", root/"sample.html"
            original = np.arange(168000, dtype="<i2").tobytes()
            with wave.open(str(wav), "wb") as stream:
                stream.setparams((1, 2, 16000, 0, "NONE", ""))
                stream.writeframes(original)
            doc = dict(duration=10.5, source=dict(sha256=hashlib.sha256(wav.read_bytes()).hexdigest()),
                       paragraphs=[], fact_review={"count": 0})
            transcript.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError, "No disagreements"):
                export(transcript, wav, page)
            self.assertEqual(export(transcript, wav, page, sample=2, seed=0), 2)
            data = json.loads(page.read_text().split('<script id="data" type="application/json">')[1]
                              .split('</script>')[0])
            self.assertEqual(data["sample_seed"], 0)
            self.assertEqual([row["start_ms"] for row in data["rows"]], [0, 10000])
            self.assertEqual(data["rows"][1]["end_ms"], 10500)
            for row in data["rows"]:
                with wave.open(io.BytesIO(base64.b64decode(row["wav"]))) as clip:
                    self.assertEqual(clip.readframes(clip.getnframes()),
                                     original[32*row["start_ms"]:32*row["end_ms"]])
            transcript.write_text(json.dumps(dict(doc, duration=5)))
            with self.assertRaisesRegex(ValueError, "interval"):
                export(transcript, wav, root/"bad.html", sample=1)
            self.assertFalse((root/"bad.html").exists())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_sheet_contains_only_exact_original_audio_and_escaped_excerpts(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            wav, transcript, page = root/"1.wav", root/"doc.json", root/"listen.html"
            original = np.arange(80000, dtype="<i2").tobytes()
            with wave.open(str(wav), "wb") as stream:
                stream.setparams((1, 2, 16000, 0, "NONE", ""))
                stream.writeframes(original)
            doc = example()
            doc["source"]["sha256"] = hashlib.sha256(wav.read_bytes()).hexdigest()
            raw = json.dumps(doc, ensure_ascii=False).encode()
            transcript.write_bytes(raw)
            self.assertEqual(export(transcript, wav, page), 2)
            saved = page.read_text()
            self.assertNotIn("不会泄露全文", saved)
            self.assertNotIn("</script><b>", saved)
            self.assertNotIn(folder, saved)
            if os.name == "posix":
                self.assertEqual(page.stat().st_mode & 0o777, 0o600)
            data = json.loads(saved.split('<script id="data" type="application/json">')[1].split('</script>')[0])
            self.assertEqual(data["document_id"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(data["rows"][0]["primary"], "同意</script><b>")
            for r in data["rows"]:
                with wave.open(io.BytesIO(base64.b64decode(r["wav"]))) as clip:
                    self.assertEqual(clip.readframes(clip.getnframes()), original[32*r["start_ms"]:32*r["end_ms"]])
            with self.assertRaises(ValueError):
                export(transcript, wav, page)
            self.assertEqual(saved, page.read_text())
            self.assertEqual(raw, transcript.read_bytes())
