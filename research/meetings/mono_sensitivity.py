"""Separate overlap-order sensitivity and literal marker diagnostics from official scores."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from evaluation.metrics.metrics import error_counts, normalize
from evaluation.validation.mono_audit import inventory, read, verified
from evaluation.validation.number_audit import audit as numbers


def midpoint(units):
    # Only chronological order can vary. Never swap adjacent turns of one speaker.
    order = sorted(range(len(units)), key=lambda i: units[i]["start"] + units[i]["end"])
    last = {}
    for i in order:
        speaker = units[i]["speaker"]
        if i < last.get(speaker, -1):
            raise ValueError("Midpoint would change within-speaker order")
        last[speaker] = i
    return order


def compare_order(ref, rows):
    units = ref["words"]
    if any(u["start"] >= u["end"] for u in units) or any(
            a["start"] > b["start"] for a, b in zip(units, units[1:])):
        raise ValueError("Expected start-ordered positive intervals")
    order = midpoint(units)
    source = " ".join(units[i]["text"] for i in order)
    hypothesis = "".join(r["aligned"] for r in rows)
    return dict(original=sum(r["errors"] for r in rows), midpoint=error_counts(source, hypothesis, True)["errors"],
                changed_positions=sum(j != i for j, i in enumerate(order)), length=sum(r["length"] for r in rows))


def marker_counts(text, output, pattern):
    """Only mark source-side deletions and substitutions, never neighbouring insertions."""
    import jiwer
    clean = lambda value: normalize(value).replace(" ", "")
    positions = set()
    for match in re.finditer(pattern, text):
        positions.update(range(len(clean(text[:match.start()])), len(clean(text[:match.end()]))))
    counts = Counter(marked=len(positions))
    for op in jiwer.process_characters(clean(text), clean(output)).alignments[0]:
        if op.type != "insert":
            counts[op.type] += sum(i in positions for i in range(op.ref_start_idx, op.ref_end_idx))
    return counts


def summarize(cases, run):
    refs = inventory(cases, run)
    aligned = verified(run, refs)
    out = {}
    corpus = next(iter(refs.values()))["corpus"]
    if corpus == "ali":
        out["order"] = {k: compare_order(ref, aligned[k]) for k, ref in refs.items()}
    if corpus in {"ascend", "fleurs"}:
        cuts = Counter()
        for key, ref in refs.items():
            ends = [w["end"] for w in read(run / (key + ".json"))["windows"][:-1]]
            cuts["total"] += len(ends)
            cuts["inside_source_clip"] += sum(any(u["start"] < t < u["end"] for u in ref["words"])
                                              for t in ends)
        out["cuts"] = cuts
        patterns = ({"unknown": r"\[UNK\]"} if corpus == "ascend" else
                    {"latin_parenthesis": r"[(（][^()（）]*[A-Za-z][^()（）]*[)）]", "digits": r"\d+"})
        for name, pattern in patterns.items():
            totals = Counter()
            for key, ref in refs.items():
                totals.update(marker_counts(ref["text"], "".join(r["aligned"] for r in aligned[key]), pattern))
            out[name] = totals
    if corpus == "fleurs":
        prompts = defaultdict(set)
        for key, ref in refs.items():
            for clip in ref["source_clips"]:
                prompts[clip["id"]].add(key)
        out["prompts"] = len(prompts)
        out["cross_replay_prompts"] = sum(len(keys) > 1 for keys in prompts.values())
        out["integer_findings"] = numbers(run, cases)["counts"]
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.cases, args.run), indent=2))
