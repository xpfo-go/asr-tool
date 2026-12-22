import json
from pathlib import Path
import tempfile
import unittest

from lab.experiments.dictation.correction_scores import summarize, verified_inputs


class CorrectionReplayTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        case = self.root / "cases" / "sample-dev"
        case.mkdir(parents=True)
        self.reference = case / "reference.json"
        self.reference.write_text(json.dumps(dict(id=case.name, text="明天三点", split="dev")))
        self.path = self.root / (case.name + ".jsonl")
        self.row = dict(id=1, raw="明天三点", builtin="明天三点", delivered="明天三点",
                        status="off", seconds=.01)

    def report(self, **changes):
        self.path.write_text(json.dumps(dict(self.row, **changes)))
        return summarize([self.path], self.root)

    def test_off_has_no_request_and_changed_text_never_replaces_raw_score(self):
        self.assertIsNone(self.report()["p95"])
        scores = self.report(delivered="明天四点", status="changed")
        self.assertEqual(scores["raw"]["errors"], 0)
        self.assertEqual(scores["delivered"]["errors"], 1)
        self.assertEqual(scores["vs_raw"]["worse"], 1)

    def test_failed_corrections_cannot_alter_the_score(self):
        self.assertEqual(self.report(status="timeout")["p95"], .01)
        for change in [dict(status="timeout", delivered="明天四点"), dict(seconds=-1), dict(status="changed")]:
            with self.assertRaises(ValueError):
                self.report(**change)

    def test_only_development_and_offline_unreviewed_input_is_eligible(self):
        self.reference.write_text(json.dumps(dict(id=self.path.stem, text="明天三点", split="test")))
        with self.assertRaisesRegex(ValueError, "development"):
            self.report()
        base = dict(stream="x-asr", review="none", network_denied=True, references={"a": "b"}, prompt="")
        for change in [dict(stream="zipformer"), dict(review="whisper"),
            dict(network_denied=False), dict(prompt="abc")]:
            (self.root / "manifest.json").write_text(json.dumps(dict(base, **change)))
            with self.assertRaisesRegex(ValueError, "Expected offline"):
                verified_inputs([self.root], self.root)
