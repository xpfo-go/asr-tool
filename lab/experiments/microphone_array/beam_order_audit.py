"""Measure how an optional four-direction reading order changes frozen character matches."""

import argparse
from collections import Counter
import json
from pathlib import Path

from lab.experiments.microphone_array.array_draft import draft
from lab.experiments.microphone_array.beam_align import digest, playback_index
from lab.experiments.microphone_array.beam_combined import combine
from lab.experiments.microphone_array.beam_timing import joint
from lab.experiments.microphone_array.beam_transcript import assemble
from lab.experiments.microphone_array.beam_turns import reading_order
from lab.metrics.metrics import error_counts
from lab.experiments.microphone_array.spatial_meeting import RATE, reference


def audit(cache, folder, predictions, key):
    meta = assemble(folder)
    ref = reference(cache, key)
    if meta["source"] != ref["source_audio_sha256"] or meta["samples"] != round(ref["duration"]*RATE):
        raise ValueError("Wrong source recording")
    path = predictions/(folder.name+".jsonl")
    rows = list(map(json.loads, path.read_text().splitlines()))
    log = digest(folder/"decode.jsonl")
    data = draft(meta)
    data["playback"] = playback_index(meta["groups"], rows, log)
    report = {}
    for gap in (None, 800, 880, 960, 1040, 1120, 1200):
        view = reading_order(data, gap or 60000)
        pieces = view["pieces"]
        if gap is None and len(pieces) != len(meta["groups"]):
            raise ValueError("Unexpected split in intact groups")
        text = " ".join(p["text"] for p in pieces)
        result = dict(pieces=len(pieces), **error_counts(ref["text"], text, True))
        if gap in (None, 960):
            grouped, _ = combine(meta, rows, log, context_ms=(80, 240), pause_ms=gap)
            if [(g["text"], g["source_group"]) for g in grouped["groups"]] != [
                    (p["text"], p["segment"]) for p in pieces]:
                raise ValueError("View differs from scored transcript")
            result["joint"] = joint(ref, grouped["groups"], audit_pairs=True)
            counts = Counter(p["segment"] for p in pieces)
            result["split_groups"] = sum(v > 1 for v in counts.values())
        report[str(gap) if gap else "whole"] = result
    return dict(id=key, input_sha256=log, alignment_sha256=digest(path), report=report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "source", "predictions"):
        parser.add_argument(name, type=Path)
    parser.add_argument("keys", nargs="+")
    parser.add_argument("--suffix", default="")
    args = parser.parse_args()
    for key in args.keys:
        print(json.dumps(audit(args.cache, args.source/(key+args.suffix), args.predictions, key)), flush=True)
