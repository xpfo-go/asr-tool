"""Build the flat, relocatable CLI zip consumed by install.sh."""

import argparse
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile


def package(build, output):
    system = {"darwin": "macos", "win32": "windows", "linux": "linux"}[sys.platform]
    machine = platform.machine().lower()
    arch = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
    cache = (build / "CMakeCache.txt").read_text(encoding="utf-8")
    version = re.search(r"^ASR_APP_VERSION:INTERNAL=(.+)$", cache, re.M)[1]
    output.mkdir(parents=True, exist_ok=True)
    artifact = output / f"asr-tool-{system}-{arch}.zip"
    with tempfile.TemporaryDirectory(dir=output) as temp:
        prefix = Path(temp)
        subprocess.run(["cmake", "--install", build, "--config", "Release", "--prefix", prefix], check=True)
        payload = prefix / "bin"
        # Linux uses $ORIGIN for the CLI and its shared library dependencies.
        if system == "linux":
            for folder in ("lib", "lib64"):
                for lib in (prefix / folder).glob("lib*.so*"):
                    shutil.copyfile(lib, payload / lib.name)
        exe = payload / ("asr-tool.exe" if system == "windows" else "asr-tool")
        files = [exe, payload / "THIRD_PARTY_NOTICES.txt"]
        if system == "windows":
            files.append(payload / "asr_windows_dictation.exe")
            if "ASR_PACKAGE_MSVC_RUNTIME:INTERNAL=ON" in cache:
                for name in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
                    if not (payload / name).is_file():
                        raise ValueError(f"Missing {name}. Install the x64 MSVC redistributable build components.")
        files.extend(payload.glob("*.dll" if system == "windows" else "*.so*"))
        resources = payload / "asr-resources"
        for name in ("resource.key", "agent.py", "apps/cli/setup.py", "library_cli.py", "apps/cli/library.py", "apps/cli/batch.py", "apps/mcp/registration.py", "apps/mcp/launch.sh", "modelctl.py", "portable_qwen.py",
                     "domains/models/portable.py", "adapters/recognition/qwen/transformers_task.py",
                     "apps/mcp/remote_cli.py", "apps/mcp/hosted_tasks.py", "apps/mcp/remote_api.py",
                     "apps/mcp/hosting.py", "apps/mcp/remote_proxy.py", "apps/mcp/live_server.py",
                     "adapters/remote/client.py", "adapters/remote/storage.py",
                     "adapters/remote/live_client.py", "adapters/remote/sources.py",
                     "adapters/model_sources/migration.py", "domains/models/registry/models.json"):
            if not (resources / name).stat().st_size:
                raise ValueError(f"Empty resource: {name}")
        for path in resources.rglob("*"):
            if path.is_file():
                if path.suffix not in {".sh", ".py"} and path.name not in {"resource.key", "models.json"}:
                    raise ValueError(f"Unexpected resource: {path}")
                files.append(path)
        if "ASR_ENABLE_CUDA:BOOL=ON" in cache and system != "macos":
            if not any("ggml-cuda" in path.name for path in files):
                raise ValueError("Missing ggml CUDA backend")
            if system == "windows":
                for component in ("cudart", "cublas", "cublasLt"):
                    if not any(path.match(component + "64_*.dll") for path in files):
                        raise ValueError(f"Missing CUDA runtime component: {component}")
        with zipfile.ZipFile(prefix / artifact.name, "x", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(files):
                archive.write(path, path.relative_to(payload))

        # Run the extracted payload outside the build tree and library search paths.
        check = prefix / ("解压 test" if system == "windows" else "unpacked")
        with zipfile.ZipFile(prefix / artifact.name) as archive:
            archive.extractall(check)
        binary = check / exe.name
        binary.chmod(0o755)
        env = dict(os.environ, ASR_OFFLINE="1", PYTHONDONTWRITEBYTECODE="1")
        for key in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "DYLD_FALLBACK_LIBRARY_PATH"):
            env.pop(key, None)

        def run(*args):
            return subprocess.check_output([binary, *args], cwd=check, env=env, encoding="utf-8")

        if system == "windows":
            # Keep build tools and developer DLL directories out of this launch.
            env["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")
        actual = run("--version").strip()
        devices = json.loads(run("hardware"))["devices"]
        if not any(d["backend"] == "cpu" and d["ready"] for d in devices):
            raise ValueError("CPU backend unavailable")
        if system == "windows":
            env["PATH"] = os.environ["PATH"]
        if actual != f"asr-tool {version}":
            raise ValueError(f"Expected asr-tool {version}, got {actual!r}")
        env["ASR_TASK_DIRECTORY"] = str(prefix / "tasks")
        if run("task", "list").strip():
            raise ValueError("Expected a new task store")
        profiles = run("models", "list")
        if not profiles.strip():
            raise ValueError("models list returned no output")
        if "native-meeting" not in json.loads(profiles):
            raise ValueError("Missing native-meeting in model registry")
        env["XDG_CACHE_HOME"] = str(prefix / "empty-cache")
        env["HF_HOME"] = str(prefix / "empty-cache/huggingface")
        env.pop("HF_HUB_CACHE", None)
        env.pop("HUGGINGFACE_HUB_CACHE", None)
        report = json.loads(run("setup", "native", "--dry-run", "--json"))
        if report["ready"] or not report["missing_bytes"] or not report["offline"]:
            raise ValueError("Empty cache should need offline preparation")
        plan = json.loads(run("models", "migrate", "--dry-run"))
        if plan["files"] or plan["errors"] or (prefix / "empty-cache").exists():
            raise ValueError("Cache migration preview must be read-only")
        (prefix / artifact.name).replace(artifact)
        print(artifact)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    package(args.build.resolve(), args.output.resolve())
