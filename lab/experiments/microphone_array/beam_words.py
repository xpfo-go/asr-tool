"""Estimate speaker activity inside each original ASR crop from aligned word boundaries."""

import argparse
import json
from pathlib import Path

from lab.experiments.microphone_array.beam_align import checked_rows, digest, validated_times
from lab.experiments.microphone_array.beam_transcript import assemble, score
from lab.experiments.microphone_array.spatial_meeting import RATE


def word_spans(items, text, original, gap_ms, *, context_ms=(80, 80)):
    """Bridge short pauses, then add context within the original audio crop."""
    before, after = (round(ms * RATE / 1000) for ms in context_ms)
    if min(before, after) <= 0 or gap_ms < 0:
        raise ValueError("Expected positive context and a nonnegative pause threshold")
    first, last = original[0][0], original[-1][1]
    try:
        validated_times(items, text, last-first)
    except ValueError:
        return original, True
    gap = round(gap_ms * RATE / 1000)
    raw = []
    for item in items:
        left = first + round(item["start"]*RATE)
        right = min(last, first + round(item["end"]*RATE))
        if raw and left - raw[-1][1] <= max(gap, before + after):
            raw[-1][1] = right
        else:
            raw.append([left, right])
    return [[max(first, a-before), min(last, b+after)] for a, b in raw], False


def retime(meta, rows, transcript, gap_ms, *, context_ms=(80, 80)):
    output = []
    fallback = 0
    for group, items in checked_rows(meta["groups"], rows, transcript):
        spans, restored = word_spans(items, group["text"], group["spans"], gap_ms,
                                     context_ms=context_ms)
        fallback += int(restored)
        output.append(dict(group, spans=spans, source_spans=group["spans"]))
    return dict(meta, groups=output), fallback


def evaluate(cache, folder, predictions, key):
    meta = assemble(folder)
    path = predictions/(folder.name+".jsonl")
    rows = list(map(json.loads, path.read_text().splitlines()))
    transcript = digest(folder/"decode.jsonl")
    original = json.loads((folder/"report.json").read_text())
    reports = {}
    for gap in (560, 960):
        candidate, fallback = retime(meta, rows, transcript, gap)
        report = score(cache, key, candidate)
        if any(original[k] != report[k] for k in ("id", "groups", "empty", "chronological", "cp")):
            raise ValueError("The frozen transcript changed")
        reports[str(gap)] = dict(fallback=fallback, **report)
    return dict(id=key, log=digest(path), directions=meta["directions"],
                selected_gap=560 if meta["directions"] == 2 else 960, reports=reports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("room", type=Path)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("keys", nargs="+")
    args = parser.parse_args()
    for key in args.keys:
        print(json.dumps(evaluate(args.cache, args.room/(key+"-learned-full"),
                                  args.predictions, key)), flush=True)
