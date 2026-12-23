"""Legacy imports use real files and never contact the Hub."""

import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.adapters.model_sources import cache, migration


class CacheMigrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "缓存 test"
        env = patch.dict(os.environ, XDG_CACHE_HOME=str(self.root), ASR_OFFLINE="1",
                         HF_HUB_CACHE=str(self.root / "custom hub"))
        env.start()
        self.addCleanup(env.stop)
        self.data = b"one shared weight"
        self.digest = hashlib.sha256(self.data).hexdigest()
        self.name = "nested/model.bin"
        self.model = dict(repo="example/test", revision="1" * 40,
                          files={self.name: [len(self.data), self.digest]})
        self.models = {"one": self.model}
        self.old = self.root / "asr-tool/models" / self.digest / self.name
        self.target = cache.snapshot_dir(self.model) / self.name
        self.old.parent.mkdir(parents=True)
        self.old.write_bytes(self.data)

    def test_offline_shared_snapshot_and_idempotent_retry(self):
        self.models["two"] = dict(self.model, repo="example/other")
        before = set(self.root.rglob("*"))
        plan = migration.migrate(self.models, dry_run=True)
        self.assertEqual(set(self.root.rglob("*")), before)
        self.assertEqual(plan["unique_bytes"], len(self.data))
        self.assertEqual(plan["files"], 2)
        self.assertFalse(self.old.is_symlink())
        with patch.object(cache, "hub_download", side_effect=AssertionError):
            report = migration.migrate(self.models, dry_run=False)
            self.assertEqual(report, dict(plan, dry_run=False))
            for model in self.models.values():
                target = cache.snapshot_dir(model) / self.name
                self.assertTrue(target.samefile(self.old))
                self.assertEqual(cache.lookup(model, self.name), target)
                self.assertFalse(target.is_symlink())
        self.assertEqual(self.old.read_bytes(), self.data)
        if os.name != "nt":
            self.assertTrue(self.old.is_symlink())
        self.assertEqual(migration.migrate(self.models, dry_run=False)["files"], 0)

    def test_corrupt_source_and_existing_target_are_preserved(self):
        bad = b"?" * len(self.data)
        self.old.write_bytes(bad)
        self.assertTrue(migration.migrate(self.models, dry_run=False)["errors"])
        self.assertFalse(self.target.exists())
        self.old.write_bytes(self.data)
        self.target.parent.mkdir(parents=True)
        self.target.write_bytes(bad)
        self.assertTrue(migration.migrate(self.models, dry_run=False)["errors"])
        self.assertEqual(self.target.read_bytes(), bad)
        self.assertFalse(self.old.is_symlink())
        self.assertEqual(self.old.read_bytes(), self.data)

    def test_non_hub_and_absent_files_are_ignored(self):
        external = dict(url="https://example.org/archive", files=self.model["files"])
        self.assertEqual(migration.migrate({"external": external}, dry_run=False)["files"], 0)
        self.assertTrue(self.old.is_file())
        self.old.unlink()
        self.assertEqual(migration.migrate(self.models, dry_run=False)["files"], 0)
        self.assertFalse(cache.hub_cache().exists())

    def test_unavailable_hardlinks_never_trigger_a_copy(self):
        with patch.object(migration.os, "link", side_effect=OSError("unsupported")):
            report = migration.migrate(self.models, dry_run=False)
        self.assertTrue(report["errors"])
        self.assertFalse(self.target.exists())
        self.assertFalse(self.old.is_symlink())
        self.assertEqual(self.old.read_bytes(), self.data)

    def test_resume_after_publishing_before_redirect(self):
        with patch.object(migration, "_redirect", side_effect=OSError("interrupted")):
            self.assertTrue(migration.migrate(self.models, dry_run=False)["errors"])
        self.assertFalse(self.old.is_symlink())
        self.assertTrue(self.target.samefile(self.old))
        self.assertFalse(migration.migrate(self.models, dry_run=False)["errors"])
        self.assertEqual(self.old.read_bytes(), self.data)

    @unittest.skipIf(os.name == "nt", "symlinks may require extra privileges")
    def test_do_not_follow_redirected_snapshot_directory(self):
        outside = self.root / "other"
        outside.mkdir()
        self.target.parent.parent.mkdir(parents=True)
        self.target.parent.symlink_to(outside)
        self.assertTrue(migration.migrate(self.models, dry_run=False)["errors"])
        self.assertFalse(self.target.exists())
        self.assertFalse(self.old.is_symlink())
