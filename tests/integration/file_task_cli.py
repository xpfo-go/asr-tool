"""Exercise the macOS task commands with one real recording and controlled cancellation."""

import hashlib
import json
import os
from pathlib import Path
import select
import sqlite3
import subprocess
import sys
import tempfile
import time


def _retry_abandoned_task(tasks, call, task_id, source_hash):
    # Recreate a task whose controller exited after submission and before claiming it.
    abandoned_id = "a" * 32
    with sqlite3.connect(tasks / "tasks.sqlite3") as database:
        database.execute(
            "INSERT INTO file_tasks (id, source_path, source_sha256, options_json) "
            "SELECT ?, source_path, source_sha256, options_json FROM file_tasks WHERE id = ?",
            (abandoned_id, task_id),
        )
    assert json.loads(call("status", abandoned_id))["state"] == "queued"
    resumed = [json.loads(line) for line in call("retry", abandoned_id, "--progress").splitlines()]
    assert resumed[0]["id"] != abandoned_id and resumed[0]["previous_id"] == abandoned_id
    assert resumed[1:-1] and all(event["id"] == resumed[0]["id"] and event["state"] == "running"
                               and "progress" in event for event in resumed[1:-1])
    assert resumed[-1]["state"] == "succeeded"
    assert json.loads(call("status", abandoned_id))["state"] == "cancelled"
    assert json.loads(call("result", resumed[0]["id"]))["source"]["sha256"] == source_hash


def _check_qwen_language(work, env, command, source, tasks, call):
    # A Qwen task without an explicit language must protect Mandarin-led
    # code-switching from Qwen's auto-translation behavior.  Use a local
    # sleeping worker so this parser/default test does not load a model.
    qwen_home = work / "qwen"
    (qwen_home / "venv/bin").mkdir(parents=True)
    (qwen_home / "asr").mkdir()
    (qwen_home / "model").mkdir()
    (qwen_home / "venv/bin/python").symlink_to(sys.executable)
    (qwen_home / "model/model.safetensors").touch()
    qwen_marker = work / "qwen-worker.pid"
    (qwen_home / "asr/qwen_task.py").write_text(
        "import os, time\n"
        "from pathlib import Path\n"
        "Path(os.environ['ASR_TEST_QWEN_PID']).write_text(str(os.getpid()))\n"
        "time.sleep(30)\n")
    qwen_env = dict(env, ASR_QWEN_HOME=str(qwen_home), ASR_TEST_QWEN_PID=str(qwen_marker))
    with subprocess.Popen(command + ["run", source, "--qwen", "--no-speakers"], env=qwen_env,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as qwen_run:
        assert select.select([qwen_run.stdout], [], [], 10)[0], "missing Qwen task ID"
        qwen_task = json.loads(qwen_run.stdout.readline())["id"]
        deadline = time.monotonic() + 20
        while not qwen_marker.exists() and qwen_run.poll() is None and time.monotonic() < deadline:
            time.sleep(.05)
        assert qwen_marker.exists(), "Qwen worker did not reach FFmpeg"
        with sqlite3.connect(tasks / "tasks.sqlite3") as database:
            options = json.loads(database.execute(
                "SELECT options_json FROM file_tasks WHERE id = ?", (qwen_task,)).fetchone()[0])
        assert options["language"] == "zh", options
        assert json.loads(call("cancel", qwen_task))["state"] == "cancelled"
        assert qwen_run.wait(timeout=12) == 130
    qwen_marker.unlink(missing_ok=True)
    with subprocess.Popen(command + ["run", source, "--qwen", "--no-speakers", "-l", "auto"],
                          env=qwen_env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as auto_run:
        assert select.select([auto_run.stdout], [], [], 10)[0], "missing explicit-auto task ID"
        auto_task = json.loads(auto_run.stdout.readline())["id"]
        deadline = time.monotonic() + 20
        while not qwen_marker.exists() and auto_run.poll() is None and time.monotonic() < deadline:
            time.sleep(.05)
        assert qwen_marker.exists(), "explicit-auto worker did not start"
        with sqlite3.connect(tasks / "tasks.sqlite3") as database:
            options = json.loads(database.execute(
                "SELECT options_json FROM file_tasks WHERE id = ?", (auto_task,)).fetchone()[0])
        assert options.get("language", "auto") == "auto", options
        assert json.loads(call("cancel", auto_task))["state"] == "cancelled"
        assert auto_run.wait(timeout=12) == 130


def _cancel_during_decode(work, env, command, source, call):
    shim = work / "ffmpeg"
    shim.write_text("""#!/bin/sh
if [ "$1" = "-version" ]; then echo 'ffmpeg version test'; exit 0; fi
printf '%s\n' "$$" > "$ASR_TEST_FFMPEG_PID"
exec /bin/sleep 30
""")
    shim.chmod(0o700)
    marker = work / "ffmpeg.pid"
    slow = dict(env, PATH=f"{work}:{env['PATH']}", ASR_TEST_FFMPEG_PID=str(marker))
    terms = 'Alpha "review"，项目'
    with subprocess.Popen(command + ["run", source, "--no-speakers", "-p", terms], env=slow,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as run:
        try:
            assert select.select([run.stdout], [], [], 10)[0], "missing task ID"
            task = json.loads(run.stdout.readline())
            task_id = task["id"]
            deadline = time.monotonic() + 20
            while not marker.exists() and run.poll() is None and time.monotonic() < deadline:
                time.sleep(.05)
            assert marker.exists(), "worker did not reach FFmpeg"
            assert json.loads(call("status", task_id))["state"] == "running"
            assert not call("run", source, "--no-speakers", success=False)
            assert not call("retry", task_id, success=False)
            assert json.loads(call("cancel", task_id))["state"] == "cancelled"
            assert run.wait(timeout=12) == 130
            try:
                os.kill(int(marker.read_text()), 0)
            except ProcessLookupError:
                pass
            else:
                raise AssertionError("Cancellation left FFmpeg running")
        finally:
            if run.poll() is None:
                run.terminate()
    return task_id, terms


def verify(binary, original):
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        source = work / "speech sample.wav"
        source.write_bytes(original.read_bytes())
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        # The first run must create all missing parents below the user's home.
        tasks = work / "new home/Library/Application Support/asr-tool"
        env = dict(os.environ, ASR_TASK_DIRECTORY=str(tasks))
        command = [binary, "task"]

        def call(*args, success=True):
            process = subprocess.run(command + list(args), env=env, capture_output=True, text=True, timeout=30)
            assert (process.returncode == 0) == success, (args, process.stderr)
            return process.stdout

        task_id, terms = _cancel_during_decode(work, env, command, source, call)
        _check_qwen_language(work, env, command, source, tasks, call)
        assert not call("result", task_id, success=False)
        assert not list(tasks.glob(".asr-tool-*"))
        for invalid in (["--qwen"], ["--progress", "--no-speakers"], ["--progress", "--progress"]):
            assert not call("retry", task_id, *invalid, success=False)

        retry = subprocess.run(command + ["retry", task_id], env=env, capture_output=True, text=True, timeout=30)
        assert retry.returncode == 0 and f"Prompt: {terms}" in retry.stderr, retry.stderr
        events = [json.loads(line) for line in retry.stdout.splitlines()]
        assert len(events) == 2
        retry_id = events[0]["id"]
        assert retry_id != task_id
        assert events[-1]["state"] == "succeeded"
        assert json.loads(call("status", retry_id))["previous_id"] == task_id
        transcript = json.loads(call("result", retry_id))
        assert transcript["source"]["sha256"] == source_hash and transcript["paragraphs"]
        assert transcript["speakers_available"] is False
        assert json.loads(call("cancel", retry_id))["state"] == "succeeded"

        _retry_abandoned_task(tasks, call, task_id, source_hash)

        changed_id = "b" * 32
        with sqlite3.connect(tasks / "tasks.sqlite3") as database:
            database.execute(
                "INSERT INTO file_tasks (id, source_path, source_sha256, options_json) "
                "SELECT ?, source_path, source_sha256, options_json FROM file_tasks WHERE id = ?",
                (changed_id, task_id),
            )
        source.write_bytes(b"changed bytes")
        assert not call("retry", changed_id, success=False)
        assert json.loads(call("status", changed_id))["state"] == "queued"
        assert not call("retry", task_id, success=False)
        assert json.loads(call("result", retry_id)) == transcript
        print("Separate processes queried, cancelled, retried and read one persisted transcript")


if __name__ == "__main__":
    verify(*(Path(argument).resolve(strict=True) for argument in sys.argv[1:]))
