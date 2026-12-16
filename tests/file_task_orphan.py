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
            with sqlite3.connect(work / "tasks" / "tasks.sqlite3") as database:
                state = database.execute("SELECT state FROM file_tasks WHERE id = ?", (task_id,)).fetchone()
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
