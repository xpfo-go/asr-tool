"""Offline import of asr-tool's verified legacy weights into pinned Hub snapshots."""

from contextlib import nullcontext
import hashlib
import os
from pathlib import Path
import tempfile

from .cache import cache_home, hub_cache, locked, snapshot_dir, valid


def _redirect(source, target):
    # Old installations and running workers can still open the original path.
    with tempfile.TemporaryDirectory(dir=source.parent) as temp:
        link = Path(temp) / "weight"
        try:
            link.symlink_to(target.absolute())
        except OSError:
            if os.name == "nt" and source.samefile(target):
                return  # Windows without symlink privileges already shares one inode.
            raise
        link.replace(source)


def _import_file(source, target, spec, dry_run):
    hub = hub_cache().resolve()
    if not target.parent.resolve().is_relative_to(hub):
        raise ValueError("snapshot directory points outside the Hub cache")
    if source.is_symlink() and not source.resolve().is_relative_to(hub):
        raise ValueError("legacy link points outside the Hub cache")
    if source.is_symlink() and target.is_file() and source.samefile(target):
        return False
    if not valid(source, spec):
        raise ValueError("invalid legacy file")
    exists = target.exists() or target.is_symlink()
    if exists:
        if not target.resolve().is_relative_to(hub) or not valid(target, spec):
            raise ValueError("conflicting Hub entry")
        if source.is_symlink() or (os.name == "nt" and source.samefile(target)):
            return False
    else:
        parent = next(p for p in target.parents if p.exists())
        if parent.stat().st_dev != source.stat().st_dev:
            raise ValueError("different filesystems, kept the original")
        if not dry_run:
            # Hub supports regular snapshot files. No invented ETags, refs or
            # writes to shared blobs. link() publishes atomically without clobbering.
            target.parent.mkdir(parents=True, exist_ok=True)
            os.link(source.resolve(strict=True), target)
            if not source.samefile(target) or not valid(target, spec):
                raise ValueError("could not verify imported snapshot")
    if not dry_run and not source.is_symlink():
        _redirect(source, target)
    return True


def migrate(models, *, dry_run):
    home = cache_home() / "asr-tool"
    store = home / "models"
    report = dict(hub=str(hub_cache()), dry_run=dry_run, files=0, unique_bytes=0, errors=[])
    if not store.is_dir():
        return report
    seen = set()
    for key, model in models.items():
        if "repo" not in model:
            continue
        if not any((store / spec[1] / name).is_file() for name, spec in model["files"].items()):
            continue
        lock_id = hashlib.sha256(model["repo"].encode()).hexdigest()
        with nullcontext() if dry_run else locked(home / "locks" / lock_id):
            for name, spec in model["files"].items():
                source = store / spec[1] / name
                if not source.is_file():
                    continue
                try:
                    if not source.parent.resolve().is_relative_to(store.resolve()):
                        raise ValueError("redirected legacy directory")
                    if _import_file(source, snapshot_dir(model) / name, spec, dry_run):
                        report["files"] += 1
                        if spec[1] not in seen:
                            report["unique_bytes"] += spec[0]
                            seen.add(spec[1])
                except (ValueError, OSError) as exc:
                    report["errors"].append(dict(model=key, file=name, reason=str(exc)))
    return report
