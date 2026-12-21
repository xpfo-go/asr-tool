"""Measure the best possible CER from selecting one existing final per interval.

Only the oracle sees the reference. Switching here cannot change the decoder
history that produced a later alternative. This is an offline diagnostic.
"""

import argparse
import json
from pathlib import Path

from evaluation.benchmarks.continuous_replay import KEYS, OTHER_KEYS, reference_for, score
from evaluation.metrics.metrics import normalize
from research.recognition.mlx_qwen_candidate import LARGE_ID, Q8_ID
from rapidfuzz.distance import Levenshtein


def compact(text):
    return normalize(text).replace(" ", "")


def minimum_errors(reference, choices):
    """Extend a Levenshtein column along each branch, merging only at endpoints."""
    column = list(range(len(reference)+1))
    for options in choices:
        if not options:
            raise ValueError("Missing segment candidates")
        merged = None
        for option in set(options):
            previous = column
            for c in option:
                current = [previous[0]+1]
                for i, r in enumerate(reference, 1):
                    current.append(min(previous[i]+1, current[-1]+1, previous[i-1]+(c != r)))
                previous = current
            merged = previous if merged is None else list(map(min, merged, previous))
        column = merged
    return column[-1]


def compare(reference, small, large):
    ref = compact(reference)
    choices = [(compact(a), compact(b)) for a, b in zip(small, large, strict=True)]
    if not choices or not ref:
        raise ValueError("Empty reference or candidate stream")
    # Include a reference-free control because deletion dominates the error
    # count. Always break length ties in favor of the designated model.
    streams = dict(small="".join(a for a, b in choices), large="".join(b for a, b in choices),
                   longer_small_tie="".join(max(a, b, key=len) for a, b in choices),
                   longer_large_tie="".join(max(b, a, key=len) for a, b in choices))
    return dict(length=len(ref), segments=len(choices), disagreements=sum(a != b for a, b in choices),
                oracle=minimum_errors(ref, choices),
                **{name: Levenshtein.distance(ref, text) for name, text in streams.items()})


def paired(audio, small, large):
    keys = KEYS + OTHER_KEYS
    reports = [score(audio, directory, keys=keys) for directory in (small, large)]
    rows = []
    for key, a, b in zip(keys, *reports, strict=True):
        streams = []
        for row, directory, model in [(a, small, Q8_ID), (b, large, LARGE_ID)]:
            if row["settings"]["model"] != model or row["settings"]["paced"] is not True:
                raise ValueError("Expected paired paced 8-bit models")
            events = map(json.loads, (directory/(key+".jsonl")).read_text().splitlines())
            streams.append([(e["start"], e["end"], e["text"]) for e in events if e["type"] == "final"])
        if [x[:2] for x in streams[0]] != [x[:2] for x in streams[1]]:
            raise ValueError("Incompatible final boundaries")
        ref, _ = reference_for(key)
        result = compare(ref["text"], *[[text for _, _, text in stream] for stream in streams])
        if result["small"] != a["final_cer"]["errors"] or result["large"] != b["final_cer"]["errors"]:
            raise ValueError("Disagreement with complete recording score")
        rows.append(dict(id=key, small_sha256=a["output_sha256"], large_sha256=b["output_sha256"], **result))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("audio", "small", "large"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(paired(args.audio, args.small, args.large), indent=2))
