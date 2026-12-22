"""Offline forced alignment of frozen 1.7B outputs. Never reads reference labels."""

import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/"src/adapters/recognition/qwen"))
try:
    from forced_qwen import ALIGN_ID, align, digest, letters, load_aligner, playback_entry, validated_times
    from qwen_mlx import LARGE_ID, SAMPLE_RATE
finally:
    sys.path.pop(0)


__all__ = [
    "ALIGN_ID", "LARGE_ID", "SAMPLE_RATE", "align", "checked_rows", "digest", "letters",
    "load_aligner", "playback_entry", "playback_index", "run", "validated_times",
]


def run(model_dir, folders, output):
    import mlx.core as mx
    from mlx_audio.stt.utils import load_audio
    model = load_aligner(model_dir)
    mx.eval(model.parameters())
    output.mkdir()
    for folder in folders:
        log = folder/"decode.jsonl"
        fingerprint = digest(log)
        begin = time.monotonic()
        count = 0
        rows = log.read_text().splitlines()
        with (output/(folder.name+".jsonl")).open("x") as stream:
            for i, line in enumerate(rows):
                row = json.loads(line)
                path = folder/f"{i:05d}.wav"
                if (row["model"] != LARGE_ID or row["path"] != path.name
                        or row["sha256"] != digest(path)):
                    raise ValueError("Wrong frozen transcript or audio")
                audio = load_audio(str(path), sr=SAMPLE_RATE)
                if len(audio) != row["samples"]:
                    raise ValueError("Audio length changed")
                items = align(model, audio, row["text"]) if letters(row["text"]) else []
                record = dict(model=ALIGN_ID, transcript=fingerprint, path=path.name,
                              sha256=row["sha256"], items=items)
                print(json.dumps(record, ensure_ascii=False), file=stream, flush=True)
                count += 1
                if count % 100 == 0:
                    print(folder.name, count, len(rows), flush=True)
        if not count or digest(log) != fingerprint:
            raise ValueError("Missing or modified transcript")
        print(folder.name, count, time.monotonic()-begin, mx.get_peak_memory(), flush=True)


def checked_rows(groups, rows, transcript):
    for group, row in zip(groups, rows, strict=True):
        if (row["model"] != ALIGN_ID or row["transcript"] != transcript
                or row["path"] != group["path"] or row["sha256"] != group["sha256"]):
            raise ValueError("Alignment and frozen input differ")
        yield group, row["items"]


def playback_index(groups, rows, transcript):
    entries = []
    for i, (group, items) in enumerate(checked_rows(groups, rows, transcript)):
        a, b = group["spans"][0][0], group["spans"][-1][1]
        entries.append(dict(segment=i, **playback_entry(items, group["text"], a, b)))
    return dict(status="available", model=ALIGN_ID, resolution_seconds=.08,
                approximate=True, segments=entries)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("folders", type=Path, nargs="+")
    args = parser.parse_args()
    run(args.model, args.folders, args.output)
