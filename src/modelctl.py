"""Model preparation is a separate process which never receives audio or transcripts."""

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
import platform
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from adapters.model_sources.cache import PreparationError, cache_home, hub_cache, inventory, locked, lookup, offline, resolve
from adapters.model_sources.migration import migrate
from domains.models.catalog import LOCATIONS, MODELS, PROFILES, required

ROOT = Path(__file__).resolve().parent


def publish_link(source, target):
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if target.exists() and os.path.samefile(source, target):
        return
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        link = Path(tmp) / target.name
        try:
            link.symlink_to(source.absolute(), target_is_directory=source.is_dir())
        except OSError:
            if os.name != "nt" or source.is_dir():
                raise
            os.link(source, link)
        link.replace(target)


def development_root():
    for directory in ROOT.parents:
        if directory.name == "build" and (directory.parent / "tools/dev").is_file():
            return directory.parent
    if ROOT.name == "src" and (ROOT.parent / "tools/dev").is_file():
        return ROOT.parent
    return None


def mlx_runtime_path():
    project = development_root()
    parent = project / ".venv" if project else Path.home() / "Library/Application Support/asr-tool/runtimes"
    return parent / "mlx-0.32.5-audio-0.6.12"


def mlx_runtime():
    runtime = mlx_runtime_path()
    python = runtime / "bin/python"
    if not python.is_file():
        if offline():
            raise PreparationError(PreparationError.OFFLINE, "Missing MLX runtime. Prepare transcription online first.")
        if sys.platform != "darwin" or os.uname().machine != "arm64":
            raise RuntimeError("MLX speech recognition requires Apple Silicon")
        if not shutil.which("uv"):
            raise PreparationError(PreparationError.RUNTIME, "Install uv to prepare the MLX runtime")
        runtime.parent.mkdir(parents=True, exist_ok=True)
        with locked(runtime.parent):
            if not python.is_file():
                with tempfile.TemporaryDirectory(dir=runtime.parent) as tmp:
                    env = Path(tmp) / "env"
                    subprocess.run(["uv", "venv", "--relocatable", "--python", "3.12", env], check=True)
                    subprocess.run(["uv", "pip", "install", "--python", env / "bin/python",
                                    "mlx==0.32.5", "mlx-audio==0.6.12"], check=True)
                    subprocess.run([env / "bin/python", "-I", "-B", "-c", "import mlx.core, mlx_audio"], check=True)
                    env.rename(runtime)
    return runtime


def workers(view, group):
    destination = view / group
    try:
        publish_link(mlx_runtime(), destination / "venv")
    except subprocess.CalledProcessError as error:
        raise PreparationError(PreparationError.RUNTIME, "Could not install the MLX runtime.") from error
    workers = ROOT / "adapters/recognition/qwen"
    target = destination / "asr"
    target.mkdir(parents=True, exist_ok=True)
    for source in [*workers.glob("*.py"), ROOT / "domains/transcripts/paragraph_audio.py"]:
        installed = target / source.name
        if installed.is_file() and installed.read_bytes() == source.read_bytes():
            continue
        with tempfile.TemporaryDirectory(dir=target) as tmp:
            staged = Path(tmp) / source.name
            shutil.copyfile(source, staged)
            staged.replace(installed)


def resource_view():
    key = ROOT / "resource.key"
    if key.is_file():
        digest = key.read_text().strip()
    else:
        # A source checkout has no generated CMake resource.key. Keep source
        # workers separate from installed packages, and reuse the same weights.
        digest = "source-" + hashlib.sha256(os.fsencode(ROOT)).hexdigest()
    project = development_root()
    return (project / "build/cache/views" if project else cache_home() / "asr-tool/views") / digest


def inspect_installation(profiles, keys, *, doctor):
    report = inventory({key: MODELS[key] for key in keys})
    for key, weight in report["weights"].items():
        weight["source"] = MODELS[key].get("repo") or MODELS[key]["url"]
    tools = {name: bool(shutil.which(name)) for name in ("uv", "ffmpeg", "ffprobe", "curl")}
    runtime = "not_required"
    if set(keys) & {"qwen", "live-qwen", "cohere-2-q8"}:
        python = mlx_runtime_path() / "bin/python"
        if sys.platform != "darwin" or platform.machine() != "arm64":
            runtime = "unsupported"
        elif not python.is_file():
            runtime = "missing"
        elif not doctor:
            runtime = "present"
        else:
            try:
                check = subprocess.run([python, "-I", "-B", "-c",
                                        "import mlx.core, mlx_audio; from importlib.metadata import version; "
                                        "assert version('mlx')=='0.32.5' and version('mlx-audio')=='0.6.12'"],
                                       timeout=20, capture_output=True)
                runtime = "ready" if check.returncode == 0 else "broken"
            except (OSError, subprocess.TimeoutExpired):
                runtime = "broken"
    actions = []
    missing = [MODELS[key] for key, state in report["weights"].items() if not state["ready"]]
    blockers = []
    if any("repo" in model for model in missing) and not tools["uv"] and not importlib.util.find_spec("huggingface_hub"):
        blockers.append("Install uv or huggingface_hub to download models.")
    if any("url" in model for model in missing) and not tools["curl"]:
        blockers.append("Install curl to download external models.")
    if runtime == "missing" and not tools["uv"]:
        blockers.append("Install uv for the MLX runtime.")
    actions.extend(blockers)
    if runtime == "unsupported":
        actions.append("Choose native on this platform. MLX requires Apple Silicon.")
    if runtime == "broken":
        actions.append("Check the pinned MLX environment at " + str(mlx_runtime_path()))
    if report["space_shortfall"]:
        actions.append("Free space on the affected cache volume before downloading.")
    if runtime != "unsupported" and (report["missing_bytes"] or runtime == "missing"):
        if offline():
            actions.append("Allow network access for preparation or select an existing shared cache.")
        actions.append("asr-tool models repair " + " ".join(profiles))
    if not (tools["ffmpeg"] and tools["ffprobe"]):
        actions.append("Install FFmpeg including ffprobe for media decoding and playback.")
    report.update(profiles=profiles, blockers=blockers, offline=offline(), tools=tools, mlx=runtime, actions=actions,
                  needs_download=bool(report["missing_bytes"] or runtime == "missing"))
    if doctor:
        report["ready"] = not actions
    return report


def _install_models(cache, view, keys, *, track_usage=False):
    for key in keys:
        model = MODELS[key]
        # A new multi-GB download must not block a different, cached recognizer.
        # URL archives share a resumable file, even across different profiles.
        origin = model.get("url") or model["repo"]
        lock_id = hashlib.sha256(origin.encode()).hexdigest()
        with locked(cache / "locks" / lock_id):
            target = view / LOCATIONS.get(key, "native") / model.get("folder", "")
            for name, source in resolve(model, cache / "models", cache / "verified").items():
                publish_link(source, target / name)
            if key == "cohere-2-q8":
                publish_link(mlx_runtime(), view / "cohere-2-q8/venv")
            elif key == "qwen":
                workers(view, "qwen")
            elif key == "live-qwen":
                workers(view, "qwen-live")
            # Report successful preparation separately from use during recognition.
            if track_usage:
                usage = cache / "usage"
                try:
                    usage.mkdir(parents=True, exist_ok=True)
                    (usage / key).touch()
                except OSError:
                    pass


def main():
    if sys.argv[1:2] == ["--cli"]:
        from apps.cli.setup import main as setup
        raise SystemExit(setup(sys.argv[2], sys.argv[3:], inspect_installation, required))
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["list", "status", "verify", "path", "clean", "download", "ensure",
                                            "doctor", "plan", "repair", "migrate", "inventory", "use"])
    parser.add_argument("profiles", nargs="*")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_intermixed_args()
    if args.dry_run and args.action not in {"clean", "download", "ensure", "repair", "plan", "migrate"}:
        parser.error("--dry-run requires clean, download, ensure, repair, plan or migrate")
    if args.offline:
        os.environ["ASR_OFFLINE"] = "1"
    cache = cache_home() / "asr-tool"
    view = resource_view()
    if args.action == "path":
        print(json.dumps(dict(hub=str(hub_cache()), models=str(cache / "models"), view=str(view),
                              resources=str(ROOT))))
        return
    if args.action == "clean":
        if not args.dry_run:
            parser.error("Shared weights are protected. Use clean --dry-run for an inventory.")
        for path in sorted((cache / "models").glob("*/*")):
            if path.is_file() and not path.is_symlink():
                print(path.stat().st_size, path)
        return
    if args.action == "inventory":
        keys = required(args.profiles or list(MODELS))
        report = inventory({k: MODELS[k] for k in keys})
        for key, item in report["weights"].items():
            marker = cache / "usage" / key
            used = datetime.fromtimestamp(marker.stat().st_mtime, timezone.utc).isoformat() if marker.is_file() else None
            item.update(profiles=[p for p, members in PROFILES.items() if key in members] or [key],
                        source=MODELS[key].get("repo") or MODELS[key].get("url"), last_used=used)
        print(json.dumps(report, indent=2))
        return
    if args.action == "list":
        print(json.dumps(PROFILES, indent=2))
        return
    if args.action == "migrate":
        keys = required(args.profiles or list(MODELS))
        report = migrate({key: MODELS[key] for key in keys}, dry_run=args.dry_run)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if report["errors"]:
            raise SystemExit(3)
        return
    profiles = args.profiles or ["basic"]
    if args.action == "doctor" and not args.profiles:
        apple = sys.platform == "darwin" and platform.machine() == "arm64"
        profiles = ["transcription" if apple else "native"]
    if args.action in ("status", "verify") and not args.profiles:
        profiles = list(MODELS)
    keys = required(profiles)
    if args.dry_run or args.action in ("plan", "doctor"):
        report = inspect_installation(profiles, keys, doctor=args.action == "doctor")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if args.action == "doctor" and not report["ready"]:
            raise SystemExit(3)
        return
    if args.action in ("status", "verify"):
        missing = []
        for key in keys:
            model = MODELS[key]
            stamps = cache / "verified" if args.action == "status" else None
            ok = all(lookup(model, name, stamps) for name in model["files"])
            print(key, "ready" if ok else "missing or invalid", sum(f[0] for f in model["files"].values()))
            if not ok:
                missing.append(key)
        if missing and args.action == "verify":
            raise SystemExit(3)
        return
    _install_models(cache, view, keys, track_usage=args.action == "use")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        failure = error if isinstance(error, PreparationError) else None
        if isinstance(error, OSError):
            failure = PreparationError.from_os(error)
        print(f"Model preparation failed: {failure or error}", file=sys.stderr)
        sys.exit(failure.code if failure else 3)
