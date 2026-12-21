"""Development-only direction timelines. Score separately from transcript attribution."""

import argparse
import json
from pathlib import Path

import numpy as np

from evaluation.benchmarks.evaluate import diarization_scores
from evaluation.validation.provenance import sha256
from research.microphone_array.spatial_filter import BLOCK
from research.microphone_array.spatial_meeting import CASES, OTHER_CASES, RATE, reference


def turns(mask, samples, block=BLOCK):
    """Merge adjacent activity per direction, including any supported partial tail."""
    n = len(mask)
    if not n or not n*block <= samples < (n+1)*block:
        raise ValueError("Audio length and activity grid differ")
    result = []
    for i, column in enumerate(mask.T):
        boundaries = np.diff(np.r_[0, column.astype(int), 0])
        for start, end in zip(np.flatnonzero(boundaries == 1), np.flatnonzero(boundaries == -1), strict=True):
            result.append(dict(start=int(start)*block/RATE, end=(samples if end == n else int(end)*block)/RATE,
                               speaker=str(i)))
    return sorted(result, key=lambda t: t["start"])


def activity(scores):
    """Compare strongest direction, ASR mask, and short-gap bridging."""
    dominant = np.eye(scores.shape[1], dtype=bool)[scores.argmax(axis=1)]
    supported = scores > .25
    bridged = supported.copy()
    bridged[1:-1] |= supported[2:] & supported[:-2]
    return dict(dominant=dominant, supported=supported, bridged=bridged)


def run(cache, folder, cases):
    manifest = json.loads((folder / "manifest.json").read_text())
    if not manifest["estimate"] or not manifest["energy_filter"]:
        raise ValueError("Expected estimated direction count with energy filter")
    for key in cases:
        ref = reference(cache, key)
        path = folder / (key + ".npy")
        if sha256(path) != manifest[path.name]:
            raise ValueError("Changed direction grid")
        scores = np.load(path)
        samples = round(ref["duration"] * RATE)
        for name, mask in activity(scores).items():
            prediction = turns(mask, samples)
            metrics = diarization_scores(ref["turns"], prediction, ref["duration"])
            print(json.dumps(dict(id=key, policy=name, **metrics)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--other", action="store_true")
    args = parser.parse_args()
    run(args.cache, args.folder, OTHER_CASES if args.other else CASES)
