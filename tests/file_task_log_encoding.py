"""Check task output with a long multilingual terminology prompt."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def verify(binary, audio):
    prompt = "Alpha Beta Gamma Delta 中文术语 ".join(str(i) for i in range(220))
    with tempfile.TemporaryDirectory() as directory:
        env = dict(os.environ, ASR_TASK_DIRECTORY=str(Path(directory) / "tasks"))
        log_path = Path(directory) / "combined.log"
        with log_path.open("wb") as log:
            result = subprocess.run(
                [str(binary), "task", "run", str(audio), "-p", prompt, "--no-speakers"],
                env=env, stdout=log, stderr=log, timeout=180,
            )
        text = log_path.read_bytes().decode("utf-8", errors="strict")
        assert result.returncode == 0, text
        assert any(json.loads(line)["state"] == "succeeded" for line in text.splitlines()
                   if line.startswith('{"id":'))
        assert f"[INFO] Prompt: {prompt}\n" in text


if __name__ == "__main__":
    verify(*(Path(argument).resolve(strict=True) for argument in sys.argv[1:]))
