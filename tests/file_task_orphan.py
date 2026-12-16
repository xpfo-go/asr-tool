"""Check task recovery after the native controller is killed during conversion."""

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
        controller = subprocess.Popen(command + ["run", str(recording), "--no-speakers"],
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
            if cancel_before_retry:
                cancelled = subprocess.run(command + ["cancel", task_id], env=env, capture_output=True,
                                           text=True, timeout=10, check=True)
                assert json.loads(cancelled.stdout)["state"] == "failed"
                assert json.loads(cancelled.stdout)["error_code"] == "interrupted"
            # Retry acquires the worker lease before starting a new attempt.
            deadline = time.monotonic() + 5
            while True:
                retry = subprocess.Popen(command + ["retry", task_id], env=env,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                assert select.select([retry.stdout], [], [], 10)[0], "retry did not respond"
                line = retry.stdout.readline()
                if line:
                    process_group = None
                    break
                _, error = retry.communicate(timeout=5)
                assert "already executing" in error and time.monotonic() < deadline, error
                time.sleep(.05)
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
    verify(binary, recording, cancel_before_retry=False)
    verify(binary, recording, cancel_before_retry=True)
