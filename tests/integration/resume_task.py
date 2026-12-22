"""Cancel or terminate a real multi-window task, then compare retry and fresh results."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time


def verify(binary, recording, directory, crash):
    env = dict(os.environ, ASR_TASK_DIRECTORY=str(directory), ASR_OFFLINE="1", UV_OFFLINE="1")
    command = [binary, "task"]

    def run(*args):
        return subprocess.check_output([*command, *args], env=env, timeout=600)

    def finish(*args):
        started = time.monotonic()
        final = json.loads(run(*args).splitlines()[-1])
        assert final["state"] == "succeeded"
        elapsed = time.monotonic() - started
        assert not list(directory.glob("resume-*.json"))
        return final, json.loads(run("result", final["id"])), elapsed

    with subprocess.Popen([*command, "run", recording, "--progress"], env=env,
                          stdout=subprocess.PIPE) as process:
        try:
            first = json.loads(process.stdout.readline())["id"]
            for line in process.stdout:
                p = json.loads(line).get("progress", {})
                if (p.get("phase") == "transcribing" and 0 < p["completed"] < p["total"]
                        and p["completed"] >= .4 * p["total"]):
                    if crash:
                        process.kill()
                    else:
                        assert json.loads(run("cancel", first))["state"] == "cancelled"
                    break
            else:
                raise AssertionError("Use at least three minutes of non-silent audio")
            assert process.wait(timeout=15) == (-9 if crash else 130)
        finally:
            if process.poll() is None:
                process.terminate()

    deadline = time.monotonic() + 20
    while json.loads(run("status", first))["state"] == "running":
        assert time.monotonic() < deadline
        time.sleep(.25)
    saved = directory / f"resume-{first}.json"
    assert saved.is_file() and saved.stat().st_mode & 0o777 == 0o600
    data = json.loads(saved.read_bytes().split(b"\n", 1)[1])
    count = len(data["windows"])
    assert count > 0
    assert subprocess.run([*command, "result", first], env=env, capture_output=True).returncode != 0
    retried, draft, seconds = finish("retry", first)
    assert retried["previous_id"] == first and retried["id"] != first
    assert draft["settings"]["resumed_windows"] == count
    _, clean, baseline = finish("run", recording)
    assert "resumed_windows" not in clean["settings"]
    for key in ("source", "text", "windows", "paragraphs", "playback"):
        assert draft[key] == clean[key], key
    print(f"Restored {count}/{len(draft['windows'])} windows. Retry {seconds:.2f}s, fresh {baseline:.2f}s.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--crash", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        verify(args.binary.resolve(), args.audio.resolve(), Path(folder) / "tasks", args.crash)
