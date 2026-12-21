"""Cancel a file task during FFmpeg and retry against the same real recording."""

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time


def verify(binary, recording):
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        marker = work / "ffmpeg.pid"
        output = work / "transcript.json"
        previous = work / "previous.json"
        previous.write_bytes(b"previous transcript")
        ffmpeg = work / "ffmpeg"
        ffmpeg.write_text("""#!/bin/sh
if [ "$1" = "-version" ]; then echo 'ffmpeg version test'; exit 0; fi
printf '%s\n' "$$" > "$ASR_TEST_FFMPEG_PID"
exec /bin/sleep 30
""", encoding="utf-8")
        ffmpeg.chmod(0o700)
        original = recording.read_bytes()
        environment = dict(os.environ, PATH=f"{work}:{os.environ['PATH']}",
                           ASR_TEST_FFMPEG_PID=str(marker), TMPDIR=directory)
        args = [binary, recording, "--whisper", "--no-speakers", "-o", output]
        with (work / "cancel.log").open("w+") as log:
            process = subprocess.Popen(args, env=environment, stdout=log, stderr=log)
            child = None
            try:
                deadline = time.monotonic() + 25
                while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(.05)
                if not marker.exists():
                    log.seek(0)
                    raise AssertionError(f"File task did not reach FFmpeg: {log.read()}")
                while not marker.read_text().strip() and time.monotonic() < deadline:
                    time.sleep(.01)
                child = int(marker.read_text())
                started = time.monotonic()
                process.terminate()
                code = process.wait(timeout=5)
                try:
                    os.kill(child, 0)
                except ProcessLookupError:
                    pass
                else:
                    raise AssertionError("Cancellation left FFmpeg running")
                log.seek(0)
                assert code == 130 and "取消" in log.read(), f"Unexpected cancellation status {code}"
                print(f"Cancel to process exit: {time.monotonic() - started:.3f}s")
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                if child:
                    try:
                        os.kill(child, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            assert not output.exists(), "Cancelled task published a transcript"
            assert not list(work.glob(".asr-tool-*")), "Cancelled task left a temporary directory"
        with (work / "retry.log").open("w+") as log:
            retry = subprocess.run(args, stdout=log, stderr=log, timeout=30)
            if retry.returncode:
                log.seek(0)
                raise AssertionError(f"Retry failed: {log.read()}")
        result = json.loads(output.read_bytes())
        assert result["paragraphs"], "Retry did not produce readable paragraphs"
        assert recording.read_bytes() == original
        assert previous.read_bytes() == b"previous transcript"
        print(f"Retry published {len(result['paragraphs'])} paragraphs")


if __name__ == "__main__":
    binary, recording = map(lambda arg: Path(arg).resolve(strict=True), sys.argv[1:])
    assert shutil.which("ffmpeg"), "Real FFmpeg is required to verify retry"
    verify(binary, recording)
