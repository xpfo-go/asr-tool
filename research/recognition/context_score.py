"""Verify endpoint-only context trials. Deadlines assume zero decoding time."""

import argparse
from collections import Counter
import json
from pathlib import Path

from evaluation.benchmarks.continuous_replay import KEYS, deadline_counts, verified_input
from research.dictation.endpoint_context import LARGE_ID, RATE, ranges
from evaluation.metrics.metrics import error_counts, normalize
from evaluation.validation.provenance import sha256


def compact(text):
    return normalize(text).replace(" ", "")


def suffix(previous, combined, standalone, minimum):
    """Compare normalized ASR characters without rewriting previously delivered text."""
    if len(previous) < minimum or not combined.startswith(previous):
        return standalone
    extra = combined[len(previous):]
    return extra or standalone


def compare(folder, path):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    index = {(r["id"], r["start"], r["end"]): r for r in rows}
    if len(index) != len(rows):
        raise ValueError("Duplicate input")
    totals = {}
    changes = []
    used = set()
    for key in KEYS:
        ref, wav, pcm, rate = verified_input(folder, key)
        digest = sha256(wav)

        def read(start, end):
            identity = (key, start, end)
            row = index[identity]
            used.add(identity)
            if row["sha256"] != digest or row["model"] != LARGE_ID or rate != RATE:
                raise ValueError("Unexpected decoder input")
            return compact(row["text"])

        for seconds in (2, 4, 6):
            intervals = ranges(pcm, seconds)
            for minimum in (0, 1, 4):
                name = f"{seconds}s-prefix{minimum}"
                total = totals.setdefault(name, Counter())
                clips = []
                for i, (start, end) in enumerate(intervals):
                    original = read(start, end)
                    text = original
                    if minimum and i:
                        combined = read(intervals[i-1][0], end)
                        text = suffix(clips[-1]["text"], combined, original, minimum)
                        if text != original:
                            changes.append(dict(id=key, mode=name, start=start/rate, original=original, new=text))
                            total["changed"] += 1
                    clips.append(dict(start=start/rate, end=end/rate, emitted_seconds=end/rate, text=text))
                counts = error_counts(ref["text"], "".join(c["text"] for c in clips), True)
                total.update({k:v for k,v in counts.items() if k != "error_rate"})
                total.update(deadline_counts(ref["words"], clips))
    if used != index.keys():
        raise ValueError("Unverified extra segments")
    return dict(totals=totals, changes=changes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.folder, args.log), indent=2, ensure_ascii=False))
