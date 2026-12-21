"""Locate reference-side omissions under one global assignment per meeting."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import jiwer

from lab.experiments.microphone_array.spatial_score import compact, match_streams
from lab.experiments.microphone_array.spatial_meeting import reference
from lab.experiments.meetings.overlap_errors import overlap_group


def audit(ref, outputs):
    by_speaker = defaultdict(list)
    for word in ref["words"]:
        by_speaker[word["speaker"]].append(word)
    groups = list(by_speaker.values())
    refs = ["".join(w["text"] for w in group) for group in groups]
    src, hyp, order = match_streams(refs, outputs)
    buckets = defaultdict(Counter)
    missing = []
    insertions = 0
    for i, j in enumerate(order):
        if not src[i]:
            insertions += len(hyp[j])
            continue
        aligned = jiwer.process_characters(src[i], hyp[j])
        insertions += aligned.insertions
        states = [""] * len(src[i])
        for op in aligned.alignments[0]:
            states[op.ref_start_idx:op.ref_end_idx] = [op.type]*(op.ref_end_idx-op.ref_start_idx)
        cursor = 0
        for w in groups[i]:
            end = cursor + len(compact(w["text"]))
            piece = states[cursor:end]
            counts = Counter(piece)
            counts["length"] = len(piece)
            if len(piece) >= 6:
                counts["long"] = 1
                if counts["delete"] == len(piece):
                    counts["lost"] = 1
                    missing.append(w)
            for bucket in ("all", overlap_group(w, ref["turns"]), f"minute-{int(w['start']//60)}"):
                buckets[bucket].update(counts)
            cursor = end
        if cursor != len(src[i]) or "" in states:
            raise ValueError("Reference normalization changed positions")
    total = buckets["all"]
    return dict(buckets=buckets, lost=sorted(missing, key=lambda w: w["start"]), insertions=insertions,
                errors=insertions+total["delete"]+total["substitute"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("key")
    parser.add_argument("--grouped", action="store_true")
    args = parser.parse_args()
    ref = reference(args.cache, args.key)
    if args.grouped:
        from lab.experiments.microphone_array.beam_transcript import assemble, score
        data = assemble(args.folder)
        truth = score(args.cache, args.key, data)
        output = [""]*data["directions"]
        for group in data["groups"]:
            output[group["direction"]] += group["text"]
        metrics, streams = {"grouped": truth["cp"]}, {"grouped": output}
    else:
        from lab.experiments.microphone_array.spatial_continuous import score
        row, = score(args.cache, args.folder, (args.key,))
        if not row["whole"]:
            raise ValueError("Expected entire meeting")
        streams, metrics = row["streams"], row["metrics"]
    results = {}
    for mode, pieces in streams.items():
        result = audit(ref, pieces)
        if result["errors"] != metrics[mode]["errors"]:
            raise ValueError("Different full transcript alignment cost")
        results[mode] = result
    print(json.dumps(results, ensure_ascii=False, indent=2))
