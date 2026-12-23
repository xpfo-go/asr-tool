"""Exercise automatic model routing without installing PyTorch or downloading weights."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
import portable_qwen as launcher
from domains.models.portable import GIB, select


class Routing(unittest.TestCase):
    def choose(self, ram, *free, **options):
        return select({"available_bytes": ram * GIB}, [n * GIB for n in free], **options)

    def test_cpu_budgets(self):
        self.assertEqual(self.choose(12).model, "qwen-1.7b")
        self.assertEqual(self.choose(6).model, "qwen-0.6b")
        self.assertEqual(self.choose(12, 2).device, "cpu")
        for hardware in ({}, {"memory_bytes": 32 * GIB}, {"memory_bytes": 4 * GIB, "available_bytes": 16 * GIB}):
            with self.assertRaises(RuntimeError):
                select(hardware, [])

    def test_gpu_budgets(self):
        self.assertEqual(self.choose(8, 1, 6).model, "qwen-1.7b")
        self.assertEqual(self.choose(4, 6).model, "qwen-0.6b")
        self.assertEqual(self.choose(16, 3, 3).model, "qwen-0.6b")
        self.assertEqual(self.choose(16, 9, device="cpu").device, "cpu")
        with self.assertRaises(RuntimeError):
            self.choose(16, 2, device="cuda")
        with self.assertRaises(RuntimeError):
            self.choose(6, 3, size="1.7b")
        with self.assertRaises(ValueError):
            self.choose(16, device="unknown")

    def test_quality_preferences_respect_budgets(self):
        with patch.object(launcher, "offline", return_value=False), patch.object(launcher, "gpu_memory", return_value=[4 * GIB]):
            hardware = {"available_bytes": 16 * GIB}
            self.assertEqual(launcher.choose_profile(hardware, "auto", "auto").device, "cuda")
            full = launcher.choose_profile(hardware, "auto", "auto", accurate=True)
            self.assertEqual((full.device, full.model), ("cpu", "qwen-1.7b"))
            limited = launcher.choose_profile(hardware, "auto", "cuda", accurate=True)
            self.assertEqual(limited.model, "qwen-0.6b")
            small = launcher.choose_profile(hardware, "0.6b", "cpu")
            self.assertEqual(small.model, "qwen-0.6b")

    def test_resident_does_not_need_two_copies_of_the_weights(self):
        with patch.dict(os.environ, ASR_INTERNAL_WARM="cuda:qwen-1.7b", ASR_INTERNAL_RESIDENT="fixture"), \
                patch.object(launcher, "gpu_memory", return_value=[GIB]):
            hardware = {"available_bytes": 4 * GIB}
            current = launcher.choose_profile(hardware, "auto", "auto")
            self.assertEqual((current.model, current.reason), ("qwen-1.7b", "resident"))
            with self.assertRaises(RuntimeError):
                launcher.choose_profile(hardware, "0.6b", "cuda")
            with self.assertRaises(RuntimeError):
                launcher.choose_profile(dict(hardware, memory_pressure="critical"), "auto", "cuda")

    def test_visible_device_filter(self):
        with patch.object(subprocess, "check_output", return_value="0, GPU-x, 1024\n1, GPU-y, 8192\n"):
            for visible, expected in (("", []), ("-1", []), ("1", [8 * GIB]), ("GPU-x", [GIB])):
                with patch.dict(os.environ, CUDA_VISIBLE_DEVICES=visible):
                    self.assertEqual(launcher.gpu_memory(), expected)

    def test_offline_reuses_smaller_weights(self):
        def cached(model, *_):
            return "0.6B" in model["repo"]

        with patch.dict(os.environ, ASR_OFFLINE="1"), patch.object(launcher, "lookup", side_effect=cached), \
                patch.object(launcher, "interpreter", return_value=Path(__file__)):
            hardware = {"available_bytes": 24 * GIB}
            self.assertEqual(launcher.choose_profile(hardware, "auto", "cpu").model, "qwen-0.6b")
            with self.assertRaises(RuntimeError):
                launcher.choose_profile(hardware, "1.7b", "cpu")

    def test_offline_runtime_never_bootstraps(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, ASR_OFFLINE="1"), \
                patch.object(launcher, "runtime_path", return_value=Path(tmp)), patch.object(subprocess, "run") as run:
            with self.assertRaises(RuntimeError):
                launcher.prepare_runtime("cpu")
            run.assert_not_called()

    def test_registry(self):
        for size in ("0.6b", "1.7b"):
            model = launcher.MODELS["qwen-" + size]
            self.assertEqual(model["repo"], "Qwen/Qwen3-ASR-" + size.upper() + "-hf")
            self.assertRegex(model["revision"], "^[a-f0-9]{40}$")
            self.assertIn("processor_config.json", model["files"])
            self.assertIn("model.safetensors", model["files"])
            for length, digest in model["files"].values():
                self.assertGreater(length, 0)
                self.assertRegex(digest, "^[a-f0-9]{64}$")


if __name__ == "__main__":
    unittest.main()
