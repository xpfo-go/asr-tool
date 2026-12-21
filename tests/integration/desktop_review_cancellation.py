"""Verify desktop readiness after a cooperative review exceeds its deadline.

Usage: python3 tests/integration/desktop_review_cancellation.py BUILD_DIR MODEL_DIR AUDIO
Requires an arm64 macOS Unix Makefiles build of asr_desktop_service.
"""

import asyncio
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time

from live_review_fixture import delay_live_review


async def exercise(binary, models, audio):
    process = await asyncio.create_subprocess_exec(
        "/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)",
        str(binary), "-m", str(models), "--replay", str(audio),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL)
    events = []

    async def until(kind):
        while line := await process.stdout.readline():
            event = json.loads(line)
            events.append(event)
            if event["type"] == kind:
                return
            if event["type"] == "error":
                raise AssertionError(events)
        raise AssertionError("service exited before " + kind)

    try:
        await asyncio.wait_for(until("ready"), 90)
        process.stdin.write(b"START\n")
        await process.stdin.drain()
        await asyncio.wait_for(until("run_end"), 30)
        end = time.monotonic()
        await asyncio.wait_for(until("ready"), 10)
        ready_delay = time.monotonic() - end
        finals = [event for event in events if event["type"] == "final"]
        assert finals and any(event["reason"] == "review_deadline" for event in finals), events
        assert len(finals) == len({event["utterance_id"] for event in finals}), events
        assert ready_delay < 2, ready_delay
        process.stdin.write(b"QUIT\n")
        await process.stdin.drain()
        assert await asyncio.wait_for(process.wait(), 10) == 0
        print(json.dumps({"run_end_to_ready_seconds": ready_delay, "finals": len(finals)}))
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


def main(build, models, audio):
    build, models, audio = (Path(value).resolve() for value in (build, models, audio))
    with tempfile.TemporaryDirectory(prefix="asr-desktop-review-cancel-") as temporary:
        work = Path(temporary)
        link = shlex.split((build / "CMakeFiles/asr_desktop_service.dir/link.txt").read_text())
        delay_live_review(build, "asr_desktop_service", work, link)
        binary = work / "asr_desktop_service"
        link[link.index("-o") + 1] = str(binary)
        subprocess.run(link, cwd=build, check=True)
        asyncio.run(exercise(binary, models, audio))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
