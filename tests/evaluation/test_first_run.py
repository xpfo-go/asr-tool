"""Run setup diagnostics with an empty cache. Never use the user's Agent config."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from src.apps.cli import setup
from src.apps.mcp import registration


class FirstRun(unittest.TestCase):
    def test_empty_cache_and_human_diagnostics(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            script = Path(__file__).resolve().parents[2] / "src/modelctl.py"
            hw = {"devices": [dict(name="Test CPU", ready=True)], "memory_bytes": None}
            executable = path / "asr-tool"
            if os.name == "nt":
                self.skipTest("uses a POSIX executable fixture")
            executable.write_text("#!/bin/sh\necho '" + json.dumps(hw) + "'\n")
            executable.chmod(0o755)
            env = dict(os.environ, HOME=temp, XDG_CACHE_HOME=str(path / "empty"),
                       HF_HOME=str(path / "hub"), HF_HUB_CACHE="", HUGGINGFACE_HUB_CACHE="",
                       ASR_OFFLINE="1", ASR_UI_LANGUAGE="en")
            for args in (["doctor", "native"], ["setup", "native", "--dry-run", "--json"],
                         ["doctor", "native", "--human"]):
                result = subprocess.run([sys.executable, "-B", script, "--cli", executable, *args],
                                        capture_output=True, text=True, env=env, check=False)
                self.assertEqual(result.returncode, 0 if args[0] == "setup" else 3, result.stderr)
                if "--human" in args:
                    self.assertIn("Weights to download", result.stdout)
                    self.assertIn("Test CPU", result.stdout)
                else:
                    report = json.loads(result.stdout)
                    self.assertFalse(report["ready"])
                    self.assertGreater(report["missing_bytes"], 0)
                    self.assertTrue(report["offline"])
                self.assertFalse((path / "empty").exists())

    def test_default_profiles_fit_the_selected_platform(self):
        self.assertEqual(setup.profiles_for("asr", [], True), (["transcription"], None))
        self.assertEqual(setup.profiles_for("asr", ["meeting"], False), (["native-meeting"], None))
        with patch.object(setup.subprocess, "run") as probe:
            probe.return_value.returncode = 3
            self.assertEqual(setup.profiles_for("asr", [], False), (["native-meeting"], None))
            probe.return_value.returncode = 0
            choice = dict(runtime_ready=True, model="qwen-0.6b", device="cpu")
            probe.return_value.stdout = json.dumps(choice)
            self.assertEqual(setup.profiles_for("asr", [], False), (["qwen-0.6b"], choice))

    def test_scope_and_revocation(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(registration.shutil, "which", return_value="codex"), \
                patch.object(registration.subprocess, "run") as run, redirect_stdout(StringIO()):
            binary = Path(temp).resolve() / "asr-tool"
            recording = binary.with_name("one file.wav")
            recording.touch()
            run.return_value = subprocess.CompletedProcess([], 1, "", "No MCP server named 'asr-tool'")
            registration.main(binary, ["install", "codex", "--audio", str(recording)])
            self.assertEqual(run.call_args.args[0],
                             ["codex", "mcp", "add", "asr-tool", "--", str(binary), "mcp", "--audio", str(recording)])
            run.return_value = subprocess.CompletedProcess([], 0, json.dumps(
                dict(transport=dict(command=str(binary), args=["mcp", "--audio", str(recording)]))), "")
            registration.main(binary, ["remove", "codex"])
            self.assertEqual(run.call_args.args[0], ["codex", "mcp", "remove", "asr-tool"])

    def test_refuse_unknown_client_state(self):
        with patch.object(registration.shutil, "which", return_value="codex"), \
                patch.object(registration.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, '{"transport":{"command":"other"}}', "")
            with self.assertRaisesRegex(SystemExit, "different"):
                registration.main("asr-tool", ["remove", "codex"])
            self.assertEqual(run.call_count, 1)
            run.return_value = subprocess.CompletedProcess([], 1, "", "unrecognized error")
            with self.assertRaisesRegex(SystemExit, "Cannot inspect"):
                registration.main("asr-tool", ["install", "codex"])
            self.assertEqual(run.call_count, 2)
