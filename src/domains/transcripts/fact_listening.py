#!/usr/bin/env python3
"""Build a private, offline listening sheet for an existing checked transcript."""

import argparse
import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path
import random
import subprocess
import tempfile
import wave

from paragraph_audio import (SAMPLE_RATE, check_frames, fingerprint, paragraph_reference,
                             probe_command, verify_audio_track)


def cues(document, *, allow_empty=False):
    review = document.get("fact_review")
    if not isinstance(review, dict):
        raise ValueError("No completed comparison in this transcript")
    rows = []
    for pid, p in enumerate(document["paragraphs"]):
        if type(p.get("id")) is not int or p["id"] != pid:
            raise ValueError("Inconsistent paragraph ID")
        for index, check in enumerate(p.get("fact_checks", [])):
            if (not check["kinds"] or not isinstance(check["kinds"], list)
                    or any(k not in ("negation", "number", "language") for k in check["kinds"])
                    or any(not isinstance(check[k], str) for k in ("primary", "alternate"))):
                raise ValueError("Invalid disagreement")
            # Only fall back to the owning paragraph when the clip is absent.
            whole = "clip" not in check
            _, _, start, end = paragraph_reference(
                document, pid, fact_index=None if whole else index, include_context=whole)
            rows.append(dict(paragraph_id=pid, fact_index=index, start_ms=start, end_ms=end,
                             whole=whole, uncertain=bool(p.get("overlap") or not p.get("speaker")),
                             kinds=check["kinds"], primary=check["primary"],
                             alternate=check["alternate"]))
    if type(review.get("count")) is not int or review["count"] != len(rows):
        raise ValueError("Disagreement count does not match the checked transcript")
    if not rows and not allow_empty:
        raise ValueError("No disagreements to play. This does not establish accuracy.")
    return rows


def unflagged(document, count, *, seed):
    """Sample the audio clock independently of recognized words, including silence."""
    if type(count) is not int or not 1 <= count <= 100:
        raise ValueError("Choose 1 to 100 unflagged intervals")
    if type(seed) is not int or not 0 <= seed < 2**53:
        raise ValueError("Seed must be an integer between 0 and 9007199254740991")
    if "fact_review_unavailable" in document.get("warnings", []):
        raise ValueError("Incomplete fact review")
    flags = cues(document, allow_empty=True)
    offset = document["source"].get("audio_start_ms", 0)
    duration = document["duration"]
    if (type(offset) is not int or offset < 0 or type(duration) not in (int, float)
            or not offset < duration * 1000 < 2**53):
        raise ValueError("Invalid audio clock")
    limit = math.floor(duration * 1000 + .5)
    width = 10000
    blocked = []

    def exclude(a, b):
        blocked.append(((a-offset)//width, (b-offset+width-1)//width))

    for flag in flags:
        exclude(flag["start_ms"], flag["end_ms"])
    parts = document["paragraphs"]
    for p in parts:
        a, b = p["start_ms"], p["end_ms"]
        if (type(a) is not int or type(b) is not int or not offset <= a < b <= limit
                or not isinstance(p["text"], str)):
            raise ValueError("Invalid paragraph")
        if p.get("fact_checks"):
            exclude(a, b)
    # Store runs of free cells, so a malformed duration cannot allocate a huge grid.
    cells = (limit-offset+width-1)//width
    free = []
    cursor = total = 0
    for left, right in [*sorted(blocked), (cells, cells)]:
        if cursor < left:
            free.append((total, cursor))
            total += left-cursor
        cursor = max(cursor, right)
    if total < count:
        raise ValueError(f"Only {total} unflagged intervals available")
    rng = random.Random(seed)
    rows = []
    run = 0
    for i in range(count):
        rank = rng.randrange(i*total//count, (i+1)*total//count)
        while run+1 < len(free) and free[run+1][0] <= rank:
            run += 1
        base, cell = free[run]
        start = offset + (cell + rank - base)*width
        end = min(start+width, limit)
        matches = [p for p in parts if p["start_ms"] < end and p["end_ms"] > start]
        rows.append(dict(start_ms=start, end_ms=end, paragraph_ids=[p["id"] for p in matches],
                         primary="\n".join(f"#{p['id']}  {p['text']}" for p in matches)))
    return rows


def attach_audio(rows, recording, offset, *, duration=None):
    # One continuous decode keeps resampler history and avoids repeated seeks in AAC.
    command = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file,pipe",
               "-i", str(recording), "-map", "0:a:0", "-ac", "1", "-ar", str(SAMPLE_RATE),
               "-f", "s16le", "-acodec", "pcm_s16le", "pipe:1"]
    with tempfile.TemporaryFile() as pcm:
        subprocess.run(command, stdout=pcm, check=True)
        if duration is not None:
            check_frames(pcm.tell()//2, offset, math.floor(duration * 1000 + .5))
        for row in rows:
            start, end = row["start_ms"], row["end_ms"]
            length = (end-start) * SAMPLE_RATE // 1000
            pcm.seek((start-offset) * SAMPLE_RATE // 1000 * 2)
            samples = pcm.read(length * 2)
            check_frames(len(samples)//2, start, end)
            if len(samples) != length * 2:
                raise ValueError("Incomplete audio at requested clip boundary")
            stream = io.BytesIO()
            with wave.open(stream, "wb") as clip:
                clip.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
                clip.writeframes(samples)
            row["wav"] = base64.b64encode(stream.getvalue()).decode("ascii")


def export(transcript, recording, destination, *, sample=None, seed=20261221):
    if destination.suffix.lower() != ".html" or os.path.lexists(destination):
        raise ValueError("Choose an unused .html output path")
    raw = transcript.read_bytes()
    document = json.loads(raw)
    rows = cues(document) if sample is None else unflagged(document, sample, seed=seed)
    recording = recording.resolve(strict=True)
    source = document["source"]
    if not recording.is_file() or fingerprint(recording) != source["sha256"]:
        raise ValueError("Recording does not match the transcript")
    offset = source.get("audio_start_ms", 0)
    metadata = json.loads(subprocess.check_output(probe_command(recording)))
    verify_audio_track(metadata, offset, document["duration"])
    attach_audio(rows, recording, offset, duration=document["duration"] if sample is not None else None)
    if fingerprint(recording) != source["sha256"] or transcript.read_bytes() != raw:
        raise ValueError("Recording or transcript changed during extraction")

    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    payload = dict(document_id=hashlib.sha256(raw).hexdigest(), rows=rows)
    if sample is not None:
        payload["sample_seed"] = seed
    data = json.dumps(payload,
                      ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    with tempfile.TemporaryDirectory(dir=destination.parent) as folder:
        staged = Path(folder)/"sheet"
        staged.write_text(template.replace("%%DATA%%", data), encoding="utf-8")
        staged.chmod(0o600)
        os.link(staged, destination)
    return len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcript", type=Path)
    parser.add_argument("recording", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sample-unflagged", type=int, metavar="N",
                        help="Instead of disagreements, sample N unflagged audio intervals (1..100)")
    parser.add_argument("--seed", type=int, default=20261221, help="Seed for reproducible time sampling")
    args = parser.parse_args()
    try:
        count = export(args.transcript, args.recording, args.output, sample=args.sample_unflagged, seed=args.seed)
    except (ValueError, KeyError, AttributeError, TypeError, OSError, OverflowError,
            subprocess.CalledProcessError, wave.Error) as exc:
        parser.exit(1, f"fact_listening: {exc}\n")
    print(f"Saved {count} listening clips. The private HTML includes audio and transcript excerpts.")
