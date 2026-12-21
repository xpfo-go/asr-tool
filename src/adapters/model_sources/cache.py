"""Resolve verified immutable files. Only huggingface_hub writes the Hub cache."""

from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile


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


def valid(path, spec, stamps=None):
    size, digest = spec
    try:
        info = path.stat()
        if info.st_size != size or not path.is_file():
            return False
        if stamps:
            token = f"{info.st_dev}-{info.st_ino}-{info.st_mtime_ns}-{info.st_ctime_ns}"
            marker = stamps / digest
            if marker.exists() and marker.read_text() == token:
                return True
        if sha256(path) != digest:
            return False
        if stamps:
            stamps.mkdir(exist_ok=True, parents=True)
            marker.write_text(token)
        return True
    except (FileNotFoundError, OSError):
        return False


def candidates(model, name):
    if "repo" in model:
        snapshots = hub_cache() / ("models--" + model["repo"].replace("/", "--")) / "snapshots"
        yield snapshots / model["revision"] / name
        # Another revision can share exactly the pinned file bytes.
        if snapshots.is_dir():
            for child in snapshots.iterdir():
                if child.name != model["revision"]:
                    yield child / name
    yield cache_home() / "asr-tool/models" / model["files"][name][1] / name
    if "members" in model and "encoder.int8.onnx" in model["members"]:
        yield Path.home() / "Library/Application Support/asr-tool/x-asr" / name
    yield cache_home() / "whisper" / model.get("folder", "") / name


def lookup(model, name, stamps=None):
    return next((p for p in candidates(model, name) if valid(p, model["files"][name], stamps)), None)


def hub_download(repo, revision, files, *, force=False):
    if offline():
        raise RuntimeError("Offline mode prevents downloading missing weights")
    try:
        from huggingface_hub import hf_hub_download
    except ImportError:
        # Bootstrap a pinned Hub client without installing packages into the system Python.
        if not shutil.which("uv"):
            raise RuntimeError("Install uv or huggingface_hub to download from Hugging Face") from None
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
                            raise ValueError(f"Unexpected archive entry for {name}")
                        with archive.extractfile(member) as data, source.open("xb") as output:
                            shutil.copyfileobj(data, output)
                if not valid(source, spec):
                    raise ValueError(f"Checksum mismatch for {name}")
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
            raise RuntimeError(f"Offline. Missing or invalid model: {source} ({', '.join(missing)})")
        volume = hub_cache() if "repo" in model else directory
        volume.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(volume).free < size:
            raise RuntimeError(f"Insufficient space for {source} ({size} bytes)")
        print(f"Preparing {source} ({size / 1048576:.1f} MiB)", file=sys.stderr, flush=True)
        if "repo" in model:
            for name in missing:
                path = next(candidates(model, name))
                hub_download(model["repo"], model["revision"], [name], force=path.exists())
        else:
            external_download(model, directory)
    result = {}
    for name in model["files"]:
        path = lookup(model, name, stamps)
        if not path:
            raise ValueError(f"Missing or invalid model file: {name}")
        result[name] = path
    return result
