"""Resolve verified immutable files. Use huggingface_hub for all Hub downloads."""

from contextlib import contextmanager
import errno
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile


class PreparationError(RuntimeError):
    """Private worker exit codes shared with the native file task controller."""

    OFFLINE = 40
    SPACE = 41
    DOWNLOAD = 42
    VERIFY = 43
    ACCESS = 44
    RUNTIME = 45

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code

    @classmethod
    def from_os(cls, error):
        if error.errno == errno.ENOSPC:
            return cls(cls.SPACE, "Not enough space for the model or runtime.")
        if error.errno in (errno.EROFS, errno.EPERM, errno.EACCES):
            return cls(cls.ACCESS, "Cannot access the model cache or runtime directory.")
        return None


def cache_home():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache").expanduser()


def hub_cache():
    hf_home = Path(os.environ.get("HF_HOME") or cache_home() / "huggingface")
    return Path(os.environ.get("HF_HUB_CACHE") or os.environ.get("HUGGINGFACE_HUB_CACHE")
                or hf_home / "hub").expanduser()


def offline():
    return any(os.environ.get(name, "").upper() in {"1", "YES", "ON", "TRUE"}
               for name in ("HF_HUB_OFFLINE", "ASR_OFFLINE"))


@contextmanager
def locked(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / ".lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def sha256(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def valid(path, spec, stamps=None, *, readonly=False):
    size, digest = spec
    try:
        info = path.stat()
        if info.st_size != size or not path.is_file():
            return False
        if stamps:
            token = f"{info.st_dev}-{info.st_ino}-{info.st_mtime_ns}-{info.st_ctime_ns}"
            marker = stamps / digest
            if marker.is_file() and marker.read_bytes() == token.encode():
                return True
        if sha256(path) != digest:
            return False
        if stamps and not readonly:
            stamps.mkdir(exist_ok=True, parents=True)
            marker.write_text(token)
        return True
    except (FileNotFoundError, OSError):
        return False


def snapshot_dir(model):
    repo = "models--" + model["repo"].replace("/", "--")
    return hub_cache() / repo / "snapshots" / model["revision"]


def candidates(model, name):
    if "repo" in model:
        pinned = snapshot_dir(model)
        yield pinned / name
        snapshots = pinned.parent
        # Another revision can share exactly the pinned file bytes.
        if snapshots.is_dir():
            for child in snapshots.iterdir():
                if child.name != model["revision"]:
                    yield child / name
    yield cache_home() / "asr-tool/models" / model["files"][name][1] / name
    if "members" in model and "encoder.int8.onnx" in model["members"]:
        yield Path.home() / "Library/Application Support/asr-tool/x-asr" / name
    yield cache_home() / "whisper" / model.get("folder", "") / name


def lookup(model, name, stamps=None, *, readonly=False):
    return next((p for p in candidates(model, name)
                 if valid(p, model["files"][name], stamps, readonly=readonly)), None)


def inventory(models):
    """Inspect verified payloads and group missing bytes by filesystem, without creating paths."""
    weights, volumes = {}, {}
    home = cache_home() / "asr-tool"
    for key, model in models.items():
        root = hub_cache() if "repo" in model else home / "models"
        parent = next(p for p in (root.absolute(), *root.absolute().parents) if p.exists())
        device = parent.stat().st_dev
        if device not in volumes:
            volumes[device] = dict(caches=[], free_bytes=shutil.disk_usage(parent).free, missing_bytes=0)
        volume = volumes[device]
        if str(root) not in volume["caches"]:
            volume["caches"].append(str(root))
        missing, invalid = [], []
        for name in model["files"]:
            if not lookup(model, name, home / "verified", readonly=True):
                present = any(p.is_file() for p in candidates(model, name))
                (invalid if present else missing).append(name)
        needed = sum(model["files"][name][0] for name in missing + invalid)
        volume["missing_bytes"] += needed
        weights[key] = dict(ready=not needed, missing=missing, invalid=invalid,
                            missing_bytes=needed, total_bytes=sum(v[0] for v in model["files"].values()))
    return dict(weights=weights, volumes=list(volumes.values()),
                missing_bytes=sum(v["missing_bytes"] for v in volumes.values()),
                space_shortfall=any(v["missing_bytes"] > v["free_bytes"] for v in volumes.values()))


def hub_download(repo, revision, files, *, force=False):
    if offline():
        raise RuntimeError("Offline mode prevents downloading missing weights")
    try:
        from huggingface_hub import hf_hub_download
    except ImportError:
        # Bootstrap a pinned Hub client without installing packages into the system Python.
        if not shutil.which("uv"):
            raise PreparationError(PreparationError.RUNTIME, "Install uv or huggingface_hub to download from Hugging Face") from None
        command = ["uv", "run", "--no-project", "--with", "huggingface_hub==0.36.0",
                   "python", "-I", "-B", "-c",
                   "from huggingface_hub import hf_hub_download as get; import sys; "
                   "[get(sys.argv[1], f, revision=sys.argv[2], cache_dir=sys.argv[3], "
                   "force_download=sys.argv[4]=='1') for f in sys.argv[5:]]",
                   repo, revision, str(hub_cache()), str(int(force)), *files]
        subprocess.run(command, check=True)
    else:
        for name in files:
            hf_hub_download(repo, name, revision=revision, cache_dir=hub_cache(), force_download=force)


def external_download(model, directory):
    if offline():
        raise RuntimeError("Offline mode prevents downloading missing weights")
    partial = directory / (hashlib.sha256(model["url"].encode()).hexdigest() + ".part")
    subprocess.run(["curl", "-fL", "--proto", "=https", "--retry", "2", "--connect-timeout", "15",
                    "--max-time", "1800", "-C", "-", "-o", partial, model["url"]], check=True)
    # Never unpack an arbitrary archive tree into the user's cache.
    try:
        with tempfile.TemporaryDirectory(dir=directory) as temp:
            for name, spec in model["files"].items():
                source = partial
                if "members" in model:
                    source = Path(temp) / name
                    with tarfile.open(partial) as archive:
                        member = archive.getmember(model["members"][name])
                        if not member.isfile() or member.size != spec[0]:
                            raise PreparationError(PreparationError.VERIFY, f"Unexpected archive entry for {name}")
                        with archive.extractfile(member) as data, source.open("xb") as output:
                            shutil.copyfileobj(data, output)
                if not valid(source, spec):
                    raise PreparationError(PreparationError.VERIFY, f"Checksum mismatch for {name}")
                target = directory / spec[1] / name
                target.parent.mkdir(exist_ok=True)
                source.replace(target)
    finally:
        partial.unlink(missing_ok=True)


def resolve(model, directory, stamps):
    missing = [k for k in model["files"] if not lookup(model, k, stamps)]
    if missing:
        size = sum(model["files"][name][0] for name in missing)
        source = model.get("repo") or model["url"]
        if offline():
            raise PreparationError(PreparationError.OFFLINE,
                                   f"Offline. Missing or invalid model: {source} ({', '.join(missing)})")
        volume = hub_cache() if "repo" in model else directory
        volume.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(volume).free < size:
            raise PreparationError(PreparationError.SPACE, f"Insufficient space for {source} ({size} bytes)")
        print(f"Preparing {source} ({size / 1048576:.1f} MiB)", file=sys.stderr, flush=True)
        try:
            if "repo" in model:
                for index, name in enumerate(missing, 1):
                    print(f"[{index}/{len(missing)}] {name} ({model['files'][name][0] / 1048576:.1f} MiB)",
                          file=sys.stderr, flush=True)
                    path = next(candidates(model, name))
                    hub_download(model["repo"], model["revision"], [name], force=path.exists())
            else:
                external_download(model, directory)
        except PreparationError:
            raise
        except Exception as error:
            # Hub clients use different exception types. Keep their HTTP details out of task results.
            if isinstance(error, OSError) and (local := PreparationError.from_os(error)):
                raise local from error
            raise PreparationError(PreparationError.DOWNLOAD,
                                   f"Download failed for {source}. Check network access and retry.") from error
    result = {}
    for name in model["files"]:
        path = lookup(model, name, stamps)
        if not path:
            raise PreparationError(PreparationError.VERIFY, f"Missing or invalid model file: {name}")
        result[name] = path
    return result
