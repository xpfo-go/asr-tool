"""Measure one interruption at a time and screen close onset ties on frozen drafts."""

import argparse
import json
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from lab.experiments.microphone_array.array_draft import draft
from lab.experiments.microphone_array.beam_align import digest, playback_index
from lab.experiments.microphone_array.beam_transcript import assemble
from lab.experiments.microphone_array.beam_turns import reading_order
from lab.experiments.microphone_array.spatial_meeting import RATE, reference
from lab.experiments.microphone_array.spatial_score import compact


def continuation_first(pieces, gap_ms):
    """Move only continuations across adjacent new groups of other directions."""
    if gap_ms not in (80, 160, 240, 320, 400):
        raise ValueError("Expected one to five alignment steps")
    output = []
    moved = 0
    for piece in pieces:
        j = len(output)
        if piece["begin"]:
            while j:
                prev = output[j-1]
                if (prev["begin"] or prev["direction"] == piece["direction"]
                        or piece["start"]-prev["start"] > gap_ms/1000+1e-6):
                    break
                j -= 1
        moved += j < len(output)
        output.insert(j, piece)
    return output, moved


def individual(pieces, expected):
    """Rejoin just one continuation. Deltas interact and cannot be added."""
    texts = [compact(p["text"]) for p in pieces]
    baseline = Levenshtein.distance(expected, "".join(texts))
    previous = {}
    for j, piece in enumerate(pieces):
        key = piece["segment"]
        if key in previous:
            i = previous[key]
            trial = texts.copy()
            trial[i] += trial[j]
            trial[j] = ""
            delta = Levenshtein.distance(expected, "".join(trial))-baseline
            yield dict(segment=key, start=piece["start"], change=delta, left=pieces[i]["text"],
                       right=piece["text"], interruptions=[p["text"] for p in pieces[i+1:j]])
        previous[key] = j


def audit(cache, folder):
    ref = reference(cache, folder.name)
    meta = assemble(folder)
    if meta["source"] != ref["source_audio_sha256"] or meta["samples"] != round(ref["duration"]*RATE):
        raise ValueError("Wrong source")
    path = folder.parent/(folder.name+".jsonl")
    rows = list(map(json.loads, path.read_text().splitlines()))
    log = digest(folder/"decode.jsonl")
    data = draft(meta)
    data["playback"] = playback_index(meta["groups"], rows, log)
    pieces = reading_order(data, 960)["pieces"]
    expected = compact(ref["text"])

    def errors(view):
        return Levenshtein.distance(expected, "".join(compact(p["text"]) for p in view))

    ties = {}
    for ms in (80, 160, 240, 320, 400):
        view, moved = continuation_first(pieces, ms)
        ties[ms] = dict(moved=moved, errors=errors(view))
    return dict(id=folder.name, transcript=log, alignment=digest(path), errors=errors(pieces),
                ties=ties, cuts=list(individual(pieces, expected)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("base", type=Path)
    parser.add_argument("keys", nargs="+")
    args = parser.parse_args()
    for key in args.keys:
        print(json.dumps(audit(args.cache, args.base/key), ensure_ascii=False), flush=True)
