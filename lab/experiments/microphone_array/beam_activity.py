"""Frame-exact overlap-aware DER sweep for development beam levels."""

import argparse
from pathlib import Path
import json

import numpy as np
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from scipy.optimize import linear_sum_assignment

from lab.experiments.microphone_array.beam_levels import HOP
from lab.experiments.microphone_array.spatial_filter import BLOCK
from lab.experiments.microphone_array.spatial_meeting import CASES, OTHER_CASES, RATE, reference
from lab.experiments.microphone_array.spatial_activity import turns
from lab.validation.provenance import sha256


def timeline(ref, samples, block):
    """Split at every prediction and reference boundary, retaining overlapping labels."""
    speakers = sorted({t["speaker"] for t in ref})
    width = samples // block
    limits = np.arange(width) * block / RATE
    end = samples / RATE
    edges = np.unique(np.r_[limits, end, [t[k] for t in ref for k in ("start", "end")]]).clip(0, end)
    centres = .5 * (edges[1:] + edges[:-1])
    labels = np.zeros((len(centres), len(speakers)), bool)
    for t in ref:
        start, stop = np.searchsorted(centres, (t["start"], t["end"]))
        labels[start:stop, speakers.index(t["speaker"])] = True
    return labels, np.diff(edges), np.minimum((centres*RATE/block).astype(int), width-1)


def exact_error(grid, prediction):
    reference, dt, indices = grid
    hyp = prediction[indices]
    counts = (reference.T * dt) @ hyp
    a, b = linear_sum_assignment(counts, maximize=True)
    matched = counts[a,b].sum()
    n, m = reference.sum(axis=1), hyp.sum(axis=1)
    total = (dt*n).sum()
    miss = (dt*np.maximum(n-m, 0)).sum()
    extra = (dt*np.maximum(m-n, 0)).sum()
    confusion = (dt*np.minimum(n,m)).sum() - matched
    return dict(der=float((miss+extra+confusion)/total), missed_seconds=float(miss),
                false_alarm_seconds=float(extra), confusion_seconds=float(confusion),
                reference_speaker_seconds=float(total))


def detect(levels, floor, ratio, dilation):
    if not np.isfinite(levels).all() or levels.min() < 0:
        raise ValueError("Invalid beam levels")
    smooth = np.sqrt(uniform_filter1d(levels.astype(float)**2, 3, axis=0).clip(0))
    scaled = smooth / np.maximum(1e-9, np.percentile(smooth, 95, axis=0))
    mask = (scaled > floor) & (scaled > ratio*scaled.max(axis=1, keepdims=True))
    return maximum_filter1d(mask, 1+2*dilation, axis=0)


def supported_activity(levels, scores, floor, ratio, dilation):
    """Use coarse phase evidence to restrict leakage, with a shorter local power test."""
    indices = np.minimum(np.arange(len(levels))*HOP//BLOCK, len(scores)-1)
    raw = detect(levels, floor, ratio, 0)
    # A strong current direction can still have low support in the coarse grid.
    local = levels / np.maximum(1e-9, np.percentile(levels, 95, axis=0))
    strong = local > .8*local.max(axis=1, keepdims=True)
    mask = raw & ((scores[indices] > .05) | (strong & (scores[indices] > -.15)))
    return maximum_filter1d(mask, 1+2*dilation, axis=0)


def adaptive_activity(levels, scores, floor, ratio, dilation):
    """Route correlated beams back to phase evidence instead of amplifying leakage."""
    corr = np.corrcoef(np.log(levels.clip(1e-8)).T)
    off = corr[np.triu_indices(len(corr), 1)]
    if not np.isfinite(off).all() or np.median(off) > .7:
        mask = scores > .25
        bridged = mask.copy()
        bridged[1:-1] |= mask[2:] & mask[:-2]
        return bridged[np.minimum(np.arange(len(levels))*HOP//BLOCK, len(scores)-1)]
    return supported_activity(levels, scores, floor, ratio, dilation)


def run(cache, folder, keys, settings, *, verify, hybrid, adaptive):
    for k in keys:
        ref = reference(cache, k)
        samples = round(ref["duration"] * RATE)
        with np.load(folder / (k + ".levels.npz")) as data:
            if (data["source"].item() != ref["source_audio_sha256"]
                or data["grid"].item() != sha256(folder / (k+".npy"))):
                raise ValueError("Different audio or grid")
            levels = data["levels"]
        if len(levels) != samples//HOP:
            raise ValueError("Incomplete beam timeline")
        scores = np.load(folder / (k+".npy"))
        grid = timeline(ref["turns"], samples, HOP)
        for config in settings:
            if adaptive:
                mask = adaptive_activity(levels, scores, *config)
            elif hybrid:
                mask = supported_activity(levels, scores, *config)
            else:
                mask = detect(levels, *config)
            metrics = exact_error(grid, mask)
            if verify:
                from lab.benchmarks.evaluate import diarization_scores
                check = diarization_scores(ref["turns"], turns(mask, samples, HOP), samples/RATE)
                for field in metrics:
                    if abs(metrics[field]-check[field]) > 1e-6:
                        raise ValueError(f"Metric mismatch: {field}")
            print(json.dumps(dict(id=k, hybrid=hybrid, adaptive=adaptive, config=config, **metrics)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--other", action="store_true")
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--hybrid", action="store_true")
    variants.add_argument("--adaptive", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--setting", type=float, nargs=3)
    args = parser.parse_args()
    if args.setting:
        a,b,c = args.setting
        if not 0 <= a <= 1 or not 0 <= b <= 1 or c not in range(6):
            parser.error("Expected fractional thresholds and 0 to 5 frames")
        settings = [(a,b,int(c))]
    else:
        settings = [(a,b,c) for a in (.04,.08,.12,.18) for b in (.1,.2,.3,.4,.5,.6) for c in (0,1,2,3)]
    run(args.cache, args.folder, OTHER_CASES if args.other else CASES, settings,
        verify=args.verify, hybrid=args.hybrid, adaptive=args.adaptive)
