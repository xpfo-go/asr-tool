"""Retrospective stable onset checks on continuous speech, including missed openings."""

import argparse
from collections import Counter
import json
from pathlib import Path

import jiwer

from evaluation.benchmarks.continuous_replay import KEYS, OTHER_KEYS, score, verified_input
from research.dictation.live_display import stable_character_delays
from evaluation.metrics.metrics import normalize


def chars(text):
    return normalize(text).replace(" ", "")


def openings(words, events):
    """Require both first characters at the correct aligned positions in contiguous order."""
    finals = [e for e in events if e["type"] == "final"]
    ref = "".join(chars(w["text"]) for w in words)
    hyp = "".join(chars(f["text"]) for f in finals)
    owners = [f for f in finals for _ in chars(f["text"])]
    times = stable_character_delays(events)
    if len(times) != len(hyp):
        raise ValueError("Incomplete stable character history")
    matched = {}
    for op in jiwer.process_characters(ref, hyp).alignments[0]:
        if op.type == "equal":
            for i in range(op.ref_start_idx, op.ref_end_idx):
                matched[i] = op.hyp_start_idx + i - op.ref_start_idx
    offset = 0
    results = []
    for w in words:
        unit = chars(w["text"])
        i = offset
        offset += len(unit)
        if not unit:
            continue
        size = min(2, len(unit))
        indices = [matched.get(j) for j in range(i, i+size)]
        status = "missing_or_changed"
        delay = None
        if None not in indices and indices[-1] - indices[0] == size-1:
            status = "outside_interval"
            if all(owners[j]["start"] < w["end"] and owners[j]["end"] > w["start"] for j in indices):
                delay = max(times[j] for j in indices) - w["start"]
                status = "early" if delay < 0 else "stable" if delay <= 1 else "late"
        concurrent = any(v["start"] <= w["start"] < v["end"] and v.get("speaker") != w.get("speaker")
                         for v in words)
        results.append(dict(start=w["start"], end=w["end"], opening=unit[:size], status=status,
                            delay=delay, overlap_at_start=concurrent))
    return results


def audit(folder, logs, keys):
    rows = score(folder, logs, keys=keys)
    for row in rows:
        ref, _, _, _ = verified_input(folder, row["id"])
        events = list(map(json.loads, (logs/(row["id"]+".jsonl")).read_text().splitlines()))
        row["openings"] = openings(ref["words"], events)
        row["opening_counts"] = Counter(item["status"] for item in row["openings"])
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("logs", type=Path)
    parser.add_argument("--other", action="store_true")
    args = parser.parse_args()
    print(json.dumps(audit(args.folder, args.logs, OTHER_KEYS if args.other else KEYS),
                     ensure_ascii=False, indent=2))
