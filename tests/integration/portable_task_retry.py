"""Check real task workers, error reporting and retry identity without model downloads."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def check(binary, root):
    probe = subprocess.run([binary, "hardware", "--host-only"], check=True, capture_output=True,
                           encoding="utf-8", timeout=10)
    host = json.loads(probe.stdout)
    assert host["logical_cpus"] > 0 and host["devices"] == [], host
    assert "engine" not in host and "mixed_dictation_calibrated" not in host, host
    assert {"available_bytes", "memory_bytes", "memory_pressure"} <= host.keys(), host
    assert "ggml_metal_" not in probe.stderr, probe.stderr

    recording = root / "项目 会议.wav"
    recording.write_bytes(b"original")
    env = dict(os.environ, ASR_TASK_DIRECTORY=str(root / "用户 任务"), ASR_OFFLINE="1",
               ASR_QWEN_RUNTIME="transformers", ASR_QWEN_DEVICE="cpu", ASR_QWEN_SIZE="invalid")

    def task(*args, code=4):
        result = subprocess.run([binary, "task", *args], cwd=root, env=env,
                                capture_output=True, encoding="utf-8", timeout=15)
        assert result.returncode == code, result
        return [json.loads(line) for line in result.stdout.splitlines()], result.stderr

    def unavailable(*args):
        rows, error = task(*args)
        assert "ggml_metal_" not in error, error
        assert "ASR_QWEN_SIZE" in error, error
        assert [row["state"] for row in rows] == ["queued", "failed"], rows
        assert rows[0]["id"] == rows[1]["id"] and rows[1]["error_code"] == "qwen_unavailable"
        return rows[1]

    first = unavailable("run", recording, "--qwen")
    env.pop("ASR_QWEN_RUNTIME")  # On Mac, a new submission would now choose MLX.
    retry = unavailable("resume", first["id"])
    assert retry["previous_id"] == first["id"] and retry["attempt"] == 2
    recording.write_bytes(b"modified")
    rows, error = task("retry", retry["id"])
    assert not rows and "recording has changed" in error, (rows, error)
    assert task("list", code=0)[0] == [retry, first]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        check(Path(sys.argv[1]).resolve(), Path(temp))
