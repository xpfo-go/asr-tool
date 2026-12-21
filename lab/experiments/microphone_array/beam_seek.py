"""Development-only playback start errors on correctly aligned opening characters."""

import argparse
import json
from pathlib import Path

import jiwer
import numpy as np

from lab.experiments.microphone_array.beam_timing import joint
from lab.experiments.microphone_array.beam_transcript import assemble
from lab.experiments.microphone_array.spatial_meeting import RATE, reference
from lab.experiments.microphone_array.spatial_score import compact


def estimate(group, offset):
    """Compare group start and uniform character clocks on the original waveform."""
    spans = group["spans"]
    start, stop = spans[0][0], spans[-1][1]
    length = len(compact(group["text"]))
    if not 0 <= offset < length:
        raise ValueError("Invalid character offset")
    fraction = offset / length
    remaining = fraction * sum(b-a for a, b in spans)
    for a, b in spans:
        if remaining < b-a:
            return dict(group=start/RATE, uniform=(start+(stop-start)*fraction)/RATE,
                        active=(a+remaining)/RATE)
        remaining -= b-a
    raise ValueError("Character outside activity")


def seek(ref, groups, *, clock=estimate):
    """Score all units of at least six characters. Require four contiguous prefix matches."""
    mapping = joint(ref, groups)["mapping"]
    result = []
    for speaker in sorted({w["speaker"] for w in ref["words"]}):
        words = [w for w in ref["words"] if w["speaker"] == speaker]
        chunks = [g for g in groups if g["direction"] == mapping.get(speaker)]
        expected = [compact(w["text"]) for w in words]
        actual = [compact(g["text"]) for g in chunks]
        owners = [(i, j) for i, text in enumerate(actual) for j in range(len(text))]
        aligned = jiwer.process_characters("".join(expected), "".join(actual))
        positions = {}
        for op in aligned.alignments[0]:
            if op.type == "equal":
                for offset in range(op.ref_end_idx-op.ref_start_idx):
                    positions[op.ref_start_idx+offset] = owners[op.hyp_start_idx+offset]
        cursor = 0
        for word, text in zip(words, expected, strict=True):
            if len(text) >= 6:
                row = dict(speaker=speaker, start=word["start"], length=len(text), error=None)
                if cursor in positions:
                    i, j = positions[cursor]
                    if all(positions.get(cursor+k) == (i, j+k) for k in range(4)):
                        times = clock(chunks[i], j)
                        row["error"] = {mode: t-word["start"] for mode, t in times.items()}
                        row["offset"] = j
                result.append(row)
            cursor += len(text)
    return sorted(result, key=lambda row: row["start"])


def summary(rows, modes=("group", "uniform", "active")):
    found = [row for row in rows if row["error"] is not None]
    stats = dict(eligible=len(rows), located=len(found), inside=sum(row["offset"] > 0 for row in found))
    for mode in modes:
        errors = np.abs([row["error"][mode] for row in found])
        stats[mode] = dict(p95=float(np.quantile(errors, .95, method="inverted_cdf")) if len(errors) else None,
                           over_one=int((errors > 1).sum()))
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("key")
    args = parser.parse_args()
    ref = reference(args.cache, args.key)
    meta = assemble(args.folder)
    if meta["source"] != ref["source_audio_sha256"] or meta["samples"] != round(ref["duration"]*RATE):
        parser.error("Expected the matching full recording")
    rows = seek(ref, meta["groups"])
    print(json.dumps(dict(id=args.key, **summary(rows), rows=rows), indent=2))
