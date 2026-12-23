"""Only validated ASR windows from this task may survive an interruption."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/adapters/recognition/qwen"))
try:
    from qwen_mlx import decode_windows
    from window_resume import WindowResume
finally:
    sys.path.pop(0)


class ResumeTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "resume.json"
        self.model = Mock()
        self.model.generate.return_value = SimpleNamespace(text="好", segments=[1], language=["Chinese"],
                                                           generation_tokens=1)
        self.audio = np.arange(10, dtype=np.float32)

    def run_draft(self, identity="original", progress=None, on_window=None):
        saved = WindowResume(self.path, identity)
        return decode_windows(self.model, self.audio, 1, 4, 128, lambda _: None,
                              progress=progress, checkpoint=saved, on_window=on_window)

    def test_cancel_twice_then_resume(self):
        for stop in [4, 8]:
            def interrupt(phase, done, total):
                if done == stop:
                    raise SystemExit(130)
            with self.assertRaises(SystemExit):
                self.run_draft(progress=interrupt)
        seen = []
        windows = self.run_draft(on_window=seen.append)
        self.assertEqual(seen, windows)
        self.assertEqual([w["samples"] for w in windows], [4, 4, 2])
        self.assertEqual(self.model.generate.call_count, 3)
        if sys.platform == "win32":
            # Windows exposes only the read-only flag in st_mode. Verify the
            # checkpoint inherits the private staging directory's ACL.
            import subprocess
            acl = subprocess.check_output([
                "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                "$a = [IO.File]::GetAccessControl($env:CHECKPOINT); "
                "if ($a.AreAccessRulesProtected -or !$a.Access.Count) { exit 1 }; "
                "foreach ($rule in $a.Access) { if (!$rule.IsInherited) { exit 1 } }; 'inherited'"
            ], env=dict(os.environ, CHECKPOINT=str(self.path)))
            self.assertEqual(acl.strip(), b"inherited")
        else:
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.run_draft(), windows)
        self.assertEqual(self.model.generate.call_count, 3)

    def test_corruption_changed_identity_or_audio_recomputes(self):
        self.run_draft()
        self.path.write_bytes(self.path.read_bytes()[:-2])
        self.run_draft()
        self.run_draft(identity="changed")
        self.audio[0] = 10
        self.run_draft(identity="changed")
        self.assertEqual(self.model.generate.call_count, 12)

    def test_checkpoint_storage_failure_does_not_discard_draft(self):
        self.path.mkdir()
        self.assertEqual(len(self.run_draft()), 3)

    def test_retried_window_resumes_at_actual_end(self):
        complete = self.model.generate.return_value
        incomplete = SimpleNamespace(text="bad", segments=[], language=[], generation_tokens=64)
        self.model.generate.side_effect = [incomplete, complete, complete, complete]
        windows = self.run_draft()
        self.assertEqual([w["samples"] for w in windows], [2, 4, 4])
        self.assertEqual(self.run_draft(), windows)
        self.assertEqual(self.model.generate.call_count, 4)
