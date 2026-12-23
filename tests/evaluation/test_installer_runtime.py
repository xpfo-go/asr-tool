"""Exercise the runtime payload shared by Bash, PowerShell and Docker without downloads."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch


class InstallerRuntime(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        script = (Path(__file__).resolve().parents[2] / "install.sh").read_text()
        payload = script.split("prepare_runtime() {", 1)[1].split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
        path = self.root / "runtime.py"
        path.write_text(payload, encoding="ascii")
        self.runtime = runpy.run_path(str(path))
        env = patch.dict(os.environ, {"ASR_SERVER": "https://example.invalid"}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_default_has_no_model_or_agent_download(self):
        with patch("shutil.which", side_effect=lambda name: name), patch("subprocess.run") as run:
            self.runtime["prepare"]("asr", "auto", self.root)
        self.assertEqual([call.args[0] for call in run.call_args_list],
                         [["ffmpeg", "-version"], ["ffprobe", "-version"]])

    def test_remote_warms_agent_then_checks_both_clients_offline(self):
        with patch("subprocess.run") as run:
            self.runtime["prepare"]("asr", "remote", self.root)
        self.assertEqual([call.args[0][1] for call in run.call_args_list], ["mcp", "mcp", "--server"])
        for call in run.call_args_list[1:]:
            env = call.kwargs["env"]
            self.assertNotIn("ASR_SERVER", env)
            self.assertEqual(env["UV_OFFLINE"], "1")

    def test_corrupt_media_download_is_not_executed_or_installed(self):
        def download(args, **kwargs):
            self.assertEqual(args[0], "curl")
            Path(args[args.index("-o") + 1]).write_bytes(b"invalid")

        with patch("shutil.which", side_effect=lambda name: name == "curl"), \
                patch("subprocess.run", side_effect=download):
            with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                self.runtime["media_tools"](self.root / "bin")
        self.assertEqual(list((self.root / "bin").iterdir()), [])

    def test_cuda_plan_pins_setup_and_propagates_failure(self):
        with patch("subprocess.check_output", return_value=b'{"device":"cuda"}'), \
                patch("subprocess.run", side_effect=subprocess.CalledProcessError(3, "setup")) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                self.runtime["local_setup"]("asr")
        run.assert_called_once_with(["asr", "setup"], check=True)
        self.assertEqual(os.environ["ASR_QWEN_DEVICE"], "cuda")

    def test_forced_cuda_cannot_switch_to_whisper(self):
        os.environ["ASR_QWEN_DEVICE"] = "cuda"
        with patch("subprocess.check_output", return_value=b'{"profiles":["native-meeting"]}'):
            with self.assertRaisesRegex(RuntimeError, "CUDA unavailable"):
                self.runtime["local_setup"]("asr")

    def test_gpu_verification_reads_the_transcript_in_an_isolated_store(self):
        def transcribe(cmd, **kwargs):
            if "-i" not in cmd and "-o" not in cmd:
                return
            env = kwargs["env"]
            self.assertEqual(env["ASR_OFFLINE"], "1")
            self.assertEqual(env["HF_HUB_OFFLINE"], "1")
            if cmd[0] == "asr":
                self.assertEqual(Path(env["ASR_TASK_DIRECTORY"]).parent, cmd[-1].parent)
                cmd[-1].write_text(json.dumps({"text": "", "settings": settings}))

        with patch("shutil.which", side_effect=lambda name: name), \
                patch("subprocess.check_output", return_value=b'{"device":"cuda"}'), \
                patch("subprocess.run", side_effect=transcribe):
            for settings in ({"model_device": "cpu"}, {"model_device": "cuda:0"},
                             {"model_device": "cuda:0", "cuda_runtime": "12.8", "generation_calls": 0}):
                with self.assertRaisesRegex(RuntimeError, "NVIDIA GPU"):
                    self.runtime["prepare"]("asr", "now", self.root)
            settings = {"model_device": "cuda:0", "cuda_runtime": "12.8", "generation_calls": 1}
            self.runtime["prepare"]("asr", "now", self.root)
