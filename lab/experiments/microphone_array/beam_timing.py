"""Joint diagnostics using one direction assignment chosen by acoustic overlap only."""

from bisect import bisect_right
from collections import defaultdict

import jiwer
import numpy as np
from scipy.optimize import linear_sum_assignment

from lab.experiments.microphone_array.spatial_score import compact
from lab.experiments.microphone_array.spatial_meeting import RATE


def order_conflicts(positions):
    """Minimum removals for the fixed matches to follow transcript group order."""
    tails = []
    for group in positions:
        index = bisect_right(tails, group)
        if index == len(tails):
            tails.append(group)
        else:
            tails[index] = group
    return len(positions) - len(tails)


def crossing_pairs(matched_groups):
    """Classify reversed pairs of distinct (reference turn, delivered piece) links."""
    links = [(w, i) for w, ids in enumerate(matched_groups) for i in sorted(set(ids))]
    first_piece = {}
    first_turn = {}
    for w, i in links:
        first_piece.setdefault(w, i)
        first_turn.setdefault(i, w)
    counts = dict(split=0, merged=0, both=0, other=0)
    for index, (w, i) in enumerate(links):
        for v, j in links[index+1:]:
            if w == v or i <= j:
                continue
            split = first_piece[w] <= j
            merged = first_turn[j] <= w
            if split and merged:
                counts["both"] += 1
            elif split:
                counts["split"] += 1
            elif merged:
                counts["merged"] += 1
            else:
                counts["other"] += 1
    return counts


def joint(ref, groups, *, audit_order=False, audit_pairs=False):
    """Count equal reference characters with matching direction and intersecting spans."""
    speaker_turns = defaultdict(list)
    direction_turns = defaultdict(list)
    units = ref["words"]
    matched_groups = [[] for _ in units] if audit_order or audit_pairs else []
    for index, word in enumerate(units):
        speaker_turns[word["speaker"]].append(index)
    for index, group in enumerate(groups):
        if compact(group["text"]):
            direction_turns[group["direction"]].append(index)
    speakers = sorted(speaker_turns)
    directions = sorted(direction_turns)
    matrix = np.zeros((len(speakers), len(directions)))
    for i, speaker in enumerate(speakers):
        starts = np.array([units[k]["start"] for k in speaker_turns[speaker]])
        ends = np.array([units[k]["end"] for k in speaker_turns[speaker]])
        for j, direction in enumerate(directions):
            for k in direction_turns[direction]:
                for a,b in groups[k]["spans"]:
                    matrix[i,j] += np.maximum(0, np.minimum(b/RATE, ends)-np.maximum(a/RATE, starts)).sum()
    rows, columns = linear_sum_assignment(matrix, maximize=True)
    mapping = {speakers[i]: directions[j] for i,j in zip(rows, columns) if matrix[i,j] > 0}
    matches = timed = total = errors = 0
    for speaker, words in speaker_turns.items():
        chunks = direction_turns.get(mapping.get(speaker), [])
        source = [compact(units[k]["text"]) for k in words]
        output = [compact(groups[k]["text"]) for k in chunks]
        expected, actual = "".join(source), "".join(output)
        owners = [k for k, text in zip(words, source, strict=True) for _ in text]
        deliveries = [k for k, text in zip(chunks, output, strict=True) for _ in text]
        total += len(owners)
        aligned = jiwer.process_characters(expected, actual)
        errors += aligned.substitutions + aligned.deletions + aligned.insertions
        for op in aligned.alignments[0]:
            if op.type == "equal":
                for offset in range(op.ref_end_idx-op.ref_start_idx):
                    wi = owners[op.ref_start_idx+offset]
                    gi = deliveries[op.hyp_start_idx+offset]
                    w, g = units[wi], groups[gi]
                    matches += 1
                    if any(w["start"] < b/RATE and w["end"] > a/RATE for a,b in g["spans"]):
                        timed += 1
                        if audit_order or audit_pairs:
                            matched_groups[wi].append(gi)
    for direction in set(directions)-set(mapping.values()):
        errors += sum(len(compact(groups[k]["text"])) for k in direction_turns[direction])
    stats = dict(reference=total, time_assigned_errors=errors, matching=matches,
                 matching_in_interval=timed, mapping=mapping)
    if audit_order or audit_pairs:
        if compact(ref["text"]) != "".join(compact(w["text"]) for w in ref["words"]):
            raise ValueError("Reference order differs from scored transcript")
        stats["order_conflicts"] = order_conflicts([i for ids in matched_groups for i in ids])
        if audit_pairs:
            stats["crossings"] = crossing_pairs(matched_groups)
    return stats


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path
    from lab.experiments.microphone_array.beam_transcript import assemble
    from lab.experiments.microphone_array.spatial_meeting import reference

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("key")
    args = parser.parse_args()
    ref = reference(args.cache, args.key)
    data = assemble(args.folder)
    if data["source"] != ref["source_audio_sha256"] or data["samples"] != round(ref["duration"]*RATE):
        parser.error("Expected the matching full recording")
    print(json.dumps(joint(ref, data["groups"], audit_order=True), indent=2))
