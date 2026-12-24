"""Exercise task publication with a bounded SQLite file and no ASR weights."""

import json
import os
from pathlib import Path
import resource
import signal
import sqlite3
import subprocess
import sys
import tempfile


def cap_files():
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (192 * 1024, 192 * 1024))


def verify(binary, stage):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for name in ("asr", "model", "venv/bin"):
            (root / name).mkdir(parents=True)
        (root / "venv/bin/python").symlink_to(sys.executable)
        (root / "model/model.safetensors").touch()
        recording = root / "audio.wav"
        recording.write_bytes(b"test recording")
        # A 190 KiB draft fits in the worker's file. SQLite also needs pages
        # for its schema and index, so the same limit stops the commit.
        (root / "asr/qwen_task.py").write_text("""
import hashlib, json, os, sys
from pathlib import Path
audio = Path(sys.argv[1])
target = Path(sys.argv[sys.argv.index("-o") + 1])
size = int(os.environ["TEST_DRAFT_KIB"]) * 1024
payload = dict(source=dict(sha256=hashlib.sha256(audio.read_bytes()).hexdigest()),
               paragraphs=[dict(text="a" * size)])
try:
    target.write_text(json.dumps(payload))
except OSError:
    sys.exit(9)
print("staging complete", file=sys.stderr)
""")
        tasks = root / "tasks"
        size = "200" if stage else "190"
        env = dict(os.environ, ASR_TASK_DIRECTORY=str(tasks), ASR_QWEN_HOME=str(root), TEST_DRAFT_KIB=size)

        def run(*args, limited=False):
            return subprocess.run([binary, "task", *args], env=env, capture_output=True,
                                  preexec_fn=cap_files if limited else None, timeout=10)

        failed = run("run", recording, "--qwen", limited=True)
        assert failed.returncode == 4, failed
        assert b"ggml_metal_" not in failed.stderr, failed.stderr
        assert (b"staging complete" in failed.stderr) == (not stage), failed.stderr
        events = list(map(json.loads, failed.stdout.splitlines()))
        assert events[0]["state"] == "queued"
        old = events[0]["id"]
        assert events[-1] == dict(id=old, attempt=1, state="failed", error_code="result_storage_failed"), events
        assert json.loads(run("status", old).stdout) == events[-1]
        assert json.loads(run("list").stdout) == events[-1]
        progress = tasks / f"resume-{old}.json"
        progress.write_text("test")
        assert run("discard-progress", old).returncode == 0 and not progress.exists()
        for fmt in ("json", "srt", "vtt"):
            missing = run("result", old, "-f", fmt)
            assert missing.returncode == 4 and not missing.stdout
        retried = run("resume", old)
        assert retried.returncode == 0, retried.stderr
        final = json.loads(retried.stdout.splitlines()[-1])
        assert list(map(json.loads, run("list").stdout.splitlines())) == [final, events[-1]]
        assert final["state"] == "succeeded" and final["previous_id"] == old and final["id"] != old
        assert json.loads(run("result", final["id"]).stdout)["paragraphs"][0]["text"] == "a" * (int(size) * 1024)
        with sqlite3.connect(tasks / "tasks.sqlite3") as db:
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert recording.read_bytes() == b"test recording"
        assert not list(tasks.glob(".asr-tool-*"))


if __name__ == "__main__":
    for stage in (False, True):
        verify(Path(sys.argv[1]).resolve(strict=True), stage)
