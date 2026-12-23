"""No weight downloads or machine-specific paths in this suite."""

import hashlib
import json
import subprocess
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from lab.datasets import catalog
from src.adapters.model_sources import cache
from src.domains.models.catalog import MODELS, PROFILES, required


class ResourceCacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "缓存 dir"
        env = patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.root), "ASR_OFFLINE": "1",
                                      "HF_HUB_CACHE": "", "HUGGINGFACE_HUB_CACHE": "",
                                      "HF_HOME": "", "ASR_LAB_HOME": ""})
        env.start()
        self.addCleanup(env.stop)
        self.payload = b"reference bytes"
        self.name = "model.bin"
        self.sha = hashlib.sha256(self.payload).hexdigest()
        self.model = dict(repo="example/weights", revision="pinned",
                          files={self.name: [len(self.payload), self.sha]})
        self.store = self.root / "asr-tool/models"
        self.stamps = self.root / "verified"

    def put(self, path, data=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.payload if data is None else data)
        return path

    def test_cache_override_and_other_revision(self):
        self.assertEqual(cache.hub_cache(), self.root / "huggingface/hub")
        os.environ["HF_HOME"] = str(self.root / "custom")
        self.assertEqual(cache.hub_cache(), self.root / "custom/hub")
        os.environ["HF_HUB_CACHE"] = str(self.root / "hub")
        path = self.put(self.root / "hub/models--example--weights/snapshots/other" / self.name)
        self.put(self.store / self.sha / self.name)
        self.assertEqual(cache.resolve(self.model, self.store, self.stamps)[self.name], path)
        self.assertTrue(cache.valid(path, self.model["files"][self.name], self.stamps))
        path.write_bytes(b"x" * len(self.payload))
        self.assertFalse(cache.valid(path, self.model["files"][self.name], self.stamps))
        self.assertEqual(cache.lookup(self.model, self.name), self.store / self.sha / self.name)

    def test_inventory_distinguishes_absent_damaged_and_verified_without_writes(self):
        models = {"demo": self.model}
        def inspect():
            return cache.inventory(models)["weights"]["demo"]
        self.assertEqual(inspect()["missing"], [self.name])
        self.assertFalse(self.root.exists())
        path = self.put(next(cache.candidates(self.model, self.name)), b"x" * len(self.payload))
        self.assertEqual(inspect()["invalid"], [self.name])
        self.put(path)
        self.assertTrue(inspect()["ready"])
        self.assertFalse((self.root / "asr-tool").exists())

    def test_inventory_sums_missing_bytes_on_shared_volume(self):
        external = dict(url="https://example.com/file", files={"file": [5, "a" * 64]})
        with patch.object(cache.shutil, "disk_usage") as space:
            space.return_value.free = len(self.payload)
            report = cache.inventory(dict(hub=self.model, external=external))
        self.assertTrue(report["space_shortfall"])
        self.assertEqual(len(report["volumes"]), 1)
        self.assertEqual(report["missing_bytes"], len(self.payload) + 5)

    def test_dry_run_is_read_only_even_with_flags_before_profile(self):
        command = [sys.executable, "-B", Path(__file__).resolve().parents[2] / "src/modelctl.py"]
        for args in (["download", "--dry-run", "transcription"], ["repair", "qwen", "--dry-run"],
                     ["plan", "qwen"], ["ensure", "qwen", "--dry-run"], ["doctor", "qwen"]):
            result = subprocess.run([*command, *args], capture_output=True)
            self.assertEqual(result.returncode, 3 if args[0] == "doctor" else 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertTrue(report["offline"])
            self.assertGreater(report["missing_bytes"], 0)
            self.assertFalse(report["weights"]["qwen"]["ready"])
            self.assertFalse(self.root.exists())

    def test_offline_missing_and_corrupt_stop_before_network(self):
        self.put(next(cache.candidates(self.model, self.name)), b"wrong")
        with patch.object(cache, "hub_download") as download:
            with self.assertRaisesRegex(RuntimeError, "Offline"):
                cache.resolve(self.model, self.store, self.stamps)
            download.assert_not_called()

    def test_fetch_once_then_reuse_without_network(self):
        os.environ.update(ASR_OFFLINE="0", HF_HUB_OFFLINE="0")
        def fetch(repo, revision, files, **kwargs):
            self.put(next(cache.candidates(self.model, self.name)))
        with patch.object(cache, "hub_download", side_effect=fetch) as download:
            for _ in range(2):
                cache.resolve(self.model, self.store, self.stamps)
            download.assert_called_once_with("example/weights", "pinned", [self.name], force=False)

    def test_download_failures_have_distinct_recovery_reasons(self):
        os.environ.update(ASR_OFFLINE="0", HF_HUB_OFFLINE="0")
        failure = cache.PreparationError
        for cause, expected in [(RuntimeError("private URL"), failure.DOWNLOAD),
                                (PermissionError(13, "private path"), failure.ACCESS),
                                (OSError(28, "disk full"), failure.SPACE),
                                (None, failure.VERIFY)]:
            with self.subTest(expected=expected), patch.object(cache, "hub_download", side_effect=cause):
                with self.assertRaises(failure) as caught:
                    cache.resolve(self.model, self.store, self.stamps)
                self.assertEqual(caught.exception.code, expected)
                self.assertNotIn("private", str(caught.exception))

    def test_model_preparation_locks_by_download_origin(self):
        with patch.object(sys, "path", [str(Path(__file__).resolve().parents[2] / "src"), *sys.path]):
            import modelctl
        sources = {"first": {"repo": "a"}, "second": {"repo": "b"},
                   "archive": {"url": "https://example.com/model.tar"},
                   "same": {"url": "https://example.com/model.tar"}}
        with patch.object(modelctl, "MODELS", sources), patch.object(
            modelctl, "required", return_value=list(sources)), \
                patch.object(modelctl, "locked") as lock, patch.object(modelctl, "resolve", return_value={}), \
                patch.object(sys, "argv", ["modelctl", "ensure"]):
            modelctl.main()
        paths = [call.args[0] for call in lock.call_args_list]
        self.assertEqual(len(set(paths[:3])), 3)
        self.assertEqual(paths[2], paths[3])

    def test_required_profiles_and_dataset_metadata(self):
        self.assertEqual(set(required(PROFILES)) | {"x-asr"}, set(MODELS))
        self.assertEqual(catalog.workspace(), Path(__file__).resolve().parents[2] / "datasets")
        os.environ["ASR_LAB_HOME"] = str(self.root)
        self.assertEqual(catalog.workspace(), self.root.resolve())
        self.assertEqual(set(catalog.DATASETS), {"alimeeting", "ami", "ascend", "controls", "fleurs"})
        for url, digest in catalog.SOURCES.values():
            self.assertTrue(url.startswith("https://"))
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
        for model in MODELS.values():
            if "repo" in model:
                self.assertRegex(model["revision"], r"^[0-9a-f]{40}$")
            for size, digest in model["files"].values():
                self.assertGreater(size, 0)
                self.assertRegex(digest, r"^[0-9a-f]{64}$")
