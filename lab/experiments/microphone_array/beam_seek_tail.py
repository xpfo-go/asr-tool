"""Audit unusual playback offsets without applying corrections to a user's transcript."""

import argparse
import json
from pathlib import Path
from statistics import median

from lab.experiments.microphone_array.beam_align import digest, letters, validated_times
from lab.experiments.microphone_array.beam_align_score import attach, clocks
from lab.experiments.microphone_array.beam_seek import seek, summary
from lab.experiments.microphone_array.beam_transcript import assemble
from lab.experiments.microphone_array.spatial_meeting import RATE, reference
from lab.experiments.microphone_array.spatial_score import compact


def prefix_only(items, text, samples):
    """Exclude a final token starting at the crop end. Require complete text agreement."""
    if (len(items) < 2 or items[-1]["start"] != samples/RATE
            or not items[-1]["start"] <= items[-1]["end"] <= samples/RATE+.080001
            or not letters(items[-1]["text"])):
        return []
    tokens = [letters(item["text"]) for item in items]
    if "".join(tokens) != letters(text) or len(letters(text)) != len(compact(text)):
        return []
    try:
        return validated_times(items[:-1], "".join(tokens[:-1]), samples)
    except ValueError:
        return []


def probe(group, offset):
    times = clocks(group, offset)
    local = (group["starts"] or group["prefix"])[offset:offset+4]
    first = times["forced"]
    corrected = first
    if len(local) == 4:
        first = corrected = times["group"] + local[0]
        estimated = median(t-.16*i for i, t in enumerate(local))
        if (estimated-local[0] > .8 and local[2]-local[1] <= .48+1e-6
                and local[3]-local[2] <= .48+1e-6):
            corrected = times["group"] + estimated
    return dict(**times, prefix=first, corrected=corrected)


def evaluate(cache, folder, predictions, key):
    ref = reference(cache, key)
    meta = assemble(folder)
    if meta["source"] != ref["source_audio_sha256"] or meta["samples"] != round(ref["duration"]*RATE):
        raise ValueError("Wrong source")
    path = predictions/(folder.name+".jsonl")
    raw = list(map(json.loads, path.read_text().splitlines()))
    groups, _ = attach(meta["groups"], raw, digest(folder/"decode.jsonl"))
    for g, row in zip(groups, raw, strict=True):
        if g["starts"] is None:
            n = g["spans"][-1][1]-g["spans"][0][0]
            g["prefix"] = prefix_only(row["items"], g["text"], n)
    rows = seek(ref, groups, clock=probe)
    frozen = json.loads((folder/"seek.json").read_text())
    if frozen["id"] != key:
        raise ValueError("Wrong baseline")
    for r, old in zip(rows, frozen["rows"], strict=True):
        err = r["error"]
        baseline = None if err is None else {k: err[k] for k in ("group", "uniform", "active")}
        if dict(r, error=baseline) != old:
            raise ValueError("Playback baseline changed")
    return dict(id=key, log=digest(path), rows=rows)


def stats(rows):
    modes = ("forced", "prefix", "corrected")
    result = summary(rows, modes)
    for mode in modes:
        result[mode]["late_400ms"] = sum(r["error"][mode] > .4 for r in rows if r["error"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "room", "predictions"):
        parser.add_argument(name, type=Path)
    parser.add_argument("keys", nargs="+")
    args = parser.parse_args()
    if len(set(args.keys)) != len(args.keys):
        parser.error("Repeated meeting")
    meetings = [evaluate(args.cache, args.room/(k+"-learned-full"), args.predictions, k)
                for k in args.keys]
    print(json.dumps(dict(pooled=stats([r for m in meetings for r in m["rows"]]), meetings=meetings)))
