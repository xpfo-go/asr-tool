"""Extend same-direction speech using the prevalence of strong VAD leads on weak frames."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.ndimage import binary_propagation

from lab.experiments.microphone_array.beam_activity import exact_error, timeline
from lab.experiments.microphone_array.beam_detector import folds, inputs
from lab.experiments.microphone_array.beam_growth import grow
from lab.experiments.microphone_array.beam_levels import HOP
from lab.experiments.microphone_array.beam_transcript import assemble, speech_groups, write_groups
from lab.experiments.microphone_array.beam_vad import MODEL_SHA
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import templates
from lab.experiments.microphone_array.spatial_meeting import CASES, OTHER_CASES, RATE


def adapt(prob, speech, *, minimum=.5, low=.4, high=.8):
    """Upper and lower endpoints are multiples of an equal share across directions."""
    if (speech.shape != prob.shape or speech.ndim != 2 or not 2 <= speech.shape[1] <= 6
            or not np.isfinite(speech).all() or np.any((speech < 0) | (speech > 1))
            or not 0 <= minimum <= 1 or not 0 <= low < high <= 1):
        raise ValueError("Invalid directional VAD or calibration")
    seed = prob >= .5
    weak = grow(prob, .3) & ~seed
    leading = (speech == speech.max(axis=1, keepdims=True)) & (speech > minimum)
    leading &= leading.sum(axis=1, keepdims=True) == 1
    count = weak.sum(axis=0)
    votes = (weak & leading).sum(axis=0)
    share = votes / np.maximum(count, 1)
    weight = np.clip((share * prob.shape[1] - low) / (high - low), 0, 1)
    threshold = .5 - .2 * weight
    mask = binary_propagation(seed, structure=np.ones((3, 1)), mask=prob >= threshold)
    return mask, dict(weak=count.tolist(), votes=votes.tolist(), threshold=threshold.tolist())


def observations(root, room, key, ref):
    name = key+".npz"
    path = root/"prob"/(key+".npy")
    records = map(json.loads, (root/"prob/activity.jsonl").read_text().splitlines())
    record, = (r for r in records if r["id"] == key and r["mode"] == "connected" and r["threshold"] == .5)
    train, = (train for train, held in folds(by_room=True) if key in held)
    if (sha256(path) != record["probability_sha256"] or set(record["train"]) != set(train)
            or record["source"] != ref["source_audio_sha256"]):
        raise ValueError("Unexpected probability source or training fold")
    p = np.load(path)
    with np.load(root/"evidence"/name) as evidence, np.load(room/name) as old:
        if (evidence["source"].item() != record["source"] or evidence["model"].item() != MODEL_SHA
                or old["source"].item() != record["source"] or set(old["train"]) != set(train)
                or not np.array_equal(old["learned"], p >= .5)):
            raise ValueError("Wrong baseline or speech observations")
        return p, evidence["speech"]


def reusable(prior, output, *, exclude=()):
    """Check exact mono samples even when a changed crop has moved later file indices."""
    before = assemble(prior)
    after = json.loads((output/"groups.json").read_text())
    if any(before[k] != after[k] for k in ("samples", "source", "directions")):
        raise ValueError("Different recording")
    def identity(g):
        return g["direction"], g["separated"], tuple(map(tuple, g["spans"]))
    rows = map(json.loads, (prior/"decode.jsonl").read_text().splitlines())
    existing = {identity(g): row for g, row in zip(before["groups"], rows, strict=True)}
    for index, group in enumerate(after["groups"]):
        if index in exclude:
            continue
        row = existing.get(identity(group))
        if row is None:
            continue
        new = output/group["path"]
        a, ar = sf.read(prior/row["path"], dtype="float32")
        b, br = sf.read(new, dtype="float32")
        if (ar != RATE or br != RATE or not np.array_equal(a, b) or len(a) != row["samples"]
                or sha256(new) != group["sha256"]):
            raise ValueError("Same crop produced different audio")
        yield dict(row, path=group["path"], sha256=group["sha256"],
                   original_path=row["path"], original_sha256=row["sha256"])


def prepare(cache, room, root, key, *, write=False):
    ref, _, scores = inputs(cache, key)
    prob, speech = observations(root, room, key, ref)
    mask, info = adapt(prob, speech)
    n = round(ref["duration"] * RATE)
    grid = timeline(ref["turns"], n, HOP)
    samples = int((mask & (prob < .5)).sum())
    result = dict(id=key, **info, added_frames=samples, groups=len(speech_groups(mask, n)),
                  baseline=exact_error(grid, prob >= .5), unrestricted=exact_error(grid, grow(prob, .3)),
                  adaptive=exact_error(grid, mask))
    prior = room/(key+"-learned-full")
    if write and samples:
        wav = cache/"spatial-dev"/("" if key in CASES else "others")/(key+".wav")
        output = root/key
        write_groups(wav, output, ref["source_audio_sha256"], mask, templates(wav, scores))
        matches = list(reusable(prior, output))
        with (output/"reuse.jsonl").open("x") as stream:
            for match in matches:
                print(json.dumps(match, ensure_ascii=False), file=stream)
        result["reused"] = len(matches)
    if not samples:
        original = assemble(prior)
        if (original["source"] != ref["source_audio_sha256"] or original["samples"] != n
                or json.loads(json.dumps(speech_groups(mask, n))) !=
                [[g["direction"], g["spans"]] for g in original["groups"]]):
            raise ValueError("Unchanged recording differs from its original groups")
        result["reused"] = result["groups"]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "room", "root"):
        parser.add_argument(name, type=Path)
    parser.add_argument("keys", nargs="+", choices=CASES+OTHER_CASES)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    for key in args.keys:
        print(json.dumps(prepare(args.cache, args.room, args.root, key, write=args.write)), flush=True)
