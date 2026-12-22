"""Keep a changed tail only with spatial support and no new concurrent four-gram."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from lab.experiments.microphone_array.beam_align_score import attach
from lab.experiments.microphone_array.beam_extend import extensions
from lab.experiments.microphone_array.beam_guard import grams, paired, write_choice
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import FFT, separate, templates


def decision(old, trial, peers, tracks, threshold):
    power = np.mean(tracks.astype(np.float64)**2, axis=1)
    target = power[old["direction"]]
    other = np.delete(power, old["direction"]).max()
    if target <= 0 or target < threshold**2 * other:
        return "weak"
    novel = grams(trial["text"], 4) - grams(old["text"], 4)
    a, b = trial["spans"][0][0], trial["spans"][-1][1]
    if any(peer["direction"] != old["direction"] and peer["spans"][0][0] < b
           and peer["spans"][-1][1] > a and not grams(peer["text"], 4).isdisjoint(novel)
           for peer in peers):
        return "duplicate"
    return "take"


def choose(source, grid, original, extended, predictions, output, *, threshold):
    if not np.isfinite(threshold) or threshold < 0:
        raise ValueError("Invalid RMS ratio")
    sources = paired(original, extended, original.parent, predictions)
    base, _, rows, logs = sources[0]
    trial = sources[1][0]
    manifest = json.loads((grid.parent/"manifest.json").read_text())
    if (sha256(source) != base["source"] or not manifest["estimate"] or not manifest["energy_filter"]
            or sha256(grid) != manifest[grid.name] or source.stem != grid.stem):
        raise ValueError("Mismatched direction grid or source")
    cov = templates(source, np.load(grid))
    if len(cov) != base["directions"]:
        raise ValueError("Unexpected number of directions")
    attached, _ = attach(base["groups"], rows, logs["decode"])
    sizes = extensions(attached, base["samples"])
    choices = {}
    with sf.SoundFile(source) as stream:
        for i, (old, new, size) in enumerate(zip(base["groups"], trial["groups"], sizes, strict=True)):
            if not size:
                if old != new:
                    raise ValueError("Unexpected change outside extension")
                continue
            b = old["spans"][-1][1]
            spans = old["spans"][:-1]+[[old["spans"][-1][0], b+size]]
            if (new["spans"] != spans or new["separated_tail_samples"] != size
                    or new["direction"] != old["direction"] or old["separated"] != new["separated"]):
                raise ValueError("Changed geometry")
            if old["text"] == new["text"]:
                choices[i] = "unchanged"
                continue
            a = max(0, b-FFT)
            stream.seek(a)
            tracks = separate(stream.read(b+size-a, dtype="float32"), cov)[:, b-a:]
            prior = sf.read(original/old["path"], dtype="float32")[0]
            test = sf.read(extended/new["path"], dtype="float32")[0]
            if not np.array_equal(test, np.concatenate((prior, tracks[old["direction"]]))):
                raise ValueError("Extension does not match source")
            choices[i] = decision(old, new, base["groups"], tracks, threshold)
    chosen = {i for i, result in choices.items() if result == "take"}
    write_choice(original, extended, sources, output, chosen, dict(threshold=threshold, choices=choices))
    print(output.name, len(chosen), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "grid", "original", "extended", "predictions", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--threshold", type=float, default=.5)
    args = parser.parse_args()
    choose(args.source, args.grid, args.original, args.extended, args.predictions,
        args.output, threshold=args.threshold)
