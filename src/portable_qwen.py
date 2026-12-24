"""Prepare verified weights and a device-specific environment before starting offline inference."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from adapters.model_sources.cache import PreparationError, cache_home, locked, lookup, offline
from domains.models.catalog import MODELS
from domains.models.portable import Choice, select
from modelctl import ROOT, development_root, resource_view


def gpu_memory():
    if os.getenv("CUDA_VISIBLE_DEVICES") in ("", "-1"):
        return []
    try:
        output = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=index,uuid,memory.free", "--format=csv,noheader,nounits"],
            text=True, timeout=4, stderr=subprocess.DEVNULL)
        visible = os.getenv("CUDA_VISIBLE_DEVICES", "").split(",")
        rows = ([field.strip() for field in row.split(",")] for row in output.splitlines())
        return [int(mib) * 1024**2 for index, uuid, mib in rows
                if visible == [""] or index in visible or uuid in visible]
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def runtime_path(device):
    project = development_root()
    base = project / ".venv" if project else cache_home() / "asr-tool/runtimes"
    return base / ("transformers-5.27.1-torch-2.10.0-" + device)


def interpreter(root):
    return root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def prepare_runtime(device):
    root = runtime_path(device)
    python = interpreter(root)
    if python.is_file():
        return python
    if offline() or not shutil.which("uv"):
        raise PreparationError(PreparationError.OFFLINE if offline() else PreparationError.RUNTIME,
                               "Install uv and prepare the Qwen runtime online first.")
    with locked(root.parent):
        if python.is_file():
            return python
        with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
            stage = Path(tmp) / "runtime"
            command = ["uv", "venv", "--relocatable", "--python", "3.12", stage]
            subprocess.run(command, check=True)
            backend = "cu128" if device == "cuda" else "cpu"
            subprocess.run(["uv", "pip", "install", "--python", interpreter(stage), "--torch-backend", backend,
                            "torch==2.10.0", "transformers==5.27.1", "numpy>=1.26,<3"], check=True)
            subprocess.run([interpreter(stage), "-I", "-B", "-c",
                            "from transformers import Qwen3ASRForConditionalGeneration, Qwen3ASRProcessor"],
                           check=True)
            stage.rename(root)
    return python


def ensure_runtime(device):
    try:
        return prepare_runtime(device)
    except subprocess.SubprocessError as error:
        raise PreparationError(PreparationError.RUNTIME, "Could not install the Qwen runtime.") from error


def runtime_inventory(device):
    """Inspect installed workers without importing torch in the launcher or choosing a GPU."""
    inventory = {}
    for backend in ("cpu", "cuda") if device == "auto" else (device,):
        python = interpreter(runtime_path(backend))
        if not python.is_file():
            continue
        probe = """
import json, sys, torch, transformers
devices = []
if sys.argv[1] == 'cuda':
    for index in range(torch.cuda.device_count()):
        props = torch.cuda.get_device_properties(index)
        devices.append(dict(index=index, name=props.name, total_bytes=props.total_memory,
                            uuid=str(getattr(props, 'uuid', ''))))
print(json.dumps(dict(python=sys.version, torch=torch.__version__, transformers=transformers.__version__,
                      cuda=torch.version.cuda, devices=devices)))
"""
        inventory[backend] = json.loads(subprocess.check_output(
            [python, "-I", "-B", "-c", probe, backend], timeout=60))
    return inventory


def choose_profile(hardware, size, device, accurate=False):
    # A live worker already holds its weights. Requiring room for a second copy
    # would send the next request to a different device after a successful warmup.
    warm = os.getenv("ASR_INTERNAL_WARM", "")
    if os.getenv("ASR_INTERNAL_RESIDENT") and warm in (
            "cuda:qwen-0.6b", "cuda:qwen-1.7b", "cpu:qwen-0.6b", "cpu:qwen-1.7b"):
        backend, model = warm.split(":")
        if (device in ("auto", backend) and size in ("auto", model[5:])
                and hardware.get("memory_pressure") != "critical"):
            return Choice(model, backend, "resident")
    free = gpu_memory() if device != "cpu" else []
    choice = select(hardware, free, size, device)
    if accurate and size == "auto" and choice.model != "qwen-1.7b":
        try:
            choice = select(hardware, free, "1.7b", device)
        except RuntimeError:
            pass
    if not offline():
        return choice

    # An offline restart may have more available RAM than the previous run.
    # Prefer an installed smaller model over requesting an unavailable download.
    for backend in dict.fromkeys([choice.device, "cpu"] if device == "auto" else [device]):
        if not interpreter(runtime_path(backend)).is_file():
            continue
        for candidate in (("1.7b", "0.6b") if size == "auto" else (size,)):
            try:
                current = select(hardware, free, candidate, backend)
            except RuntimeError:
                continue
            model = MODELS[current.model]
            stamps = cache_home() / "asr-tool/verified"
            if all(lookup(model, name, stamps) for name in model["files"]):
                return current
    raise PreparationError(PreparationError.OFFLINE, "No compatible cached Qwen model and runtime. "
                           "Run asr-tool models download portable online.")


def main():
    binary, *args = sys.argv[1:]
    hardware = json.loads(subprocess.check_output([binary, "hardware", "--host-only"]))
    device = os.environ.get("ASR_QWEN_DEVICE", "auto")
    size = os.environ.get("ASR_QWEN_SIZE", "auto")
    if "--fast" in args:
        args.remove("--fast")
        size = "0.6b"
    accurate = "--accurate" in args or os.getenv("ASR_INTERNAL_QUALITY") == "accurate"
    if "--accurate" in args:
        args.remove("--accurate")
    choice = choose_profile(hardware, size, device, accurate)
    if args == ["--probe"]:
        return 0 if interpreter(runtime_path(choice.device)).is_file() or shutil.which("uv") else 3
    if args == ["--plan"]:
        plan = dict(**vars(choice), runtime_ready=interpreter(runtime_path(choice.device)).is_file(),
                    weight_bytes=sum(v[0] for v in MODELS[choice.model]["files"].values()))
        if os.getenv("ASR_BENCH_INVENTORY") == "1":
            plan["runtimes"] = runtime_inventory(device)
        print(json.dumps(plan))
        return 0
    try:
        python = ensure_runtime(choice.device)
        if choice.device == "cuda" and choice.reason != "resident":
            subprocess.run([python, "-I", "-B", "-c",
                            "import torch,sys; sys.exit(0 if torch.cuda.is_available() else 1)"],
                           timeout=45, check=True)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        if choice.device != "cuda" or device != "auto":
            raise
        print("CUDA runtime unavailable. Trying Qwen on CPU.", file=sys.stderr)
        choice = choose_profile(hardware, size, "cpu")
        python = ensure_runtime(choice.device)
    profiles = [choice.model]
    if args != ["--prepare"] and args[args.index("--language") + 1] == "zh-en":
        profiles.append("stream")
    status = subprocess.call([binary, "models", "ensure" if args == ["--prepare"] else "use", *profiles])
    if status:
        return status
    if args == ["--prepare"]:
        return 0
    model = MODELS[choice.model]
    view = resource_view()
    env = dict(os.environ, ASR_NATIVE_HOME=str(view / "native"), HF_HUB_OFFLINE="1",
               TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false")
    worker = ROOT / "adapters/recognition/qwen/transformers_task.py"
    cmd = [python, "-X", "utf8", "-E", "-s", "-B", worker, binary, *args, "-m", view / choice.model,
           "--model-id", model["repo"] + "@" + model["revision"], "--device", choice.device,
           "--requested", device, "--reason", choice.reason, "--threads", str(hardware["logical_cpus"])]
    if os.name == "nt":
        return subprocess.call(cmd, env=env)
    os.execve(python, cmd, env)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Qwen preparation failed: {error}", file=sys.stderr)
        if isinstance(error, PreparationError):
            sys.exit(error.code)
        if isinstance(error, OSError) and (local := PreparationError.from_os(error)):
            sys.exit(local.code)
        sys.exit(3)
