"""Flag deletions of possible Mandarin negation in an experimental second pass."""

import argparse
import json
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from lab.experiments.microphone_array.beam_guard import paired, write_choice
from lab.experiments.microphone_array.spatial_score import compact


def removed(before, after):
    """Detect local edits. Counting markers can hide deletion followed by insertion."""
    text = compact(before)
    flags = []
    for op in Levenshtein.opcodes(text, compact(after)):
        if op.tag in ("replace", "delete"):
            flags.extend(i for i in range(op.src_start, op.src_end) if text[i] in "不没未无别非勿莫否")
    return flags


def review(original, trial, predictions, output):
    sources = paired(original, trial, predictions, trial.parent)
    first, second = (s[0]["groups"] for s in sources)
    rejected = {}
    for i, (old, new) in enumerate(zip(first, second, strict=True)):
        size = new.get("separated_tail_samples", 0)
        spans = old["spans"][:-1]+[[old["spans"][-1][0], old["spans"][-1][1]+size]]
        if (old["direction"] != new["direction"] or old["path"] != new["path"]
                or new["spans"] != spans or size < 0):
            raise ValueError("Different speech group")
        offsets = removed(old["text"], new["text"])
        if offsets:
            rejected[i] = offsets
    chosen = set(range(len(first))) - rejected.keys()
    write_choice(original, trial, sources, output, chosen, dict(rejected=rejected))
    print(output.name, len(rejected), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("original", "trial", "predictions", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    review(args.original, args.trial, args.predictions, args.output)
