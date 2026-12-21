"""Compare frozen group timestamps and order, including failed alignments."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from lab.experiments.microphone_array.beam_align import checked_rows, digest, validated_times
from lab.experiments.microphone_array.beam_seek import estimate, seek, summary
from lab.experiments.microphone_array.beam_transcript import assemble
from lab.metrics.metrics import error_counts
from lab.experiments.microphone_array.spatial_meeting import RATE, reference
from lab.experiments.microphone_array.spatial_score import compact

MODES = ("group", "uniform", "active", "forced")


def attach(groups, rows, transcript):
    """Validate every output. Revert the entire group to interpolation for unusable times."""
    failures = Counter()
    result = []
    for group, items in checked_rows(groups, rows, transcript):
        first, last = group["spans"][0][0], group["spans"][-1][1]
        try:
            starts = validated_times(items, group["text"], last-first)
        except ValueError as exc:
            failures[str(exc)] += 1
            result.append(dict(group, starts=None))
        else:
            if len(starts) != len(compact(group["text"])):
                raise ValueError("Normalization changed character offsets")
            result.append(dict(group, starts=starts))
    return result, failures


def clocks(group, offset):
    result = estimate(group, offset)
    starts = group["starts"]
    result["forced"] = result["uniform"] if starts is None else result["group"] + starts[offset]
    return result


def order(groups, mode):
    """Sort unedited groups using the predicted first spoken character."""
    if mode not in ("group", "forced"):
        raise ValueError("Unknown ordering clock")
    ordered = sorted(groups, key=lambda g: clocks(g, 0)[mode])
    old, new = defaultdict(list), defaultdict(list)
    for before, after in zip(groups, ordered, strict=True):
        old[before["direction"]].append(before["path"])
        new[after["direction"]].append(after["path"])
    if old != new:
        raise ValueError("Reordered within a speaker")
    return " ".join(g["text"] for g in ordered), sum(x is not y for x, y in zip(groups, ordered, strict=True))


def evaluate(cache, folder, predictions, key):
    ref = reference(cache, key)
    meta = assemble(folder)
    if meta["source"] != ref["source_audio_sha256"] or meta["samples"] != round(ref["duration"]*RATE):
        raise ValueError("Expected a matching full recording")
    log = predictions/(folder.name+".jsonl")
    groups, failures = attach(meta["groups"], map(json.loads, log.read_text().splitlines()),
                              digest(folder/"decode.jsonl"))
    fallback = 0

    def clock(group, offset):
        nonlocal fallback
        fallback += group["starts"] is None
        return clocks(group, offset)

    rows = seek(ref, groups, clock=clock)
    frozen = json.loads((folder/"seek.json").read_text())
    if frozen["id"] != key:
        raise ValueError("Different playback baseline")
    for before, current in zip(frozen["rows"], rows, strict=True):
        original = dict(current)
        if current["error"] is not None:
            original["error"] = {k: v for k, v in current["error"].items() if k != "forced"}
        if original != before:
            raise ValueError("Playback baseline changed")
    scoring = {}
    for mode in ("group", "forced"):
        text, moved = order(groups, mode)
        scoring[mode] = dict(counts=error_counts(ref["text"], text, True), moved=moved)
    if scoring["group"]["counts"] != json.loads((folder/"report.json").read_text())["chronological"]:
        raise ValueError("Transcript baseline changed")
    return dict(id=key, log=digest(log), groups=len(groups), failures=failures, fallback=fallback,
                seek=summary(rows, MODES), order=scoring, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("room", type=Path)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("keys", nargs="+")
    args = parser.parse_args()
    if len(set(args.keys)) != len(args.keys):
        parser.error("Repeated meeting")
    meetings = [evaluate(args.cache, args.room/(key+"-learned-full"), args.predictions, key)
                for key in args.keys]
    pooled = summary([row for meeting in meetings for row in meeting["rows"]], MODES)
    print(json.dumps(dict(pooled=pooled, meetings=meetings), ensure_ascii=False, indent=2))
