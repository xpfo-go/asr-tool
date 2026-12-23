"""Repeat an offline Mac install, first transcription and uninstall with isolated homes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]

INSTALL = """
set -eu
ASR_TOOL_INSTALL_SOURCE_ONLY=1 source ./install.sh
download_file() { cp "$ASR_FIXTURE/${1##*/}" "$2"; }
main "$1"
"""


def trial(args, work):
    home = work / "新用户"
    env = dict(os.environ, HOME=str(home), CODEX_HOME=str(home / ".codex"), CLAUDE_CONFIG_DIR=str(home / ".claude"),
               ASR_TASK_DIRECTORY=str(work / "tasks"), ASR_FIXTURE=str(args.assets), ASR_TOOL_RELEASE_TAG=args.tag,
               ASR_OFFLINE="1", HF_HUB_OFFLINE="1", UV_OFFLINE="1", XDG_CACHE_HOME=str(home / ".cache"),
               HF_HOME=str(work / "hf"), HF_HUB_CACHE=str(work / "hf/hub"), SHELL="/bin/bash")
    for key in ("ASR_SERVER", "ASR_QWEN_HOME", "ASR_QWEN_LIVE_HOME", "ASR_TOOL_INSTALL_DIR", "ZDOTDIR"):
        env.pop(key, None)
    runtime = home / "Library/Application Support/asr-tool/runtimes" / args.runtime.name
    runtime.parent.mkdir(parents=True)
    runtime.symlink_to(args.runtime, target_is_directory=True)
    binary = home / ".local/bin/asr-tool"
    result = {"installed": False, "transcribed": False, "removed": False}

    def run(*cmd):
        return subprocess.check_output(cmd, env=env, cwd=ROOT, stderr=subprocess.STDOUT, timeout=120)

    try:
        start = time.monotonic()
        run("bash", "-c", INSTALL, "install", "--both")
        result["install_seconds"] = round(time.monotonic() - start, 3)
        assert run(binary, "--version").strip().decode() == "asr-tool " + args.tag.removeprefix("v")
        for client in (".codex", ".claude"):
            assert (home / client / "skills/asr-tool/SKILL.md").is_file()
        # Installing the CLI and Skills must work with no weights and must not fetch any.
        assert not list((work / "hf/hub").glob("models--*"))
        assert not list((home / ".cache/asr-tool/models").glob("*/*"))
        env.update(HF_HOME=str(args.hub.parent), HF_HUB_CACHE=str(args.hub))
        result["installed"] = True
        output = work / "first.srt"
        start = time.monotonic()
        run(binary, args.audio, "-l", "auto", "--quality", args.quality, "-o", output)
        result["asr_seconds"] = round(time.monotonic() - start, 3)
        data = output.read_bytes()
        assert b"-->" in data and args.expected.encode() in data
        result.update(transcribed=True, sha256=hashlib.sha256(data).hexdigest())
        run("bash", "-c", INSTALL, "uninstall", "--uninstall")
        result["removed"] = not os.path.lexists(binary)
    except (AssertionError, OSError, subprocess.SubprocessError) as error:
        result["error"] = type(error).__name__
        if isinstance(error, subprocess.CalledProcessError):
            result["detail"] = error.output.decode(errors="replace")[-800:]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("tag")
    parser.add_argument("hub", type=Path)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("audio", type=Path)
    parser.add_argument("expected")
    parser.add_argument("--quality", choices=("fast", "auto", "accurate"), default="auto")
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()
    if platform.system() != "Darwin" or args.runs < 1 or not args.expected:
        parser.error("Use a Mac, positive trial count and an expected phrase.")
    for name in ("hub", "runtime", "audio", "assets"):
        setattr(args, name, getattr(args, name).resolve(strict=True))
    rows = []
    for _ in range(args.runs):
        with tempfile.TemporaryDirectory() as folder:
            row = trial(args, Path(folder))
        print(json.dumps(row), flush=True)
        rows.append(row)
    if not all(row["removed"] and row["transcribed"] and row["install_seconds"] <= 60 for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
