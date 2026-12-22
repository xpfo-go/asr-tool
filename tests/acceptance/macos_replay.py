"""Verify REPLAY-01 against a built macOS helper and the pinned jfk.wav."""

import asyncio
import hashlib
import json
import pathlib
import sys
import time


async def receive(process, expected, timeout):
    async def read_until():
        events = []
        while line := await process.stdout.readline():
            event = json.loads(line)
            events.append(event)
            if event["type"] == "error":
                raise RuntimeError("Helper reported an error")
            if event["type"] == expected:
                return events
        raise RuntimeError(f"Helper exited before {expected}")

    return await asyncio.wait_for(read_until(), timeout)


async def send(process, command):
    process.stdin.write((command + "\n").encode())
    await process.stdin.drain()


def verify_run(events):
    statuses = [e["type"] for e in events if "utterance_id" not in e]
    assert statuses == ["run_start", "capture_stopped", "run_end"], statuses
    revisions = {}
    final = {}
    for event in events:
        if "utterance_id" not in event:
            continue
        identity = event["utterance_id"]
        assert identity not in final, event
        assert event["revision"] > revisions.get(identity, -1), event
        assert 0 <= event["start"] <= event["end"] <= 11, event
        revisions[identity] = event["revision"]
        if event["type"] == "final":
            final[identity] = event
    return final


async def replay(helper, audio):
    expected_hash = "59dfb9a4acb36fe2a2affc14bacbee2920ff435cb13cc314a08c13f66ba7860e"
    assert hashlib.sha256(audio.read_bytes()).hexdigest() == expected_hash, "Unexpected S1 fixture"
    started = time.monotonic()
    process = await asyncio.create_subprocess_exec(
        helper, "--replay", audio, "--replay-realtime",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
    )
    try:
        ready, = await receive(process, "ready", 90)
        assert ready["profile"] == "dictation" and ready["review_engine"] == "whisper.cpp", ready
        assert ready["stream_backend"] == "cpu" and ready["selection_reason"] == "configured", ready
        ready_seconds = time.monotonic() - started
        started = time.monotonic()
        await send(process, "START")
        full = await receive(process, "capture_stopped", 60)
        assert full[0] == dict(ready, type="run_start"), full[0]
        # This 11 s fixture ends with a short packet. Review can take long
        # enough to mask premature delivery, so check before it drains.
        assert time.monotonic() - started >= 11
        full += await receive(process, "run_end", 60)
        full_seconds = time.monotonic() - started
        final = verify_run(full)
        text = " ".join(event["text"] for event in final.values()).lower()
        assert "ask not what your country can do for you" in text, text

        await receive(process, "ready", 15)
        second_start = time.monotonic()
        await send(process, "START")
        start = await receive(process, "run_start", 15)
        await asyncio.sleep(2.5)
        await send(process, "STOP")
        stopped = time.monotonic()
        partial = start + await receive(process, "run_end", 30)
        stop_seconds = time.monotonic() - stopped
        verify_run(partial)
        partial_end = max((e["end"] for e in partial if "end" in e), default=0)
        assert 0 < partial_end <= stopped - second_start < 11, partial_end

        await receive(process, "ready", 15)
        await send(process, "QUIT")
        remaining = await asyncio.wait_for(process.stdout.read(), 15)
        assert not remaining, remaining
        assert await asyncio.wait_for(process.wait(), 15) == 0
        print(json.dumps({
            "ready_seconds": round(ready_seconds, 3),
            "full_seconds": round(full_seconds, 3),
            "full_final": len(final),
            "partial_end_seconds": partial_end,
            "stop_to_end_seconds": round(stop_seconds, 3),
        }))
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(f"Usage: {sys.argv[0]} <asr-engine> <pinned-jfk.wav>")
    asyncio.run(replay(*(pathlib.Path(path).resolve() for path in sys.argv[1:])))
