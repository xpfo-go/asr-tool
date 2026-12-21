"""Split previously decoded beams at interrupted pauses, keeping the waveform fixed."""

import argparse
import json
from pathlib import Path

import soundfile as sf

from lab.experiments.microphone_array.beam_transcript import assemble
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_meeting import RATE


def partitions(groups, gap=.32, minimum=1.5):
    """Split only when another direction started during the group and reached the pause."""
    result = []
    for group in groups:
        spans = group["spans"]
        first = 0
        for j in range(1, len(spans)):
            start, end = spans[first][0], spans[-1][1]
            left, right = spans[j-1][1], spans[j][0]
            if right-left < gap*RATE or min(left-start, end-right) < minimum*RATE:
                continue
            if any(other["direction"] != group["direction"] and
                   start < other["spans"][0][0] < right and
                   any(a < right and b > left for a, b in other["spans"]) for other in groups):
                result.append((group, spans[first:j]))
                first = j
        result.append((group, spans[first:]))
    return sorted(result, key=lambda item: (item[1][0][0], item[0]["direction"]))


def split(source, folder):
    meta = assemble(source)
    rows = [json.loads(line) for line in (source/"decode.jsonl").read_text().splitlines()]
    folder.mkdir()
    groups = []
    with (folder/"reuse.jsonl").open("x") as reuse:
        for j, (original, spans) in enumerate(partitions(meta["groups"])):
            name = f"{j:05d}.wav"
            src = source/original["path"]
            dst = folder/name
            if spans == original["spans"]:
                dst.symlink_to(src.resolve())
                row = rows[int(src.stem)]
                print(json.dumps(dict(row, path=name)), file=reuse)
            else:
                offset = original["spans"][0][0]
                audio, rate = sf.read(src, start=spans[0][0]-offset, stop=spans[-1][1]-offset, dtype="float32")
                if rate != RATE or len(audio) != spans[-1][1]-spans[0][0]:
                    raise ValueError("Truncated beam")
                sf.write(dst, audio, rate, subtype="FLOAT")
            groups.append(dict(direction=original["direction"], spans=spans, separated=original["separated"],
                               path=name, sha256=sha256(dst)))
    (folder/"groups.json").write_text(json.dumps(dict(meta, groups=groups), indent=2))


def unchanged_only(original, candidate):
    """Diagnostic control for ordering costs, comparing normalized characters per parent."""
    from collections import defaultdict
    from lab.experiments.microphone_array.spatial_score import compact
    if any(original[k] != candidate[k] for k in ("source", "samples", "directions")):
        raise ValueError("Different recordings or directions")
    children = defaultdict(list)
    for (parent, spans), child in zip(partitions(original["groups"]), candidate["groups"], strict=True):
        if spans != child["spans"] or parent["direction"] != child["direction"]:
            raise ValueError("Unexpected partition")
        children[parent["path"]].append(child)
    result = []
    for parent in original["groups"]:
        parts = children[parent["path"]]
        if len(parts) > 1 and compact(parent["text"]) == compact("".join(p["text"] for p in parts)):
            result.extend(parts)
        else:
            result.append(parent)
    result.sort(key=lambda g: (g["spans"][0][0], g["direction"]))
    return dict(original, groups=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--score-unchanged", nargs=2, metavar=("CACHE", "CASE"))
    args = parser.parse_args()
    if args.score_unchanged:
        from lab.experiments.microphone_array.beam_transcript import score
        meta = unchanged_only(assemble(args.source), assemble(args.folder))
        cache, key = args.score_unchanged
        print(json.dumps(score(Path(cache), key, meta), indent=2))
    else:
        split(args.source, args.folder)
