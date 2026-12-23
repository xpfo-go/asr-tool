"""Remote-only CLI adapter. Keep local CLI output and task JSONL conventions."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import signal
import sys
import tempfile

import httpx

from adapters.remote.client import Remote, submission
from adapters.remote.sources import recording


def parse(argv):
    parser = argparse.ArgumentParser(prog="asr-tool", allow_abbrev=False)
    parser.add_argument("--server", default=os.environ.get("ASR_SERVER"))
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument("-f", "--format", choices=("json", "text", "txt", "srt", "vtt"))
    parser.add_argument("-l", "--language", choices=("auto", "zh", "zh-en", "en"))
    parser.add_argument("-p", "--prompt")
    parser.add_argument("--progress", action="store_true")
    parser.add_argument("--no-speakers", action="store_true")
    parser.add_argument("--check-facts", action="store_true")
    parser.add_argument("--check-speakers", action="store_true")
    parser.add_argument("--review", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--pcm-stdin", action="store_true", help="mono PCM16LE 16 kHz")
    parser.add_argument("--input-device", help="FFmpeg audio device")
    model = parser.add_mutually_exclusive_group()
    model.add_argument("--whisper", dest="mode", action="store_const", const="--whisper")
    model.add_argument("--qwen", dest="mode", action="store_const", const="--qwen")
    model.add_argument("--qwen-meeting", "--meeting", dest="mode", action="store_const", const="--qwen-meeting")
    parser.add_argument("items", nargs="*")
    args = parser.parse_intermixed_args(argv)
    if not args.server:
        parser.error("Specify --server URL or ASR_SERVER.")
    args.operation = "direct"
    if args.live:
        if (args.items or args.mode or args.prompt or args.language or args.output or args.format or args.review
                or args.check_speakers or args.check_facts or args.no_speakers or (args.pcm_stdin and args.input_device)):
            parser.error("--live streams X-ASR without file options.")
        return args
    if args.input_device or args.pcm_stdin:
        parser.error("Capture options require --live.")
    if args.items[:1] == ["task"] and len(args.items) >= 2:
        args.operation = args.items[1]
        args.items = args.items[2:]
    if args.operation not in ("direct", "run", "result", "list", "cancel", "status", "retry", "resume"):
        parser.error("Unsupported remote operation.")
    if len(args.items) != (0 if args.operation == "list" else 1):
        parser.error("Specify one file or task ID.")
    if args.operation not in ("direct", "result") and (args.format or args.output):
        parser.error("Choose output options when retrieving the result.")
    if args.operation not in ("direct", "run") and (args.mode or args.language or args.prompt
            or args.check_facts or args.no_speakers or args.review or args.check_speakers):
        parser.error("Recognition options require a new recording.")
    if args.mode == "--qwen-meeting" and args.no_speakers:
        parser.error("Meeting mode requires speakers.")
    if args.review and args.mode != "--qwen-meeting":
        parser.error("--review requires --meeting.")
    if args.prompt and args.mode in ("--qwen", "--qwen-meeting"):
        parser.error("Prompts require Whisper.")
    return args


def options(args):
    flags = [args.mode] if args.mode else []
    if args.language:
        flags.extend(["-l", args.language])
    if args.prompt:
        flags.extend(["-p", args.prompt])
    if args.no_speakers:
        flags.append("--no-speakers")
    if args.check_facts or args.review:
        flags.append("--check-facts")
    if args.check_speakers or args.review:
        flags.append("--check-speakers")
    return submission(flags)


def destination(args):
    name = args.output
    fmt = args.format or (name.suffix[1:].lower() if name else None)
    if not fmt:
        fmt = "txt" if args.operation == "direct" else "json"
    if fmt == "text":
        fmt = "txt"
    if fmt not in ("txt", "json", "vtt", "srt"):
        raise ValueError("Choose -f txt, json, srt or vtt.")
    if name and name.exists():
        raise ValueError("Output already exists.")
    if args.operation == "direct" and not name:
        source = Path("transcript") if "://" in args.items[0] else Path(args.items[0])
        name = source.with_suffix("." + fmt)
        n = 1
        while name.exists():
            name = source.with_name(f"{source.stem}-{n}.{fmt}")
            n += 1
    return name, fmt


async def deliver(remote, tid, name, fmt):
    data = await remote.task("result", tid, fmt)
    if name is None:
        sys.stdout.buffer.write(data)
        return
    with tempfile.TemporaryDirectory(dir=name.parent) as temp:
        draft = Path(temp) / "complete"
        draft.write_bytes(data)
        os.link(draft, name)
    print(name)


async def wait(remote, job, args):
    previous = None
    while True:
        if args.operation != "direct" and (previous is None or args.progress or
                                           job["state"] not in ("queued", "running")) and job != previous:
            print(json.dumps(job), flush=True)
        elif args.operation == "direct" and args.progress and job != previous:
            print(json.dumps(job), file=sys.stderr, flush=True)
        if job["state"] not in ("queued", "running"):
            return job
        previous = job
        await asyncio.sleep(.5)
        job = await remote.task("status", job["id"])


async def run(remote, args):
    if args.live:
        from adapters.remote.live_client import stream
        return await stream(remote, args)
    if args.operation == "list":
        for task in (await remote.request("GET", "tasks")).json()["tasks"]:
            print(json.dumps(task))
        return 0
    value = args.items[0]
    name, fmt = destination(args)
    if args.operation == "result":
        await deliver(remote, value, name, fmt)
        return 0
    if args.operation in ("cancel", "status"):
        print(json.dumps(await remote.task(args.operation, value)))
        return 0
    if args.operation in ("retry", "resume"):
        job = await remote.task(args.operation, value)
    else:
        async with recording(value, remote) as path:
            job = await remote.submit(path, options(args))
    if args.operation == "direct":
        print(f"Remote task {job['id']}", file=sys.stderr)
    try:
        job = await wait(remote, job, args)
    except asyncio.CancelledError:
        await remote.task("cancel", job["id"])
        raise
    if job["state"] != "succeeded":
        print(job.get("error_code") or job["state"], file=sys.stderr)
        if job.get("reason"):
            print(job["reason"], job.get("hint", ""), file=sys.stderr)
        return 130 if job["state"] == "cancelled" else 4
    if args.operation == "direct":
        await deliver(remote, job["id"], name, fmt)
    return 0


async def execute(args):
    fallback = os.environ.pop("ASR_HTTP_TOKEN", "")
    token = os.environ.pop("ASR_TOKEN", "") or fallback
    os.environ.pop("ASR_EXTRA_TOKENS", None)
    if os.name != "nt":
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, asyncio.current_task().cancel)
    async with Remote(args.server, token) as remote:
        return await run(remote, args)


def main(argv):
    try:
        return asyncio.run(execute(parse(argv)))
    except (KeyboardInterrupt, asyncio.CancelledError):
        return 130
    except (httpx.HTTPError, ValueError, OSError, KeyError) as error:
        print(f"Remote transcription failed: {error}", file=sys.stderr)
        return 4
