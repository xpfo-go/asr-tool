"""Check unrecorded turns, frozen speaker order and inserted text at several margins."""

import argparse
import hashlib
import json
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from lab.experiments.microphone_array.beam_combined import combine
from lab.experiments.microphone_array.beam_fill import sequence
from lab.experiments.microphone_array.beam_guard import read_source
from lab.experiments.microphone_array.beam_timing import joint
from lab.experiments.microphone_array.spatial_meeting import RATE, reference
from lab.experiments.microphone_array.spatial_score import compact


def coverage(words, groups, mapping):
    """A crop spans its entire waveform. Its presence does not prove audible words."""
    windows = {i: [] for i in mapping.values()}
    for group in groups:
        windows[group["direction"]].append((group["spans"][0][0]/RATE, group["spans"][-1][1]/RATE))
    missing = []
    for w in words:
        i = mapping[w["speaker"]]
        if not any(w["start"] < b and w["end"] > a for a, b in windows[i]):
            missing.append(w)
    return dict(turns=len(missing), characters=sum(len(compact(w["text"])) for w in missing),
                long=[w for w in missing if len(compact(w["text"])) >= 6])


def screen(ref, original, extra):
    base, trial = (s[0] for s in (original, extra))
    if (ref["source_audio_sha256"] != base["source"] or round(ref["duration"]*RATE) != base["samples"]
            or trial["parent"] != original[3]["decode"]):
        raise ValueError("Different original inputs")
    sources = (original, extra)
    two = base["directions"] == 2
    result = {}
    for margin in (2, 0, .05, .1, .15, .2):
        order = sequence(base, trial, margin)
        groups = [g for _, _, g in order]
        # Both streams were already verified against their separate logs.
        transcript = hashlib.sha256()
        for i, j, _ in order:
            transcript.update((sources[i][1][j]+"\n").encode())
        fingerprint = transcript.hexdigest()
        rows = [dict(sources[i][2][j], transcript=fingerprint) for i, j, _ in order]
        data, _ = combine(dict(base, groups=groups), rows, fingerprint,
                          context_ms=(160, 160) if two else (80, 240), pause_ms=None if two else 960)
        pieces = data["groups"]
        if margin == 2:
            mapping = joint(ref, pieces)["mapping"]
            if len(mapping) != base["directions"]:
                raise ValueError("Incomplete direction mapping")
        stream_errors = 0
        for speaker, direction in mapping.items():
            a = "".join(compact(w["text"]) for w in ref["words"] if w["speaker"] == speaker)
            b = "".join(compact(g["text"]) for g in pieces if g["direction"] == direction)
            stream_errors += Levenshtein.distance(a, b)
        errors = Levenshtein.distance(compact(ref["text"]), "".join(compact(p["text"]) for p in pieces))
        result["base" if margin == 2 else str(margin)] = dict(
            added=len(groups)-len(base["groups"]), errors=errors, stream_errors=stream_errors,
            missing=coverage(ref["words"], groups, mapping))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "original", "predictions", "extra"):
        parser.add_argument(name, type=Path)
    parser.add_argument("key")
    args = parser.parse_args()
    original = read_source(args.original, args.predictions)
    extra = read_source(args.extra, args.extra.parent)
    print(json.dumps(dict(id=args.key, arms=screen(reference(args.cache, args.key), original, extra)),
                     ensure_ascii=False))
