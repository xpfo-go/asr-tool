"""Serial file ingestion. The native task store owns inference and retries."""
import argparse
from contextlib import closing, nullcontext
import glob
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from adapters.recognition.qwen.resident import Session, duration
from .library import Tasks, destinations, export, output_options, requested_formats

MEDIA = {".wav", ".flac", ".m4a", ".mp3", ".aac", ".opus", ".ogg", ".aiff",
         ".mp4", ".mov", ".mkv", ".webm", ".avi", ".wma", ".m4v"}


def inputs(names, recursive):
    seen = set()
    for name in names:
        # Keep literal filenames containing square brackets usable.
        paths = [name] if Path(name).exists() else sorted(glob.glob(name, recursive=recursive))
        if not paths and not glob.has_magic(name):
            raise FileNotFoundError(name)
        for raw in paths:
            path = Path(raw)
            if path.is_dir():
                items = path.rglob("*") if recursive else path.iterdir()
                items = sorted(item for item in items if item.suffix.lower() in MEDIA and not item.is_symlink())
            else:
                items = [path]
            for item in items:
                if item.is_file() and (real := item.resolve()) not in seen:
                    seen.add(real)
                    yield real


def changes(args):
    previous, done = {}, {}
    while True:
        current = {}
        for source in inputs(args.files, args.recursive):
            try:
                info = source.stat()
            except FileNotFoundError:
                continue
            current[source] = info.st_size, info.st_mtime_ns, info.st_ino
        if not args.watch:
            if not current:
                raise ValueError("No recordings found.")
            yield list(current)
            return
        stable = [p for p, key in current.items()
                  if key[0] and previous.get(p) == key and done.get(p) != key]
        if stable:
            yield stable
            done.update({p: current[p] for p in stable})
        done = {p: key for p, key in done.items() if p in current}
        previous = current
        time.sleep(args.interval)


def settings(args):
    flags = ["--quality", args.quality] if args.quality != "auto" else []
    if args.scene == "meeting":
        flags.append("--meeting" if sys.platform == "darwin" else "--whisper")
    if args.scene == "interview":
        flags.append("--whisper")
    if args.scene == "subtitles" or args.no_speakers:
        flags.append("--no-speakers")
    if args.engine:
        flags.append(args.engine)
    for flag in ("review", "check_facts", "check_speakers"):
        if getattr(args, flag):
            flags.append("--" + flag.replace("_", "-"))
    if args.language:
        flags.extend(["-l", args.language])
    if args.prompt:
        flags.extend(["-p", args.prompt])
    return flags


def run(tasks, operation):
    command = [tasks.binary, "task", *operation, "--progress"]
    event = None
    with tasks.session.job(tasks.env) as env, subprocess.Popen(command, env=env, stdout=subprocess.PIPE) as child:
        try:
            for line in child.stdout:
                event = json.loads(line)
                if progress := event.get("progress"):
                    print(f"{progress['phase']} {progress['completed'] / progress['total']:.0%}", file=sys.stderr)
                else:
                    print(event["id"], event["state"], event.get("error_code", ""), file=sys.stderr)
        except KeyboardInterrupt:
            if child.poll() is None:
                child.terminate()
            raise
        status = child.wait()
    if status == 130:
        raise KeyboardInterrupt
    if status or not event or event["state"] != "succeeded":
        if event and event.get("reason"):
            raise RuntimeError(f"{event['reason']}: {event.get('hint', '')}")
        raise RuntimeError(f"Transcription failed (exit {status})")
    return event["id"]


def process(tasks, args, source, paths):
    flags = settings(args)
    match = None
    if args.batch and not args.no_history and not args.force:
        found = tasks.call("match", source, *flags)
        match = json.loads(found) if found else None
    if match and match["state"] == "succeeded":
        export(tasks, match["id"], paths, reuse=True)
        print("Reused", match["id"], file=sys.stderr)
        return
    for path in paths.values():
        if os.path.lexists(path):
            raise FileExistsError(f"Choose a new output path: {path}")
        if not path.parent.is_dir():
            raise ValueError(f"Missing output directory: {path.parent}")
    if match and match["state"] == "running":
        raise RuntimeError("Task is already running")
    if match and args.resume:
        task_id = run(tasks, ["resume", match["id"]])
    else:
        task_id = run(tasks, ["run", source, *flags])
    export(tasks, task_id, paths)


def parse(argv):
    batch = argv[0] == "batch"
    parser = argparse.ArgumentParser(prog="asr-tool batch" if batch else "asr-tool")
    parser.add_argument("files", nargs="+", metavar="FILE")
    output_options(parser)
    privacy = parser.add_mutually_exclusive_group()
    privacy.add_argument("--save", action="store_true", help="save a task in local history")
    privacy.add_argument("--no-history", action="store_true", help="use a temporary private task store")
    parser.add_argument("--quality", choices=("auto", "fast", "accurate"), default="auto")
    parser.add_argument("--scene", choices=("meeting", "interview", "subtitles"))
    engine = parser.add_mutually_exclusive_group()
    for key in ("--qwen", "--meeting", "--whisper"):
        engine.add_argument(key, dest="engine", action="store_const", const=key)
    engine.add_argument("--qwen-meeting", dest="engine", action="store_const", const="--meeting")
    parser.add_argument("-l", "--language")
    parser.add_argument("-p", "--prompt")
    for key in ("--no-speakers", "--review", "--check-facts", "--check-speakers"):
        parser.add_argument(key, action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    if batch:
        parser.add_argument("--keep-alive", type=duration, default=0, help="reuse Qwen between jobs, e.g. 10m")
        parser.add_argument("-r", "--recursive", action="store_true")
        parser.add_argument("--watch", action="store_true", help="poll for settled recordings until interrupted")
        parser.add_argument("--interval", type=int, default=5)
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--resume", action="store_true", help="resume failed or interrupted tasks")
        mode.add_argument("--force", action="store_true", help="start a new task even when a transcript exists")
    else:
        parser.set_defaults(recursive=False, watch=False)
    args = parser.parse_intermixed_args(argv[1:] if batch else argv)
    args.batch = batch
    if batch and (args.output or args.interval < 1 or (args.no_history and args.resume)):
        parser.error("Use --output-dir, a positive interval and saved history for --resume.")
    if not batch and (len(args.files) != 1 or not Path(args.files[0]).is_file()):
        parser.error("For multiple recordings or directories use asr-tool batch.")
    if args.scene in ("meeting", "interview") and (args.engine or args.no_speakers):
        parser.error("Meeting and interview presets select their own speaker-aware engine.")
    return args


def transcribe(binary, argv):
    args = parse(argv)
    formats = requested_formats(args, "srt" if args.scene == "subtitles" else
                                "json" if args.review or args.check_facts or args.check_speakers else "txt")
    if (args.review or args.check_facts or args.check_speakers) and "json" not in formats:
        raise ValueError("Include json in --formats to preserve review details.")
    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=True)
    keep = not args.no_history and (args.save or args.batch)
    with closing(Session(getattr(args, "keep_alive", 0))) as session, (
            nullcontext() if keep else tempfile.TemporaryDirectory()) as temporary:
        tasks = Tasks(binary, Path(temporary).resolve() / "tasks" if temporary else None)
        tasks.session = session
        if args.verbose:
            tasks.env["ASR_VERBOSE"] = "1"
        failures = 0
        owners = {}
        for group in changes(args):
            for index, source in enumerate(group, 1):
                print(f"[{index}/{len(group)}] {source}", file=sys.stderr)
                try:
                    paths = destinations(args, source, formats)
                    for path in paths.values():
                        if owners.setdefault(path, source) != source:
                            raise ValueError(f"Output name collision: {path}. Keep exports beside each source.")
                    process(tasks, args, source, paths)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                    if not args.batch:
                        raise
                    print(f"[ERROR] {source}: {exc}", file=sys.stderr)
                    failures += 1
        if failures:
            raise RuntimeError(f"{failures} recording(s) failed")
