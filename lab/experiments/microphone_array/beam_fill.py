"""Insert individually verified missing crops without editing an existing decode."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from lab.experiments.microphone_array.beam_guard import read_source
from lab.experiments.microphone_array.beam_islands import ERES_SHA
from lab.experiments.microphone_array.beam_levels import HOP
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import separate, templates
from lab.experiments.microphone_array.spatial_meeting import RATE
from lab.experiments.microphone_array.spatial_score import compact


def expanded(candidates, samples, tail_frames):
    """Retain the voice decision on the core. Stop context at the next same-track crop."""
    if tail_frames not in range(5):
        raise ValueError("Expected at most four additional frames")
    later = {}
    selected = []
    for row in reversed(candidates):
        if row["margin"] <= 0:
            continue
        i = row["direction"]
        end = min(later.get(i, samples), row["end"]+tail_frames*HOP)
        if end < row["end"]:
            raise ValueError("Overlapping or truncated candidate")
        later[i] = row["start"]
        selected.append(dict(row, end=end))
    return selected[::-1]


def prepare(path, source, grid, output, tail_frames=0):
    report = json.loads(path.read_text())
    if (sha256(source) != report["source"] or sha256(grid) != report["grid"]
            or source.stem != grid.stem or report["model"] != ERES_SHA):
        raise ValueError("Different recording or voice model")
    cov = templates(source, np.load(grid))
    groups = []
    output.mkdir()
    with sf.SoundFile(source) as audio:
        if audio.channels != 8 or audio.samplerate != RATE:
            raise ValueError("Wrong recording geometry")
        for row in expanded(report["candidates"], audio.frames, tail_frames):
            i, a, b = row["direction"], row["start"], row["end"]
            if i not in range(len(cov)) or not 0 <= a < b <= audio.frames:
                raise ValueError("Invalid candidate crop")
            audio.seek(a)
            pcm = separate(audio.read(b-a, dtype="float32"), cov)[i]
            name = output/f"{len(groups):05d}.wav"
            sf.write(name, pcm, RATE, subtype="FLOAT")
            groups.append(dict(path=name.name, direction=i, spans=[[a, b]], separated=True,
                               sha256=sha256(name), margin=row["margin"]))
        meta = dict(source=report["source"], samples=audio.frames, directions=len(cov),
                    count_provided=False, groups=groups, parent=report["decode"],
                    tail_frames=tail_frames, evidence=sha256(path))
    if sha256(source) != report["source"] or not groups:
        raise ValueError("Changed source or no supplemental audio")
    with (output/"groups.json").open("x") as f:
        json.dump(meta, f, indent=2)
    print(source.stem, len(groups), flush=True)


def sequence(base, extra, threshold):
    if not np.isfinite(threshold) or not 0 <= threshold <= 2:
        raise ValueError("Invalid margin")
    if any(base[k] != extra[k] for k in ("samples", "source", "directions")):
        raise ValueError("Different meeting")
    rows = [(0, j, g) for j, g in enumerate(base["groups"])]
    for j, g in enumerate(extra["groups"]):
        if not np.isfinite(g["margin"]):
            raise ValueError("Invalid voice evidence")
        if g["margin"] > threshold and compact(g["text"]):
            rows.append((1, j, g))
    rows.sort(key=lambda t: (t[2]["spans"][0][0], t[2]["direction"]))
    last = [0]*base["directions"]
    for _, _, group in rows:
        d = group["direction"]
        if group["spans"][0][0] < last[d]:
            raise ValueError("Supplement overlaps a frozen crop")
        last[d] = group["spans"][-1][1]
    return rows


def merge(original, predictions, extra, output, threshold):
    sources = [read_source(original, predictions), read_source(extra, extra.parent)]
    base, trial = (s[0] for s in sources)
    if trial["parent"] != sources[0][3]["decode"]:
        raise ValueError("Wrong parent draft")
    order = sequence(base, trial, threshold)
    output.mkdir()
    groups, aligned = [], []
    log = output/"decode.jsonl"
    with log.open("x") as f:
        for k, (origin, j, g) in enumerate(order):
            _, lines, rows, _ = sources[origin]
            name = f"{k:05d}.wav"
            (output/name).symlink_to(((original, extra)[origin]/g["path"]).resolve(strict=True))
            group = dict(g, path=name, prior_path=g["path"], added=bool(origin))
            del group["text"]
            groups.append(group)
            print(json.dumps(dict(json.loads(lines[j]), path=name), ensure_ascii=False), file=f)
            aligned.append(dict(rows[j], path=name))
    meta = dict(base, groups=groups, threshold=threshold, provenance=[s[3] for s in sources])
    with (output/"groups.json").open("x") as f:
        json.dump(meta, f, indent=2)
    fingerprint = sha256(log)
    with (output.parent/(output.name+".jsonl")).open("x") as f:
        for row in aligned:
            print(json.dumps(dict(row, transcript=fingerprint), ensure_ascii=False), file=f)
    verified = read_source(output, output.parent)[0]
    if [x["text"] for x in verified["groups"] if not x["added"]] != [x["text"] for x in base["groups"]]:
        raise ValueError("A frozen group changed")
    print(output.name, len(groups)-len(base["groups"]), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare", nargs=3, type=Path, metavar=("REPORT", "SOURCE", "GRID"))
    action.add_argument("--merge", nargs=3, type=Path, metavar=("ORIGINAL", "PREDICTIONS", "EXTRA"))
    parser.add_argument("--margin", type=float, default=.1)
    parser.add_argument("--tail-frames", type=int, choices=range(5), default=0)
    args = parser.parse_args()
    if args.prepare:
        prepare(*args.prepare, args.folder, args.tail_frames)
    else:
        merge(*args.merge, args.folder, args.margin)
