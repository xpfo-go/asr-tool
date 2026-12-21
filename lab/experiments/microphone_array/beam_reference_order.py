"""Sensitivity check only. Never replace the original reference for acceptance."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

from lab.experiments.microphone_array.beam_align_score import attach, digest, order
from lab.experiments.microphone_array.beam_interleave import interleave
from lab.experiments.microphone_array.beam_transcript import assemble
from lab.metrics.metrics import error_counts
from lab.experiments.microphone_array.spatial_meeting import RATE, reference
from lab.experiments.microphone_array.spatial_score import compact


def adjacent_units(words):
    """Join touching annotations per speaker, then sort by first onset with stable ties."""
    streams = defaultdict(list)
    joined = []
    joins = 0
    for word in words:
        units = streams[word["speaker"]]
        if units and word["start"] < units[-1]["end"]:
            raise ValueError("Overlapping units for one speaker")
        if units and word["start"] == units[-1]["end"]:
            units[-1]["end"] = word["end"]
            units[-1]["text"] += word["text"]
            joins += 1
        else:
            units.append(word.copy())
            joined.append(units[-1])
    return joined, joins, len(words)-len(streams)


def evaluate(cache, folder, predictions, key):
    ref = reference(cache, key)
    meta = assemble(folder)
    if meta["source"] != ref["source_audio_sha256"] or meta["samples"] != round(ref["duration"]*RATE):
        raise ValueError("Wrong recording")
    log = predictions/(folder.name+".jsonl")
    groups, _ = attach(meta["groups"], map(json.loads, log.read_text().splitlines()),
                       digest(folder/"decode.jsonl"))
    units, joins, pairs = adjacent_units(ref["words"])
    changed = " ".join(u["text"] for u in units)
    reference_text = ref["text"]
    if compact(reference_text) != "".join(compact(w["text"]) for w in ref["words"]):
        raise ValueError("Unexpected reference order")
    original = order(groups, "group")[0]
    split = " ".join(piece[2] for piece in interleave(groups))
    def counts(text):
        return dict(original=error_counts(text, original, True)["errors"],
                    split=error_counts(text, split, True)["errors"])
    return dict(id=key, touching=joins, pairs=pairs, as_labeled=counts(reference_text),
                sensitivity_only=counts(changed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("room", type=Path)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("keys", nargs="+")
    args = parser.parse_args()
    for key in args.keys:
        report = evaluate(args.cache, args.room/(key+"-learned-full"), args.predictions, key)
        print(json.dumps(report), flush=True)
