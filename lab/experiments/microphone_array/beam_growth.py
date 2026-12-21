"""Test weak speech connected to existing activity on held-out development rooms."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import binary_propagation, median_filter

from lab.experiments.microphone_array.beam_activity import exact_error, timeline
from lab.experiments.microphone_array.beam_detector import features, fit, folds, inputs, training_labels
from lab.experiments.microphone_array.beam_levels import HOP
from lab.experiments.microphone_array.beam_transcript import speech_groups, write_groups
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import templates
from lab.experiments.microphone_array.spatial_meeting import CASES, OTHER_CASES, RATE


def grow(prob, threshold):
    """Extend in time only, never jump across a weak gap or to another direction."""
    if (not 0 < threshold <= .5 or prob.ndim != 2 or not prob.size or not np.isfinite(prob).all()
            or prob.min() < 0 or prob.max() > 1):
        raise ValueError("Expected finite probabilities and a threshold in (0, 0.5]")
    return binary_propagation(prob >= .5, structure=np.ones((3, 1)), mask=prob >= threshold)


def predict(cache, room, output, keys):
    output.mkdir()
    for train, test in folds(by_room=True):
        held = [key for key in test if key in keys]
        if not held:
            continue
        examples = []
        for key in train:
            ref, levels, scores = inputs(cache, key)
            examples.append((features(levels, scores, calibrated=True),
                             training_labels(ref, scores, len(levels))))
        model = fit(examples)
        for key in held:
            ref, levels, scores = inputs(cache, key)
            x = features(levels, scores, calibrated=True)
            prob = model.predict_proba(x.reshape(-1, x.shape[-1]))[:, 1].reshape(x.shape[:2])
            prob = median_filter(prob, size=(3, 1))
            with np.load(room/(key+".npz")) as prior:
                if (set(prior["train"]) != set(train) or not prior["by_room"] or not prior["calibrated"]
                        or prior["source"].item() != ref["source_audio_sha256"]
                        or not np.array_equal(prob >= .5, prior["learned"])):
                    raise ValueError("Baseline activity could not be reproduced")
            path = output/(key+".npy")
            np.save(path, prob)
            digest = sha256(path)
            samples = round(ref["duration"]*RATE)
            grid = timeline(ref["turns"], samples, HOP)
            for threshold in (.5, .45, .4, .35, .3, .25, .2):
                for mode, mask in (("all", prob >= threshold), ("connected", grow(prob, threshold))):
                    print(json.dumps(dict(id=key, threshold=threshold, mode=mode, train=train,
                                          probability_sha256=digest, source=ref["source_audio_sha256"],
                                          groups=len(speech_groups(mask, samples)),
                                          **exact_error(grid, mask))), flush=True)


def prepare(cache, output, key, threshold):
    path = output/(key+".npy")
    ref, _, scores = inputs(cache, key)
    reports = map(json.loads, (output/"activity.jsonl").read_text().splitlines())
    record, = (r for r in reports if r["id"] == key and r["mode"] == "connected" and r["threshold"] == threshold)
    if record["probability_sha256"] != sha256(path) or record["source"] != ref["source_audio_sha256"]:
        raise ValueError("Probability or source mismatch")
    wav = cache/"spatial-dev"/("" if key in CASES else "others")/(key+".wav")
    mask = grow(np.load(path), threshold)
    write_groups(wav, output/key, record["source"], mask, templates(wav, scores))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("room", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("keys", nargs="+", choices=CASES+OTHER_CASES)
    parser.add_argument("--prepare", type=float)
    args = parser.parse_args()
    if len(set(args.keys)) != len(args.keys):
        parser.error("Repeated meeting")
    if args.prepare is None:
        predict(args.cache, args.room, args.output, args.keys)
    else:
        for key in args.keys:
            prepare(args.cache, args.output, key, args.prepare)
