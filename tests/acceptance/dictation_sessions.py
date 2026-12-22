"""Replay offline sessions in a dedicated macOS helper. Never open the microphone."""

import argparse
import asyncio
from collections import Counter
import json
import os
from pathlib import Path
import time
import wave

import psutil

from macos_replay import receive, send


def reviewer(helper):
    workers = [p for p in helper.children() if any(Path(s).name == "qwen_live.py" for s in p.cmdline())]
    if len(workers) != 1:
        raise AssertionError("Expected exactly one Qwen reviewer owned by this helper")
    return workers[0]


def check_events(events, ready, duration):
    if events[0] != dict(ready, type="run_start"):
        raise AssertionError("Engine changed before the session started")
    if [e["type"] for e in events if "utterance_id" not in e] != ["run_start", "capture_stopped", "run_end"]:
        raise AssertionError("Unexpected session boundaries")
    revisions, finals = {}, {}
    for event in events:
        if "utterance_id" not in event:
            continue
        key = event["utterance_id"]
        if key in finals or event["revision"] <= revisions.get(key, 0):
            raise AssertionError("Stale revision or duplicate final")
        if not 0 <= event["start"] <= event["end"] <= duration + .002:
            raise AssertionError("Event outside the replay")
        revisions[key] = event["revision"]
        if event["type"] == "final":
            finals[key] = event
    if set(finals) != set(range(1, events[-1]["utterance_count"] + 1)) or finals.keys() != revisions.keys():
        raise AssertionError("Missing final")
    if not any(e["text"].strip() for e in finals.values()):
        raise AssertionError("Expected a recording with speech")
    return finals


async def exercise(binary, audio, rounds, realtime, recover):
    with wave.open(str(audio)) as wav:
        if wav.getparams()[:3] != (1, 2, 16000):
            raise ValueError("Use 16 kHz mono PCM16")
        duration = wav.getnframes() / 16000
    options = ["--qwen-review"] if recover else ["--x-asr"]
    if realtime:
        options.append("--replay-realtime")
    proc = await asyncio.create_subprocess_exec(
        binary, *options, "--replay", audio, env=dict(os.environ, ASR_OFFLINE="1", HF_HUB_OFFLINE="1"),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    helper = psutil.Process(proc.pid)
    workers = []
    previous = None
    try:
        for i in range(rounds):
            ready, = await receive(proc, "ready", 90)
            if ready["profile"] != ("bilingual" if recover else "x-asr"):
                raise AssertionError("Unexpected profile")
            if recover:
                worker = reviewer(helper)
                if i == 0:
                    workers.append(worker)
                    # Only terminate the child created for this test, after it is ready.
                    worker.kill()
                elif i == 1:
                    if workers[0].is_running() or worker == workers[0]:
                        raise AssertionError("Reviewer was not replaced")
                    workers.append(worker)
                elif worker != workers[-1]:
                    raise AssertionError("Healthy reviewer restarted")
            started = time.monotonic()
            await send(proc, "START")
            events = await receive(proc, "run_end", duration * 2 + 60)
            elapsed = time.monotonic() - started
            if realtime and elapsed < duration - .05:
                raise AssertionError("Replay finished before the last audio packet")
            finals = check_events(events, ready, duration)
            reasons = Counter(e["reason"] for e in finals.values())
            if recover:
                failed = [e for e in finals.values() if e["reason"] == "review_failed"]
                if i == 0:
                    if not failed or not any(e["text"].strip() for e in failed):
                        raise AssertionError("Injected failure did not reach speech review")
                    if any(e["reviewed"] or e["text"] != e.get("original_text", "") for e in failed):
                        raise AssertionError("Failed review changed the original")
                elif failed or not any(e.get("review_text") and e["reason"] in
                                       ("local_audio_review", "correction_rejected") for e in finals.values()):
                    raise AssertionError("Review did not resume")
            else:
                text = [finals[key]["text"] for key in sorted(finals)]
                if previous is not None and text != previous:
                    raise AssertionError("Output changed across identical sessions")
                previous = text
            print(json.dumps(dict(round=i+1, seconds=round(elapsed, 3), finals=len(finals),
                                  rss=helper.memory_info().rss, reasons=reasons)), flush=True)
        await receive(proc, "ready", 90)
        started = time.monotonic()
        await send(proc, "QUIT")
        if await asyncio.wait_for(proc.wait(), 10) != 0 or await proc.stdout.read():
            raise AssertionError("Helper did not shut down cleanly")
        if helper.is_running() or any(worker.is_running() for worker in workers):
            raise AssertionError("Model process survived QUIT")
        print(json.dumps(dict(release_seconds=round(time.monotonic() - started, 3), workers=len(workers))))
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--realtime", action="store_true")
    parser.add_argument("--recover", action="store_true", help="Interrupt and recover a dedicated Qwen child")
    args = parser.parse_args()
    if args.rounds < 2:
        parser.error("Use at least two sessions")
    asyncio.run(exercise(**vars(args)))
