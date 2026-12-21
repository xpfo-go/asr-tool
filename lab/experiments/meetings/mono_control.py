"""One-channel chronological ASR control for whole array development runs."""

import argparse
import json
from pathlib import Path

import soundfile as sf

from lab.metrics.metrics import error_counts
from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_continuous import intervals
from lab.experiments.microphone_array.spatial_meeting import CASES, OTHER_CASES, RATE, reference


def run(cache, key, folder, prepare):
    ref = reference(cache, key)
    if prepare:
        folder.mkdir()
    else:
        rows = [json.loads(line) for line in (folder / "decode.jsonl").read_text().splitlines()]
        decoded = {row["path"]: row for row in rows}
        if len(rows) != len(decoded):
            raise ValueError("Duplicate window")
    pieces = []
    with sf.SoundFile(cache / "cases" / ref["id"] / "audio.wav") as audio:
        if (audio.samplerate, audio.channels, audio.frames) != (RATE, 1, round(ref["duration"]*RATE)):
            raise ValueError("Invalid source")
        for start, end in intervals(audio.frames):
            data = audio.read(end-start, dtype="float32")
            path = folder / f"{key}-{start}-0.wav"
            if prepare:
                sf.write(path, data, RATE, subtype="FLOAT")
                continue
            row = decoded.pop(path.name)
            actual, rate = sf.read(path, dtype="float32")
            if (rate != RATE or row["samples"] != end-start or row["model"] != LARGE_ID or
                    sha256(path) != row["sha256"] or actual.tobytes() != data.tobytes()):
                raise ValueError("Control mismatch")
            pieces.append(row["text"])
    if not prepare:
        if decoded:
            raise ValueError("Unexpected output")
        print(json.dumps(dict(id=key, windows=len(pieces), chronological=error_counts(
            ref["text"], " ".join(pieces), True)), indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("key", choices=CASES + OTHER_CASES)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    run(args.cache, args.key, args.folder, args.prepare)
