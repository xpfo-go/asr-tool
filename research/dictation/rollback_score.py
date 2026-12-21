"""Measure rollback quality and generation work, without claiming paced latency."""

import argparse
from collections import Counter
import json
from pathlib import Path

from evaluation.benchmarks.continuous_replay import KEYS, verified_input
from evaluation.metrics.metrics import error_counts
from evaluation.validation.provenance import sha256
from research.dictation.rollback_probe import LARGE_ID


def summarize(folder, log):
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    if not rows:
        raise ValueError("Empty rollback log")
    refresh = rows[0].get("refresh_final", False)
    reset = rows[0].get("reset", 10)
    warmup = rows[0].get("warmup", 2)
    if reset not in (10, 30) or warmup not in (2, 4):
        raise ValueError("Invalid schedule")
    index = {(r["id"], r["start"], r["end"], r["rollback"]):r for r in rows}
    if len(index) != len(rows):
        raise ValueError("Duplicate or missing outputs")
    totals = {k:Counter() for k in ((5,) if refresh else (0, 5, 10))}
    details = []
    for key in KEYS:
        ref, path, pcm, rate = verified_input(folder, key)
        digest = sha256(path)
        for k, total in totals.items():
            finals = []
            for start in range(0, len(pcm), reset*rate):
                previous = ""
                for step in range(1, reset//2+1):
                    end = min(start+step*2*rate, len(pcm))
                    row = index.pop((key, start, end, k))
                    if (row["sha256"] != digest or row["model"] != LARGE_ID or
                            row.get("warmup", 2) != warmup or row.get("reset", 10) != reset or
                            not previous.startswith(row["prefix"]) or not row["text"].startswith(row["prefix"]) or
                            row.get("refresh_final", False) != refresh or
                            ((step <= warmup or not k) and row["prefix"]) or
                            (refresh and (step == reset//2 or end == len(pcm)) and row["prefix"])):
                        raise ValueError("Inconsistent prefix or input")
                    previous = row["text"]
                    total.update(tokens=row["tokens"], seconds=row["elapsed"], updates=1,
                                 conditioned=int(bool(row["prefix"])))
                    if end == len(pcm):
                        break
                finals.append(previous)
            costs = error_counts(ref["text"], " ".join(finals), True)
            total.update({name: value for name, value in costs.items() if name != "error_rate"})
            details.append(dict(id=key, rollback=k, costs=costs, finals=finals))
    if index:
        raise ValueError("Unexpected extra outputs")
    return dict(refresh_final=refresh, reset=reset, warmup=warmup, totals=totals, details=details)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.folder, args.log), indent=2, ensure_ascii=False))
