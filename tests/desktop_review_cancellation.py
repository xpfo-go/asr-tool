"""Verify desktop readiness after a cooperative review exceeds its deadline.

Usage: python3 tests/desktop_review_cancellation.py BUILD_DIR MODEL_DIR AUDIO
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
    root = Path(__file__).resolve().parents[1]
    build, models, audio = (Path(value).resolve() for value in (build, models, audio))
    with tempfile.TemporaryDirectory(prefix="asr-desktop-review-cancel-") as temporary:
        work = Path(temporary)
        source_path = root / "src/transcriber.cpp"
        source = source_path.read_text()
        call = "return transcribe_samples_impl(samples, samples, false, cancelled);"
        assert source.count(call) == 1
        delay = ("for (int i = 0; i < 300; ++i) {\n"
                 "    std::this_thread::sleep_for(std::chrono::milliseconds(20));\n"
                 "    check_cancelled(cancelled);\n"
                 "}\n    ")
        instrumented = work / "transcriber.cpp"
        instrumented.write_text("#include <thread>\n#include <chrono>\n" + source.replace(call, delay + call))
        commands = json.loads((build / "compile_commands.json").read_text())
        entry = next(item for item in commands if item["file"] == str(source_path)
                     and "asr_desktop_service.dir" in item["command"])
        compile_command = shlex.split(entry["command"])
        compile_command.insert(1, "-I" + str(root / "src"))
        compile_command[compile_command.index(str(source_path))] = str(instrumented)
        transcriber = work / "transcriber.o"
        compile_command[compile_command.index("-o") + 1] = str(transcriber)
        subprocess.run(compile_command, cwd=build, check=True)
        link = shlex.split((build / "CMakeFiles/asr_desktop_service.dir/link.txt").read_text())
        link[link.index("CMakeFiles/asr_desktop_service.dir/src/transcriber.cpp.o")] = str(transcriber)
        binary = work / "asr_desktop_service"
        link[link.index("-o") + 1] = str(binary)
        subprocess.run(link, cwd=build, check=True)
        asyncio.run(exercise(binary, models, audio))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
