"""Check redirected output from the CLI and its model-management child."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def check(binary):
    with tempfile.TemporaryDirectory() as work:
        env = dict(os.environ, ASR_OFFLINE="1", PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run(
            [binary, "models", "list"], cwd=work, env=env, stdin=subprocess.DEVNULL,
            capture_output=True, encoding="utf-8", timeout=10, check=True)
        if not result.stdout.strip():
            raise AssertionError(f"models list produced no stdout. stderr={result.stderr!r}")
        if "whisper" not in json.loads(result.stdout)["native-meeting"]:
            raise AssertionError("Missing Whisper in native-meeting")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
