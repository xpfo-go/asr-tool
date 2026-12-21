"""Compare missed speaker time at all reference and hypothesis boundaries."""

import argparse
import json
from pathlib import Path

import numpy as np

from lab.experiments.microphone_array.beam_align import digest
from lab.experiments.microphone_array.beam_combined import combine
from lab.experiments.microphone_array.beam_retime import retime
from lab.experiments.microphone_array.beam_transcript import assemble
from lab.experiments.microphone_array.beam_vad import MODEL_SHA
from lab.experiments.microphone_array.spatial_meeting import RATE, reference
from lab.experiments.microphone_array.spatial_score import compact


def changes(turns, old, new):
    """Use sample counts. Misses depend on the number of speakers, independent of identity."""
    ref = [(round(t["start"]*RATE), round(t["end"]*RATE)) for t in turns]
    intervals = [ref] + [[s for g in groups if compact(g["text"]) for s in g["spans"]]
                         for groups in (old, new)]
    edges = np.unique([t for spans in intervals for pair in spans for t in pair])
    delta = np.diff(edges)

    def counts(spans):
        events = np.zeros(len(edges), dtype=int)
        if spans:
            left, right = np.searchsorted(edges, spans).T
            np.add.at(events, left, 1)
            np.add.at(events, right, -1)
        return events.cumsum()[:-1]

    expected, before, after = map(counts, intervals)
    prior = np.maximum(0, expected-before)
    current = np.maximum(0, expected-after)
    added = np.maximum(0, current-prior)
    recovered = np.maximum(0, prior-current)
    return dict(before=float(prior@delta/RATE), after=float(current@delta/RATE),
                added=float(added@delta/RATE), recovered=float(recovered@delta/RATE),
                added_overlap=float((added*(expected > 1))@delta/RATE),
                recovered_overlap=float((recovered*(expected > 1))@delta/RATE))


def evaluate(cache, room, trim, predictions, key):
    folder = room/(key+"-learned-full")
    meta = assemble(folder)
    ref = reference(cache, key)
    if meta["source"] != ref["source_audio_sha256"] or meta["samples"] != round(ref["duration"]*RATE):
        raise ValueError("Wrong source")
    with np.load(room/(key+".npz")) as a, np.load(trim/(key+".npz")) as b:
        if (a["source"].item() != meta["source"] or b["source"].item() != meta["source"]
                or b["vad"].item() != MODEL_SHA or set(a["train"]) != set(b["train"])):
            raise ValueError("Incompatible activity")
        old, _ = retime(meta, a["learned"], b["learned"], protect_spans=True)
    path = predictions/(folder.name+".jsonl")
    rows = list(map(json.loads, path.read_text().splitlines()))
    log = digest(folder/"decode.jsonl")
    first, _ = combine(meta, rows, log)
    wider, _ = combine(meta, rows, log, context_ms=(160, 160))
    return dict(id=key, log=digest(path),
                initial=changes(ref["turns"], old["groups"], first["groups"]),
                wider=changes(ref["turns"], first["groups"], wider["groups"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "room", "trim", "predictions"):
        parser.add_argument(name, type=Path)
    parser.add_argument("keys", nargs="+")
    args = parser.parse_args()
    for key in args.keys:
        print(json.dumps(evaluate(args.cache, args.room, args.trim, args.predictions, key)), flush=True)
