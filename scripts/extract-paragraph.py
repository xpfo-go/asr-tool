#!/usr/bin/env python3
"""Export a verified transcript paragraph as local mono PCM audio."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import wave


SAMPLE_RATE = 16000


def fingerprint(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def paragraph_reference(path, paragraph_id):
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("Expected a transcript JSON object")
    source = document.get("source")
    digest = source.get("sha256") if isinstance(source, dict) else None
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Transcript has no valid original recording fingerprint")
    paragraphs = document.get("paragraphs")
    if not isinstance(paragraphs, list):
        raise ValueError("Transcript has no paragraphs")
    matches = [p for p in paragraphs if isinstance(p, dict) and
               type(p.get("id")) is int and p["id"] == paragraph_id]
    if len(matches) != 1:
        raise ValueError("Expected one paragraph with the supplied ID")
    start, end = matches[0].get("start_ms"), matches[0].get("end_ms")
    duration = document.get("duration")
    if (type(start) is not int or type(end) is not int or
            type(duration) not in (int, float) or not math.isfinite(duration * 1000) or
            not 0 <= start < end <= math.floor(duration * 1000 + 0.5)):
        raise ValueError("Paragraph audio interval is invalid")
    return digest, start, end


def verify_audio_track(recording):
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe", "-select_streams", "a",
         "-show_entries", "stream=start_time:format=start_time", "-of", "json", str(recording)],
        check=True, stdout=subprocess.PIPE, text=True,
    )
    metadata = json.loads(probe.stdout)
    tracks = metadata.get("streams", [])
    if len(tracks) != 1:
        raise ValueError("Expected exactly one audio track")
    for timeline in (tracks[0], metadata.get("format", {})):
        if "start_time" in timeline and not abs(float(timeline["start_time"])) < 0.001:
            raise ValueError("Expected an audio track with a zero-based timeline")


def extract(transcript, recording, paragraph_id, destination):
    if destination.suffix.lower() != ".wav":
        raise ValueError("Output must have a .wav extension")
    if os.path.lexists(destination):
        raise FileExistsError(f"Output already exists: {destination}")
    if not recording.is_file():
        raise ValueError("Expected a regular local recording")
    digest, start, end = paragraph_reference(transcript, paragraph_id)
    recording = recording.resolve()
    if fingerprint(recording) != digest:
        raise ValueError("Original recording fingerprint does not match the transcript")
    verify_audio_track(recording)

    with tempfile.TemporaryDirectory(prefix=".asr-excerpt-", dir=destination.parent) as work:
        staged = Path(work) / "excerpt.wav"
        subprocess.run(
            ["ffmpeg", "-nostdin", "-n", "-v", "error", "-protocol_whitelist", "file,pipe",
             "-ss", f"{start / 1000:.3f}", "-i", str(recording),
             "-t", f"{(end - start) / 1000:.3f}", "-map", "0:a:0",
             "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(staged)],
            check=True,
        )
        with wave.open(str(staged), "rb") as excerpt:
            expected = (end - start) * SAMPLE_RATE // 1000
            # The published timestamp grid has millisecond precision.
            if excerpt.getnframes() == 0 or abs(excerpt.getnframes() - expected) > SAMPLE_RATE // 1000:
                raise ValueError("The recording does not cover the requested interval")
        if fingerprint(recording) != digest:
            raise ValueError("Original recording fingerprint changed during extraction")
        try:
            os.link(staged, destination)
        except FileExistsError as error:
            raise FileExistsError(f"Output already exists: {destination}") from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcript", type=Path)
    parser.add_argument("recording", type=Path)
    parser.add_argument("paragraph_id", type=int)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        extract(args.transcript, args.recording, args.paragraph_id, args.output)
    except (ValueError, OSError, OverflowError, EOFError, subprocess.CalledProcessError, wave.Error) as error:
        parser.exit(1, f"extract-paragraph: {error}\n")


if __name__ == "__main__":
    main()
