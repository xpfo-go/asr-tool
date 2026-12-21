"""Check a narrower attribution timeline without cutting the original ASR waveforms."""

import argparse
import json
from pathlib import Path

import numpy as np

from lab.experiments.microphone_array.beam_levels import HOP
from lab.experiments.microphone_array.beam_transcript import assemble, score, speech_groups
from lab.experiments.microphone_array.beam_vad import MODEL_SHA
from lab.experiments.microphone_array.spatial_activity import turns
from lab.experiments.microphone_array.spatial_meeting import RATE


def retime(meta, original, trimmed, *, protect_spans=False):
    """Intersect attribution with retained activity. Keep original spans on total loss."""
    n = meta["samples"]
    if (original.shape != (n//HOP, meta["directions"]) or original.dtype != bool
            or trimmed.shape != original.shape or trimmed.dtype != bool or (trimmed & ~original).any()):
        raise ValueError("Expected a subset of the original activity")
    spans = [[] for _ in range(meta["directions"])]
    for t in turns(trimmed, n, HOP):
        spans[int(t["speaker"])].append((round(t["start"]*RATE), round(t["end"]*RATE)))
    output = []
    restored = changed = 0
    for g, (i, expected) in zip(meta["groups"], speech_groups(original, n), strict=True):
        if g["direction"] != i or list(map(tuple, g["spans"])) != expected:
            raise ValueError("Groups do not match the original activity")
        kept = []
        for a, b in expected:
            parts = [(max(a, x), min(b, y)) for x, y in spans[i] if x < b and y > a]
            if protect_spans and not parts:
                restored += 1
                parts = [(a, b)]
            kept.extend(parts)
        if not kept:
            restored += 1
            kept = expected
        changed += kept != expected
        output.append(dict(g, spans=kept, source_spans=g["spans"]))
    starts = [g["spans"][0][0] for g in output]
    summary = dict(restored=restored, changed=changed,
                   adjacent_reversals=sum(x > y for x, y in zip(starts, starts[1:])))
    return dict(meta, groups=output), summary


def evaluate(cache, original, trimmed, key, *, protect_spans=False):
    from lab.metrics.metrics import error_counts
    from lab.experiments.microphone_array.spatial_meeting import reference
    meta = assemble(original/(key+"-learned-full"))
    with np.load(original/(key+".npz")) as source, np.load(trimmed/(key+".npz")) as target:
        if (source["source"].item() != meta["source"] or target["source"].item() != meta["source"]
                or "vad" in source or target["vad"].item() != MODEL_SHA
                or set(source["train"]) != set(target["train"])):
            raise ValueError("Incompatible timeline inputs")
        updated, info = retime(meta, source["learned"], target["learned"], protect_spans=protect_spans)
    report = score(cache, key, updated)
    ordered = sorted(updated["groups"], key=lambda g: g["spans"][0][0])
    text = " ".join(g["text"] for g in ordered)
    return dict(**report, **info, protect_spans=protect_spans,
                sorted_by_new_start=error_counts(reference(cache, key)["text"], text, True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("original", type=Path)
    parser.add_argument("trimmed", type=Path)
    parser.add_argument("key")
    parser.add_argument("--protect-spans", action="store_true",
                        help="Restore each unsupported span instead of only fully unsupported groups")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.cache, args.original, args.trimmed, args.key,
                              protect_spans=args.protect_spans), indent=2))
