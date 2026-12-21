"""Evaluate insertion of competing remarks at aligned punctuation without changing words."""

from bisect import bisect_right
from collections import defaultdict
import re

from lab.experiments.microphone_array.beam_align_score import clocks
from lab.experiments.microphone_array.spatial_meeting import RATE
from lab.experiments.microphone_array.spatial_score import compact


def interleave(groups, gap=.48, *, punctuation=True):
    """Split at separated character onsets when a competitor started in the meantime."""
    first = [clocks(g, 0)["forced"] for g in groups]
    onsets = sorted(first)
    pieces = []
    for i, group in enumerate(groups):
        text = group["text"]
        times = group["starts"]
        start = first[i]
        begin = offset = 0
        if times is not None:
            origin = group["spans"][0][0]/RATE
            boundary = r"[。！？，；]" if punctuation else r"."
            for match in re.finditer(boundary, text):
                cut = match.end()
                j = len(compact(text[:cut]))
                if min(j-offset, len(times)-j) < 3 or times[j]-times[j-1] < gap-1e-6:
                    continue
                t = origin + times[j]
                next_group = bisect_right(onsets, start)
                if next_group == len(onsets) or onsets[next_group] >= t:
                    continue
                pieces.append((start, i, text[begin:cut]))
                start, begin, offset = t, cut, j
        pieces.append((start, i, text[begin:]))
    pieces.sort(key=lambda p: (p[0], p[1]))
    old, new = defaultdict(str), defaultdict(str)
    for g in groups:
        old[g["direction"]] += g["text"]
    for _, i, text in pieces:
        new[groups[i]["direction"]] += text
    if old != new:
        raise ValueError("Within-direction text changed")
    return pieces


def evaluate(cache, folder, predictions, key):
    import json
    from lab.experiments.microphone_array.beam_align_score import attach, digest, order
    from lab.experiments.microphone_array.beam_transcript import assemble
    from lab.metrics.metrics import error_counts
    from lab.experiments.microphone_array.spatial_meeting import reference

    ref = reference(cache, key)
    meta = assemble(folder)
    if meta["source"] != ref["source_audio_sha256"] or meta["samples"] != round(ref["duration"]*RATE):
        raise ValueError("Wrong meeting")
    log = predictions/(folder.name+".jsonl")
    groups, _ = attach(meta["groups"], map(json.loads, log.read_text().splitlines()),
                       digest(folder/"decode.jsonl"))
    scores = {}
    for mode in ("group", "forced"):
        scores[mode] = error_counts(ref["text"], order(groups, mode)[0], True)
    for mark in (True, False):
        for gap in (.48, .72, 1.):
            pieces = interleave(groups, gap, punctuation=mark)
            text = " ".join(p[2] for p in pieces)
            scores[f"{'punct' if mark else 'any'}-{gap}"] = dict(
                splits=len(pieces)-len(groups), **error_counts(ref["text"], text, True))
    return dict(id=key, directions=meta["directions"], scores=scores)


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("room", type=Path)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("keys", nargs="+")
    args = parser.parse_args()
    for key in args.keys:
        report = evaluate(args.cache, args.room/(key+"-learned-full"), args.predictions, key)
        print(json.dumps(report), flush=True)
