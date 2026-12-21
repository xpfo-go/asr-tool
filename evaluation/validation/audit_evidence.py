"""Attach independent audio/model controls without editing scores or adjudicating labels."""

import argparse
from collections import Counter
import json
from pathlib import Path

from evaluation.validation.audit_decode import checked
from evaluation.metrics.metrics import normalize
from evaluation.validation.mono_audit import read
from evaluation.validation.provenance import sha256


def controls(folder, log):
    report = read(folder / "review.json")
    review = report["review"]
    if not review or len({r["clip"] for r in review.values()}) != len(review):
        raise ValueError("Expected distinct audio clips")
    sources = ["blind", "near"] if (folder / "near").exists() else ["blind"]
    for source in sources:
        for mode in ("large", "fr"):
            path = folder / f"{source}-{mode}.jsonl"
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            outputs = checked(folder / source, rows, mode, log)
            if set(outputs) != {r["clip"] for r in review.values()}:
                raise ValueError("Review and control lists differ")
            for r in review.values():
                if sha256(folder / source / r["clip"]) != r["clip_sha256" if source == "blind" else "near_sha256"]:
                    raise ValueError("Control WAV differs from review")
                r[f"{source}_{mode}"] = outputs[r["clip"]]
    return review


def describe(items):
    def chars(text):
        return normalize(text).replace(" ", "")

    counts = Counter()
    for item in items:
        counts["items"] += 1
        ref = chars(item["text"])
        near = "near_large" in item
        for mode in ("large", "fr"):
            for source in (["blind", "near"] if near else ["blind"]):
                name = source + "_" + mode
                if item[name] is None:
                    counts[name + "_unverified"] += 1
                elif chars(item[name]) == ref:
                    counts[name + "_match"] += 1
        if item["blind_fr"] is None or (near and item["near_fr"] is None):
            continue
        counts["complete"] += 1
        agreed = chars(item["blind_fr"])
        if agreed and agreed == chars(item["blind_large"]) and agreed != ref:
            counts["same_nonempty_alternative"] += 1
            if near and agreed == chars(item["near_fr"]) == chars(item["near_large"]):
                counts["same_alternative_both_mics"] += 1
        if near and chars(item["near_fr"]) == chars(item["near_large"]) == ref:
            counts["both_match_headset"] += 1
            if chars(item["blind_fr"]) != ref and chars(item["blind_large"]) != ref:
                counts["both_miss_far_match_headset"] += 1
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("fr_log", type=Path)
    args = parser.parse_args()
    rows = controls(args.folder, args.fr_log.read_text())
    groups = {name: describe([r for r in rows.values() if (r["group"] == "random") == random])
              for name, random in (("random", True), ("stratified", False))}
    print(json.dumps(dict(summary=groups, pending=rows, review_sha256=sha256(args.folder / "review.json")),
                     ensure_ascii=False, indent=2))
