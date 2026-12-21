#!/usr/bin/env python3
"""Export a verified transcript paragraph as local mono PCM audio."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import wave

from paragraph_audio import (check_frames, decode_command, fingerprint, paragraph_reference,
                             probe_command, verify_audio_track)


def extract(transcript, recording, paragraph_id, destination, *, include_context=False, fact_index=None):
    if destination.suffix.lower() != ".wav":
        raise ValueError("Output must have a .wav extension")
    if os.path.lexists(destination):
        raise FileExistsError(f"Output already exists: {destination}")
    if not recording.is_file():
        raise ValueError("Expected a regular local recording")
    document = json.loads(transcript.read_text(encoding="utf-8"))
    digest, offset, start, end = paragraph_reference(document, paragraph_id, include_context=include_context,
                                            fact_index=fact_index)
    recording = recording.resolve()
    if fingerprint(recording) != digest:
        raise ValueError("Original recording fingerprint does not match the transcript")
    probe = subprocess.run(probe_command(recording), check=True, stdout=subprocess.PIPE)
    track = verify_audio_track(json.loads(probe.stdout), offset, document["duration"])

    with tempfile.TemporaryDirectory(prefix=".asr-excerpt-", dir=destination.parent) as work:
        staged = Path(work) / "excerpt.wav"
        subprocess.run([*decode_command(recording, track, start - offset, end - offset), str(staged)], check=True)
        with wave.open(str(staged), "rb") as excerpt:
            check_frames(excerpt.getnframes(), start, end)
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
    parser.add_argument("--include-context", action="store_true",
                        help="Include up to 1.5 seconds before and after for listening")
    parser.add_argument("--fact-index", type=int, help="Play a zero-based fact check clip with its own context")
    args = parser.parse_args()
    try:
        extract(args.transcript, args.recording, args.paragraph_id, args.output,
                include_context=args.include_context, fact_index=args.fact_index)
    except (ValueError, OSError, OverflowError, EOFError, subprocess.CalledProcessError, wave.Error) as error:
        parser.exit(1, f"extract-paragraph: {error}\n")


if __name__ == "__main__":
    main()
