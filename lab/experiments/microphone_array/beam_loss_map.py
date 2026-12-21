"""Separate uncovered intervals from alignment deletions inside and near ASR crops."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import jiwer

from lab.experiments.microphone_array.beam_combined import combine
from lab.experiments.microphone_array.beam_guard import read_source
from lab.experiments.microphone_array.beam_timing import joint
from lab.experiments.meetings.overlap_errors import overlap_group
from lab.experiments.microphone_array.spatial_meeting import RATE, reference
from lab.experiments.microphone_array.spatial_score import compact


def classify(word, windows):
    """Whole annotated turns only. Never infer character times from uniform spacing."""
    a, b = word["start"], word["end"]
    intersect = [(s, e) for s, e in windows if s < b and e > a]
    if not intersect:
        return "outside"
    if len(intersect) > 1:
        return "multiple"
    s, e = intersect[0]
    if s > a or e < b:
        return "partial"
    return "inside"


def runs(states):
    """Keep fully deleted turns separate from leading, trailing and internal deletions."""
    kept = [i for i, state in enumerate(states) if state != "delete"]
    if not kept:
        return Counter(whole=len(states))
    return Counter(leading=kept[0], trailing=len(states)-1-kept[-1],
                   internal=states[kept[0]:kept[-1]+1].count("delete"))


def ending(word, windows):
    """For a partial single crop, quantify missing audio after the crop ends."""
    matched = [b for a, b in windows if a < word["end"] and b > word["start"]]
    if len(matched) != 1:
        raise ValueError("Expected one overlapping crop")
    gap = word["end"]-matched[0]
    for limit in (0, 160, 320, 640, 1280):
        if gap*1000 <= limit+1e-6:
            return f"end-{limit}"
    return "end-longer"


def losses(ref, groups, mapping):
    stats = defaultdict(Counter)
    for speaker, direction in mapping.items():
        turns = [w for w in ref["words"] if w["speaker"] == speaker]
        crops = [g for g in groups if g["direction"] == direction]
        windows = [(g["spans"][0][0]/RATE, g["spans"][-1][1]/RATE) for g in crops]
        texts = [compact(w["text"]) for w in turns]
        src = "".join(texts)
        hyp = "".join(compact(g["text"]) for g in crops)
        result = jiwer.process_characters(src, hyp)
        ops = [op.type for op in result.alignments[0] for _ in range(op.ref_start_idx, op.ref_end_idx)]
        if len(ops) != len(src):
            raise ValueError("Missing reference characters")
        start = 0
        for word, text in zip(turns, texts, strict=True):
            if not text:
                continue
            states = ops[start:start+len(text)]
            start += len(text)
            category = classify(word, windows)
            overlap = overlap_group(word, ref["turns"])
            item = Counter(states)
            item.update(runs(states))
            item.update(turns=1, length=len(states))
            if item["delete"] != sum(item[k] for k in ("whole", "leading", "trailing", "internal")):
                raise ValueError("Invalid deletion partition")
            for bucket in ("all", category, overlap+"-overlap", category+"-"+overlap):
                stats[bucket].update(item)
            if category == "partial":
                stats[ending(word, windows)].update(item)
    return stats


def audit(cache, folder, predictions, key):
    meta, _, raw, hashes = read_source(folder, predictions)
    ref = reference(cache, key)
    if meta["source"] != ref["source_audio_sha256"] or meta["samples"] != round(ref["duration"]*RATE):
        raise ValueError("Mismatched source")
    two = meta["directions"] == 2
    draft, _ = combine(meta, raw, hashes["decode"], context_ms=(160, 160) if two else (80, 240),
                       pause_ms=None if two else 960)
    assignment = joint(ref, draft["groups"])
    mapping = assignment["mapping"]
    if len(mapping) != meta["directions"] or set(mapping) != {w["speaker"] for w in ref["words"]}:
        raise ValueError("Incomplete mapping")
    stats = losses(ref, meta["groups"], mapping)
    check = json.loads((folder/"report.json").read_text())
    if (check["id"] != key or assignment["time_assigned_errors"] != check["cp"]["errors"]
            or stats["all"]["length"] != check["cp"]["length"]
            or stats["all"]["delete"] != check["cp"]["deletions"]
            or stats["all"]["substitute"] != check["cp"]["substitutions"]):
        raise ValueError("Speaker-stream counts changed")
    return dict(id=key, mapping=mapping, inputs=hashes, buckets=stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "folder", "predictions"):
        parser.add_argument(name, type=Path)
    parser.add_argument("key")
    args = parser.parse_args()
    print(json.dumps(audit(args.cache, args.folder, args.predictions, args.key)))
