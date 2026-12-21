import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ASR = Path(__file__).resolve().parents[2] / "src/adapters/recognition/qwen"
sys.path.insert(0, str(ASR))
try:
    from compare_drafts import add_checks
finally:
    sys.path.pop(0)


def draft(text):
    return {"duration": 6, "source": {"sha256": "a"*64},
            "paragraphs": [dict(id=0, start_ms=100, end_ms=6000, text=text,
                                timing="approximate", overlap=False, speaker="speaker_2")]}


class CompareDraftTests(unittest.TestCase):
    def test_small_offset_cannot_hide_in_duration_tolerance(self):
        original, shifted = draft("金额30万元"), draft("金额10万元")
        shifted["source"]["audio_start_ms"] = 50
        shifted["duration"] += .05
        with self.assertRaises(ValueError):
            add_checks(original, shifted, "b"*64)

    def test_preserves_previous_indices_and_attributes_only_new_checks(self):
        primary = draft("We will not approve the request today")
        old = dict(kinds=["number"], primary="today", alternate="tomorrow")
        primary["paragraphs"][0]["fact_checks"] = [old]
        primary["fact_review"] = dict(model="whisper", count=1)
        alternative = draft("We will approve the request today")
        result = add_checks(primary, alternative, "b"*64)
        p = result["paragraphs"][0]
        self.assertEqual(p["fact_checks"][0], old)
        self.assertNotIn("compared_document_id", old)
        self.assertEqual(p["fact_checks"][1]["compared_document_id"], "b"*64)
        self.assertEqual(p["fact_checks"][1]["kinds"], ["negation"])
        self.assertEqual(result["fact_review"], dict(model="whisper", count=2, added=1,
                                                      compared_document_id="b"*64))
        again = add_checks(copy.deepcopy(result), alternative, "b"*64)
        self.assertEqual(again["fact_review"]["added"], 0)
        self.assertEqual(again["paragraphs"], result["paragraphs"])

    def test_rejects_foreign_or_unusable_drafts(self):
        original = draft("今天预算30万元明天交付")
        for change in [dict(source={"sha256": "c"*64}), dict(duration=8), dict(duration=float("nan")),
                       dict(paragraphs=[]), dict(source={"sha256": "missing"})]:
            with self.assertRaises(ValueError):
                add_checks(original, {**draft("今天预算10万元明天交付"), **change}, "b"*64)
            self.assertNotIn("fact_review", original)
        for field, value in [("id", -1), ("start_ms", -5), ("end_ms", 7000), ("text", "")]:
            bad = copy.deepcopy(original)
            bad["paragraphs"][0][field] = value
            with self.assertRaises(ValueError):
                add_checks(original, bad, "b"*64)

    def test_cli_preserves_inputs_and_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            source, other, output = [Path(temp)/name for name in ("主稿.json", "对照.json", "结果.json")]
            first, second = draft("预算金额35万元下周付"), draft("预算金额15万元下周付")
            source.write_text(json.dumps(first))
            other.write_text(json.dumps(second))
            def run(a, b, dest):
                return subprocess.run([sys.executable, ASR/"compare_drafts.py", a, b, "-o", dest],
                                      capture_output=True)
            self.assertNotEqual(run(source, source, output).returncode, 0)
            self.assertFalse(output.exists())
            self.assertNotEqual(run(source, other, source).returncode, 0)
            self.assertEqual(run(source, other, output).returncode, 0)
            self.assertEqual(json.loads(source.read_text()), first)
            self.assertEqual(json.loads(other.read_text()), second)
            result = json.loads(output.read_text())
            self.assertEqual(result["fact_review"]["compared_document_id"],
                             hashlib.sha256(other.read_bytes()).hexdigest())
            self.assertEqual(result["fact_review"]["added"], 1)
            self.assertEqual(result["paragraphs"][0].pop("fact_checks")[0]["kinds"], ["number"])
            self.assertEqual(result["paragraphs"], first["paragraphs"])
