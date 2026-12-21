"""Re-decode PCM review clips without loading reference text or prior outputs."""

import argparse
import json
from pathlib import Path

from evaluation.benchmarks.balanced_replay import MODELS, decoder, settings
from research.meetings.boundary_probe import RATE, digest, read_pcm
from evaluation.benchmarks.candidates import validate_firered_aed_log, validate_text


def decode(folder, mode, run):
    for path in sorted(folder.glob("*.wav")):
        pcm = read_pcm(path)
        result = run(pcm)
        yield dict(name=path.name, sha256=digest(path), model=MODELS[mode],
                   settings=settings(mode), windows=[dict(start=0, end=len(pcm)/RATE,
                                                          samples=len(pcm), result=result)])


def checked(folder, rows, mode, log):
    paths = {p.name: p for p in folder.glob("*.wav")}
    if not paths or len(rows) != len(paths) or {r["name"] for r in rows} != set(paths):
        raise ValueError("Incomplete or duplicate control decodes")
    results = {}
    for row in rows:
        path = paths[row["name"]]
        window, = row["windows"]
        result = window["result"]
        if (row["model"] != MODELS[mode] or row["settings"] != settings(mode)
                or row["sha256"] != digest(path) or window["samples"] != len(read_pcm(path))
                or window["start"] != 0 or window["end"] != window["samples"] / RATE):
            raise ValueError("Changed clip, decoder or coverage")
        if mode == "fr":
            try:
                validate_firered_aed_log(log, row)
            except ValueError as exc:
                if "truncated by the decoder limit" not in str(exc):
                    raise
                results[path.name] = None
                continue
        elif not 0 <= result["generation_tokens"] < 320:
            raise ValueError("Incomplete MLX output")
        validate_text(result["text"])
        results[path.name] = result["text"]
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("fr", "large"))
    parser.add_argument("model", type=Path)
    parser.add_argument("folders", type=Path, nargs="+")
    args = parser.parse_args()
    run = decoder(args.mode, args.model)
    for folder in args.folders:
        with (folder.parent / f"{folder.name}-{args.mode}.jsonl").open("x") as out:
            for row in decode(folder, args.mode, run):
                print(json.dumps(row, ensure_ascii=False), file=out, flush=True)
