"""Flag disputed phrases between two aligned drafts without reading annotations."""

import argparse
from collections import Counter
import json
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from lab.experiments.microphone_array.beam_align_score import attach, clocks
from lab.experiments.microphone_array.beam_guard import read_source
from lab.experiments.microphone_array.beam_phrases import occurrences
from lab.experiments.microphone_array.spatial_meeting import RATE
from lab.experiments.microphone_array.spatial_score import compact


def stream(groups, direction):
    """Find phrases within a crop. Match once in the whole direction's character stream."""
    texts, entries = [], {}
    offset = 0
    for g in groups:
        if g["direction"] != direction:
            continue
        text = compact(g["text"])
        for category, match in occurrences(text):
            phrase = match.group()
            start = clocks(g, match.start())["forced"]
            entries[category, offset+match.start()] = dict(
                direction=direction, category=category, phrase=phrase, start=start,
                timing="uniform" if g["starts"] is None else "forced",
                path=g["path"], text=g["text"])
        offset += len(text)
        texts.append(text)
    return "".join(texts), entries


def changes(before, after, direction):
    a, left = stream(before, direction)
    b, right = stream(after, direction)
    equal = {}
    for op in Levenshtein.opcodes(a, b):
        if op.tag == "equal":
            for i in range(op.src_start, op.src_end):
                equal[i] = op.dest_start + i-op.src_start
    for key, old in list(left.items()):
        category, i = key
        if i not in equal:
            continue
        j = equal[i]
        new = right.get((category, j))
        if (new and new["phrase"] == old["phrase"] and abs(new["start"]-old["start"]) <= 1
                and all(equal.get(i+k) == j+k for k in range(len(old["phrase"])))):
            del left[key]
            del right[category, j]
    for side, unmatched, other in (("before", left, after), ("after", right, before)):
        for entry in unmatched.values():
            t = entry["start"]
            nearby = [dict(path=g["path"], text=g["text"]) for g in other
                      if g["direction"] == direction and g["spans"][0][0]/RATE < t+1
                      and g["spans"][-1][1]/RATE > t-1]
            peers = [dict(direction=p["direction"], path=p["path"], start=p["start"],
                          timing=p["timing"], text=p["text"])
                     for p in contemporaries(before if side == "before" else after, entry)]
            yield dict(**entry, side=side, nearby=nearby, peers=peers)


def contemporaries(groups, entry):
    """Flag a possible simultaneous echo. Never remove a genuine repeated phrase."""
    for g in groups:
        if g["direction"] == entry["direction"]:
            continue
        if (g["spans"][0][0]/RATE > entry["start"]+1
                or g["spans"][-1][1]/RATE < entry["start"]-1):
            continue
        _, phrases = stream([g], g["direction"])
        for p in phrases.values():
            if (p["category"] == entry["category"] and p["phrase"] == entry["phrase"]
                    and abs(p["start"]-entry["start"]) <= 1):
                yield p


def compare(before, after):
    sources = [read_source(folder, folder.parent) for folder in (before, after)]
    first, second = (s[0] for s in sources)
    if any(first[k] != second[k] for k in ("source", "directions", "samples")):
        raise ValueError("Different recordings or direction counts")
    streams = [attach(meta["groups"], rows, hashes["decode"])[0]
               for meta, _, rows, hashes in sources]
    items = [item for d in range(first["directions"]) for item in changes(*streams, d)]
    counts = {side: Counter(x["category"] for x in items if x["side"] == side)
              for side in ("before", "after")}
    return dict(source=first["source"], inputs=[s[3] for s in sources], counts=counts,
                items=sorted(items, key=lambda x: x["start"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.before, args.after), ensure_ascii=False, indent=2))
