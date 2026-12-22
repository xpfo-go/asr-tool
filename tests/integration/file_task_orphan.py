"""Check forced cancellation and controller recovery during file conversion."""

from contextlib import suppress
import hashlib
import json
import os
from pathlib import Path
import select
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time


def verify_forced_cancellation(binary, recording):
    original_hash = hashlib.sha256(recording.read_bytes()).digest()
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        scratch = work / "system-temp"
        scratch.mkdir()
        tasks = work / "tasks"
        marker = work / "conversion"
        shim = work / "ffmpeg"
        shim.write_text('''#!/bin/sh
if [ "$1" = "-version" ]; then echo 'ffmpeg version test'; exit 0; fi
for output do :; done
printf 'partial PCM\n' > "$output"
printf '%s\n%s\n' "$$" "$output" > "$ASR_TEST_CONVERSION"
exec /bin/sleep 30
''')
        shim.chmod(0o700)
        env = dict(os.environ, ASR_TASK_DIRECTORY=str(tasks), TMPDIR=str(scratch),
                   ASR_TEST_CONVERSION=str(marker), PATH=f"{work}:{os.environ['PATH']}")
        command = [str(binary), "task"]
        controller = subprocess.Popen(command + ["run", str(recording), "--whisper", "--no-speakers"],
                                      env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      text=True)
        worker_group = None
        try:
            assert select.select([controller.stdout], [], [], 10)[0], "missing task ID"
            task_id = json.loads(controller.stdout.readline())["id"]
            deadline = time.monotonic() + 15
            while not marker.exists() or len(marker.read_text().splitlines()) != 2:
                assert controller.poll() is None and time.monotonic() < deadline, "conversion did not start"
                time.sleep(.05)
            child, output = marker.read_text().splitlines()
            worker_group = os.getpgid(int(child))
            assert worker_group != os.getpgrp()
            # An unresponsive worker cannot run its own PCM cleanup.
            os.kill(worker_group, signal.SIGSTOP)
            assert Path(output).read_text() == "partial PCM\n"
            cancellation = subprocess.run(command + ["cancel", task_id], env=env,
                                          capture_output=True, text=True, timeout=5, check=True)
            assert json.loads(cancellation.stdout)["state"] == "cancelled"
            terminal, _ = controller.communicate(timeout=8)
            assert controller.returncode == 130 and json.loads(terminal)["state"] == "cancelled"
            result = subprocess.run(command + ["result", task_id], env=env, capture_output=True,
                                    timeout=5)
            assert result.returncode != 0 and not result.stdout
            assert not list(tasks.glob(".asr-tool-*")), "task staging survived cancellation"
            assert not list(scratch.iterdir()), "worker PCM survived outside task staging"
            assert hashlib.sha256(recording.read_bytes()).digest() == original_hash
            print("Forced cancellation removed the partial conversion and preserved the original recording")
        finally:
            if worker_group is not None and controller.poll() is None:
                with suppress(ProcessLookupError):
                    os.killpg(worker_group, signal.SIGKILL)
            if controller.poll() is None:
                controller.kill()
                controller.wait()


def _retry_after_lease_release(command, task_id, env):
    # Retry acquires the worker lease before starting a new attempt.
    deadline = time.monotonic() + 5
    while True:
        retry = subprocess.Popen(command + ["retry", task_id], env=env,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        assert select.select([retry.stdout], [], [], 10)[0], "retry did not respond"
        line = retry.stdout.readline()
        if line:
            break
        _, error = retry.communicate(timeout=5)
        assert "already executing" in error and time.monotonic() < deadline, error
        time.sleep(.05)
    return retry, line


def _prepare_staging_checks(work, task_id):
    stale = list((work / "tasks").glob(".asr-tool-*"))
    assert len(stale) == 1, stale
    unrelated = work / "tasks" / ".asr-tool-user-data"
    unrelated.mkdir()
    (unrelated / "keep.txt").write_text("keep")
    outside = work / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("outside")
    link = work / "tasks" / ".asr-tool-linkxx"
    link.symlink_to(outside, target_is_directory=True)
    with sqlite3.connect(work / "tasks" / "tasks.sqlite3") as database:
        state = database.execute("SELECT state FROM file_tasks WHERE id = ?", (task_id,)).fetchone()
        for fixture_id, name in [("e" * 32, "../outside"), ("f" * 32, link.name)]:
            database.execute("INSERT INTO file_tasks (id, source_path, source_sha256, options_json) "
                             "SELECT ?, source_path, source_sha256, options_json FROM file_tasks WHERE id = ?",
                             (fixture_id, task_id))
            database.execute("INSERT INTO file_task_staging (task_id, name) VALUES (?, ?)",
                             (fixture_id, name))
    assert state == ("running",), "status unexpectedly modified the task database"
    return stale, unrelated, outside, link


def _check_interruption(ffmpeg_pid, command, task_id, env):
    deadline = time.monotonic() + 5
    while True:
        try:
            os.kill(ffmpeg_pid, 0)
        except ProcessLookupError:
            break
        assert time.monotonic() < deadline, "FFmpeg survived its task controller"
        time.sleep(.05)
    deadline = time.monotonic() + 5
    while True:
        status = subprocess.run(command + ["status", task_id], env=env, capture_output=True,
                                text=True, timeout=10, check=True)
        abandoned = json.loads(status.stdout)
        if abandoned["state"] == "failed":
            break
        assert time.monotonic() < deadline, abandoned
        time.sleep(.05)
    assert abandoned["error_code"] == "interrupted"


def _cancel_interrupted(command, task_id, env):
    cancelled = subprocess.run(command + ["cancel", task_id], env=env, capture_output=True,
                               text=True, timeout=10, check=True)
    assert json.loads(cancelled.stdout)["state"] == "failed"
    assert json.loads(cancelled.stdout)["error_code"] == "interrupted"


def verify(binary, recording, cancel_before_retry):
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        marker = work / "ffmpeg.pid"
        shim = work / "ffmpeg"
        shim.write_text('''#!/bin/sh
if [ "$1" = "-version" ]; then echo 'ffmpeg version test'; exit 0; fi
printf '%s\\n' "$$" > "$ASR_TEST_FFMPEG_PID"
exec /bin/sleep 30
''')
        shim.chmod(0o700)
        env = dict(os.environ, ASR_TASK_DIRECTORY=str(work / "tasks"),
                   ASR_TEST_FFMPEG_PID=str(marker), PATH=f"{work}:{os.environ['PATH']}")
        command = [str(binary), "task"]
        controller = subprocess.Popen(command + ["run", str(recording), "--whisper", "--no-speakers"],
                                      env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      text=True)
        process_group = None
        try:
            assert select.select([controller.stdout], [], [], 10)[0], "missing task ID"
            task_id = json.loads(controller.stdout.readline())["id"]
            deadline = time.monotonic() + 20
            while not marker.exists() and controller.poll() is None and time.monotonic() < deadline:
                time.sleep(.05)
            assert marker.exists(), "worker did not reach FFmpeg"
            status = subprocess.run(command + ["status", task_id], env=env, capture_output=True,
                                    text=True, timeout=10, check=True)
            assert json.loads(status.stdout)["state"] == "running"
            ffmpeg_pid = int(marker.read_text())
            process_group = os.getpgid(ffmpeg_pid)
            assert process_group != os.getpgrp()
            controller.kill()
            controller.wait(timeout=5)
            _check_interruption(ffmpeg_pid, command, task_id, env)
            stale, unrelated, outside, link = _prepare_staging_checks(work, task_id)
            if cancel_before_retry:
                _cancel_interrupted(command, task_id, env)
            retry, line = _retry_after_lease_release(command, task_id, env)
            process_group = None
            try:
                retried = json.loads(line)
                assert retried["previous_id"] == task_id and retried["state"] == "queued"
                assert not stale[0].exists(), "interrupted task staging was not cleaned"
                assert (unrelated / "keep.txt").read_text() == "keep"
                assert link.is_symlink() and (outside / "keep.txt").read_text() == "outside"
                status = subprocess.run(command + ["status", task_id], env=env, capture_output=True,
                                        text=True, timeout=10, check=True)
                assert json.loads(status.stdout)["error_code"] == "interrupted"
            finally:
                retry.terminate()
                retry.communicate(timeout=10)
            print("Controller death released FFmpeg and allowed the interrupted task to be retried")
        finally:
            if controller.poll() is None:
                controller.kill()
                controller.wait()
            if process_group is not None:
                try:
                    os.killpg(process_group, signal.SIGKILL)
                except ProcessLookupError:
                    pass


if __name__ == "__main__":
    binary, recording = (Path(argument).resolve(strict=True) for argument in sys.argv[1:])
    verify_forced_cancellation(binary, recording)
    verify(binary, recording, cancel_before_retry=False)
    verify(binary, recording, cancel_before_retry=True)
