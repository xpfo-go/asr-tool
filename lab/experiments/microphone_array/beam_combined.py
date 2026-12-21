"""Score chronological text, joint matches and DER from a single set of segments."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

from lab.experiments.microphone_array.beam_align_score import attach, clocks, digest
from lab.experiments.microphone_array.beam_interleave import interleave
from lab.experiments.microphone_array.beam_transcript import assemble, score
from lab.experiments.microphone_array.beam_words import retime
from lab.experiments.microphone_array.spatial_meeting import RATE


def combine(meta, rows, transcript, *, context_ms=(80, 80), pause_ms=None):
    """Retain source crops. Split the attribution of a group at the next piece's first word."""
    groups, _ = attach(meta["groups"], rows, transcript)
    two = meta["directions"] == 2
    timed, fallback = retime(meta, rows, transcript, 560 if two else 960, context_ms=context_ms)
    if pause_ms is not None:
        from lab.experiments.microphone_array.array_draft import draft
        from lab.experiments.microphone_array.beam_align import playback_index
        from lab.experiments.microphone_array.beam_turns import reading_order
        source = draft(meta)
        source["playback"] = playback_index(meta["groups"], rows, transcript)
        view = reading_order(source, pause_ms)
        pieces = [(p["start"], p["segment"], p["text"]) for p in view["pieces"]]
    elif two:
        pieces = interleave(groups)
    else:
        pieces = sorted((clocks(g, 0)["forced"], i, g["text"]) for i, g in enumerate(groups))
    right_edges = {}
    intervals = []
    for start, i, text in reversed(pieces):
        parent = timed["groups"][i]
        left = round(start*RATE)
        right = right_edges.get(i, parent["spans"][-1][1])
        right_edges[i] = left
        intervals.append((i, left, right, text))
    output = []
    streams = defaultdict(str)
    total = 0
    for i, left, right, text in reversed(intervals):
        parent = timed["groups"][i]
        if left == right_edges[i]:
            left = parent["spans"][0][0]
        spans = [[max(a, left), min(b, right)] for a, b in parent["spans"] if a < right and b > left]
        if not spans or any(a >= b for a, b in spans):
            raise ValueError("Piece lost its audio")
        total += sum(b-a for a, b in spans)
        direction = parent["direction"]
        streams[direction] += text
        output.append(dict(direction=direction, spans=spans, text=text, source_group=i))
    if total != sum(b-a for group in timed["groups"] for a, b in group["spans"]):
        raise ValueError("Lost or repeated activity")
    for direction in range(meta["directions"]):
        if streams[direction] != "".join(g["text"] for g in groups if g["direction"] == direction):
            raise ValueError("Direction transcript changed")
    return dict(meta, groups=output), fallback


def evaluate(cache, folder, predictions, key, *, context_ms=(80, 80), pause_ms=None):
    meta = assemble(folder)
    path = predictions/(folder.name+".jsonl")
    rows = list(map(json.loads, path.read_text().splitlines()))
    draft, fallback = combine(meta, rows, digest(folder/"decode.jsonl"), context_ms=context_ms,
                              pause_ms=pause_ms)
    result = score(cache, key, draft)
    if result["cp"] != json.loads((folder/"report.json").read_text())["cp"]:
        raise ValueError("Different per-speaker words")
    return dict(**result, log=digest(path), fallback=fallback, context_ms=context_ms, pause_ms=pause_ms)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("room", type=Path)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("keys", nargs="+")
    parser.add_argument("--context-ms", nargs=2, type=int, default=(80, 80), metavar=("BEFORE", "AFTER"))
    parser.add_argument("--suffix", default="-learned-full")
    parser.add_argument("--pause-ms", type=int)
    args = parser.parse_args()
    for key in args.keys:
        print(json.dumps(evaluate(args.cache, args.room/(key+args.suffix),
                                  args.predictions, key, context_ms=args.context_ms,
                                  pause_ms=args.pause_ms)), flush=True)
