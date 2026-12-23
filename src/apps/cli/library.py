"""Search and export previously published tasks without initializing an ASR engine."""
import argparse
from contextlib import contextmanager
import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import wave

from domains.transcripts.paragraph_audio import (SAMPLE_RATE, check_frames, decode_command, fingerprint,
                                                paragraph_reference, probe_command, verify_audio_track)
from domains.transcripts.search import search_text, search_paragraphs

FORMATS = ("txt", "srt", "vtt", "json")


class Tasks:
    def __init__(self, binary, directory=None):
        self.binary = binary
        self.env = dict(os.environ)
        if directory:
            self.env["ASR_TASK_DIRECTORY"] = str(directory)

    def call(self, *args):
        return subprocess.check_output([self.binary, "task", *args], env=self.env)

    def catalog(self):
        return [json.loads(line) for line in self.call("catalog").splitlines()]

    def result(self, task_id, fmt="json"):
        return self.call("result", task_id, "-f", fmt)


def resolve(rows, selector):
    if selector == "last":
        for row in rows:
            if row["state"] == "succeeded":
                return row
        raise ValueError("No saved transcript. Use --save when transcribing.")
    if not re.fullmatch("[a-f0-9]{6,32}", selector):
        raise ValueError("Use last or at least six lowercase characters of a task ID.")
    matches = [row for row in rows if row["id"].startswith(selector)]
    if not matches:
        raise ValueError("Task not found")
    if len(matches) > 1:
        raise ValueError("Ambiguous ID. Use a longer prefix.")
    if matches[0]["state"] != "succeeded":
        raise ValueError(f"Task is {matches[0]['state']}")
    return matches[0]


def history(rows, args):
    if args.limit < 1:
        raise ValueError("Use a positive history limit")
    for row in rows[:args.limit]:
        print(json.dumps(row, ensure_ascii=False) if args.json else
              f"{row['id'][:10]}  {row['state']:10}  {Path(row['path']).name}")


def search(tasks, rows, args):
    needle = search_text(args.query)
    if not needle or args.limit < 1:
        raise ValueError("Use a nonempty phrase and a positive result limit.")
    items = [resolve(rows, args.task)] if args.task else rows
    count = 0
    for row in items:
        if row["state"] != "succeeded":
            continue
        data = json.loads(tasks.result(row["id"]))
        paragraphs = [SimpleNamespace(**{"speaker": None, **p}) for p in data["paragraphs"]]
        for paragraph, following in search_paragraphs(paragraphs, 0, needle):
            parts = [paragraph, following] if following else [paragraph]
            hit = dict(task_id=row["id"], file=Path(row["path"]).name,
                       paragraph_ids=[p.id for p in parts], start_ms=paragraph.start_ms,
                       end_ms=parts[-1].end_ms, speaker=paragraph.speaker, text=" ".join(p.text for p in parts))
            print(json.dumps(hit, ensure_ascii=False) if args.json else
                  f"{row['id'][:10]}  {hit['file']}  #{paragraph.id}  "
                  f"{paragraph.start_ms / 1000:.3f}–{hit['end_ms'] / 1000:.3f}s  {hit['text']}")
            count += 1
            if count == args.limit:
                return


@contextmanager
def publish(path):
    # Stage beside the destination, then publish without overwriting an existing file.
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "output"
        yield staged
        if os.name == "nt":
            staged.rename(path)  # On Windows rename fails if the destination exists.
        else:
            os.link(staged, path)


def requested_formats(args, default):
    names = args.formats.split(",") if args.formats else []
    names.extend(getattr(args, "selected", None) or [])
    if not names and args.output and args.output.suffix:
        names = [args.output.suffix[1:].lower()]
    if any(name not in FORMATS for name in names):
        raise ValueError("Expected comma-separated txt,srt,vtt,json")
    return list(dict.fromkeys(names or [default]))


def destinations(args, source, formats):
    if args.output:
        if len(formats) > 1:
            raise ValueError("For multiple formats use --output-dir instead of -o.")
        return {formats[0]: args.output}
    folder = args.output_dir or source.parent
    return {fmt: folder / (source.stem + "." + fmt) for fmt in formats}


def export(tasks, task_id, paths, *, reuse=False):
    for fmt, path in paths.items():
        data = tasks.result(task_id, fmt)
        if reuse and not path.is_symlink() and path.is_file() and path.read_bytes() == data:
            continue
        with publish(path) as staged:
            staged.write_bytes(data)
        print(path)


def time_ms(value):
    if len(value) > 18 or not re.fullmatch(r"(?:[0-9]+:){0,2}[0-9]+(?:\.[0-9]{1,3})?", value):
        raise ValueError("Use seconds, MM:SS or HH:MM:SS")
    parts = value.split(":")
    if any(float(x) >= 60 for x in parts[1:]):
        raise ValueError("Invalid minutes or seconds")
    return round(sum(float(x) * 60 ** i for i, x in enumerate(reversed(parts))) * 1000)


def excerpt(document, args):
    if args.paragraph is not None:
        return paragraph_reference(document, args.paragraph)
    if not math.isfinite(args.seconds):
        raise ValueError("Invalid clip length")
    start = time_ms(args.at)
    offset = document["source"].get("audio_start_ms", 0)
    end = min(round(document["duration"] * 1000), start + round(args.seconds * 1000))
    if not (offset <= start < end and 0 < args.seconds <= 60):
        raise ValueError("Choose an audio position within the recording and a length up to 60 seconds.")
    return document["source"]["sha256"], offset, start, end


def replay(tasks, row, args):
    document = json.loads(tasks.result(row["id"]))
    digest, offset, start, end = excerpt(document, args)
    path = Path(row["path"])
    if not path.is_file() or fingerprint(path) != digest:
        raise ValueError("Original recording missing or changed.")
    metadata = json.loads(subprocess.check_output(probe_command(path), timeout=30))
    track = verify_audio_track(metadata, offset, document["duration"])
    cmd = decode_command(path, track, start - offset, end - offset)
    pcm = subprocess.check_output([*cmd, "-f", "s16le", "pipe:1"], timeout=180)
    check_frames(len(pcm) // 2, start, end)
    if fingerprint(path) != digest:
        raise ValueError("Recording changed during extraction.")
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        stream.writeframes(pcm)
    if args.output:
        with publish(args.output) as staged:
            staged.write_bytes(output.getvalue())
        print(args.output)
    elif sys.platform == "win32":
        import winsound
        winsound.PlaySound(output.getvalue(), winsound.SND_MEMORY)
    elif sys.platform == "darwin":
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "clip.wav"
            clip.write_bytes(output.getvalue())
            subprocess.run(["afplay", clip], check=True)
    else:
        subprocess.run(["ffplay", "-v", "error", "-nodisp", "-autoexit", "-i", "pipe:0"],
                       input=output.getvalue(), check=True)


def output_options(parser):
    dest = parser.add_mutually_exclusive_group()
    dest.add_argument("-o", "--output", type=Path)
    dest.add_argument("--output-dir", type=Path)
    parser.add_argument("--formats", "-f", "--format", help="comma-separated txt,srt,vtt,json")


def main(binary, argv):
    action = argv[0]
    if action == "plan":
        from .plan import plan
        return plan(binary, argv[1:])
    if action not in ("history", "search", "export", "replay"):
        from .batch import transcribe
        return transcribe(binary, argv)
    parser = argparse.ArgumentParser(prog="asr-tool " + action)
    if action in ("history", "search"):
        parser.add_argument("--limit", type=int, default=20)
        parser.add_argument("--json", action="store_true", help="one JSON object per line")
        if action == "search":
            parser.add_argument("query")
            parser.add_argument("--task", help="last or task ID")
    else:
        parser.add_argument("task", nargs="?", default="last")
        if action == "export":
            output_options(parser)
            for fmt in FORMATS:
                parser.add_argument("--" + fmt, action="append_const", const=fmt, dest="selected")
        else:
            location = parser.add_mutually_exclusive_group(required=True)
            location.add_argument("--at", help="seconds, MM:SS or HH:MM:SS")
            location.add_argument("--paragraph", type=int)
            parser.add_argument("--seconds", type=float, default=10)
            parser.add_argument("-o", "--output", type=Path, help="save a WAV instead of playing")
    args = parser.parse_args(argv[1:])
    tasks = Tasks(binary)
    rows = tasks.catalog()
    if action == "history":
        return history(rows, args)
    if action == "search":
        return search(tasks, rows, args)
    row = resolve(rows, args.task)
    if action == "replay":
        return replay(tasks, row, args)
    formats = requested_formats(args, "txt")
    if not args.output and not args.output_dir and len(formats) == 1:
        sys.stdout.buffer.write(tasks.result(row["id"], formats[0]))
    else:
        if args.output_dir:
            args.output_dir.mkdir(parents=True, exist_ok=True)
        export(tasks, row["id"], destinations(args, Path(row["path"]), formats))
