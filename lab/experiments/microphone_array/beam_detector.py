"""Cross-recording direction activity for offline multichannel development audio."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter1d, uniform_filter1d, median_filter

from lab.experiments.microphone_array.beam_activity import adaptive_activity, exact_error, timeline
from lab.experiments.microphone_array.beam_levels import HOP
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_activity import turns
from lab.experiments.microphone_array.spatial_filter import BLOCK
from lab.experiments.microphone_array.spatial_meeting import CASES, OTHER_CASES, RATE, reference


def features(levels, scores, *, calibrated=False):
    """Shared weights across directions. Use only local audio and whole-file statistics."""
    if (levels.ndim != 2 or scores.ndim != 2 or levels.shape[1] != scores.shape[1]
            or not 2 <= levels.shape[1] <= 6 or not len(scores)
            or len(levels)*HOP//BLOCK != len(scores) or not np.isfinite(levels).all()
            or not np.isfinite(scores).all() or (levels < 0).any()):
        raise ValueError("Invalid beam levels or spatial scores")
    power = np.log(np.maximum(levels.astype(np.float64), 1e-8))
    power -= np.percentile(power, 95, axis=0)
    power = power.clip(-8, 3)
    phase = scores[np.minimum(np.arange(len(levels))*HOP//BLOCK, len(scores)-1)]
    # Relative spatial support and strength of the loudest competing beam.
    others = np.stack([np.delete(power, i, axis=1).max(axis=1) for i in range(power.shape[1])], axis=1)
    if calibrated:
        # On blocks dominated by one direction, estimate how much of it is
        # normally heard in each other beam. Compare in log amplitude.
        dominant = phase.argmax(axis=1)
        leak = np.full_like(power, -10.)
        for i in range(power.shape[1]):
            chosen = (dominant == i) & (phase[:, i] > np.percentile(phase[:, i], 90))
            if not chosen.any():
                raise ValueError("No independent spatial support for a direction")
            offsets = np.median(power[chosen] - power[chosen, i:i+1], axis=0)
            offsets[i] = -np.inf
            leak = np.maximum(leak, power[:, i:i+1]+offsets)
        fields = (power, power-others, phase, power-leak,
                  np.broadcast_to(phase.max(axis=1, keepdims=True), power.shape))
    else:
        fields = (power, power-others, phase, phase-phase.max(axis=1, keepdims=True))
    values = []
    for x in fields:
        values.append(x)
        for span in ((5, 17, 45) if calibrated else (5, 17)):
            values.extend([uniform_filter1d(x, span, axis=0), maximum_filter1d(x, span, axis=0)])
    return np.stack(values, axis=-1).astype(np.float32)


def training_labels(ref, scores, size):
    """Use isolated annotated speech to map training labels onto the estimated directions."""
    from lab.experiments.dictation.headset_control import direction_map
    mapping = direction_map(ref["words"], scores, 0)
    times = (np.arange(size)+.5)*HOP/RATE
    labels = np.zeros((size, len(mapping)), dtype=bool)
    for w in ref["words"]:
        a,b = np.searchsorted(times, [w["start"], w["end"]])
        labels[a:b, mapping[w["speaker"]]] = True
    return labels


def fit(examples):
    from sklearn.ensemble import HistGradientBoostingClassifier
    x = np.concatenate([f.reshape(-1, f.shape[-1]) for f, y in examples])
    labels = np.concatenate([y.ravel() for f, y in examples])
    model = HistGradientBoostingClassifier(max_iter=60, max_leaf_nodes=15, learning_rate=.1,
                                           min_samples_leaf=128, early_stopping=False, random_state=42)
    return model.fit(x, labels)


def predict(model, x):
    prob = model.predict_proba(x.reshape(-1, x.shape[-1]))[:, 1].reshape(x.shape[:2])
    return median_filter(prob, size=(3, 1)) >= .5


def inputs(cache, key):
    if key not in CASES+OTHER_CASES:
        raise ValueError("Expected a development meeting")
    folder = cache/"spatial-dev"/("energy" if key in CASES else "energy-more")
    ref = reference(cache, key)
    path = folder/(key+".npy")
    manifest = json.loads((folder/"manifest.json").read_text())
    if not manifest["estimate"] or not manifest["energy_filter"] or sha256(path) != manifest[path.name]:
        raise ValueError("Expected energy-filtered direction estimation")
    scores = np.load(path)
    samples = round(ref["duration"]*RATE)
    with np.load(folder/(key+".levels.npz")) as data:
        if data["source"].item() != ref["source_audio_sha256"] or data["grid"].item() != manifest[path.name]:
            raise ValueError("Wrong source or direction grid")
        levels = data["levels"]
    if len(levels) != samples//HOP:
        raise ValueError("Incomplete recording")
    return ref, levels, scores


def folds(by_room=False):
    if not by_room:
        return [(CASES, OTHER_CASES), (OTHER_CASES, CASES)]
    keys = CASES+OTHER_CASES
    return [(tuple(k for k in keys if not k.startswith(room)),
             tuple(k for k in keys if k.startswith(room)))
            for room in sorted({k.split("_")[0] for k in keys})]


def run(cache, folder, verify=False, *, calibrated=False, by_room=False):
    folder.mkdir()
    for train, test in folds(by_room):
        examples = []
        for key in train:
            ref, levels, scores = inputs(cache, key)
            examples.append((features(levels, scores, calibrated=calibrated),
                training_labels(ref, scores, len(levels))))
        model = fit(examples)
        for key in test:
            ref, levels, scores = inputs(cache, key)
            old = adaptive_activity(levels, scores, .18, .6, 3)
            new = predict(model, features(levels, scores, calibrated=calibrated))
            samples = round(ref["duration"]*RATE)
            grid = timeline(ref["turns"], samples, HOP)
            np.savez(folder/(key+".npz"), adaptive=old, learned=new,
                source=ref["source_audio_sha256"], train=train, calibrated=calibrated, by_room=by_room)
            for mode, mask in [("adaptive", old), ("learned", new)]:
                metrics = exact_error(grid, mask)
                if verify:
                    from lab.benchmarks.evaluate import diarization_scores
                    check = diarization_scores(ref["turns"], turns(mask, samples, HOP), samples/RATE)
                    for field, value in metrics.items():
                        if abs(value-check[field]) > 1e-6:
                            raise ValueError(f"Metric mismatch: {field}")
                print(json.dumps(dict(id=key, train=train, calibrated=calibrated,
                    by_room=by_room, mode=mode, **metrics)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--calibrated", action="store_true")
    parser.add_argument("--by-room", action="store_true")
    args = parser.parse_args()
    run(args.cache, args.output, args.verify, calibrated=args.calibrated, by_room=args.by_room)
