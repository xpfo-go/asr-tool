"""Measure full-recording masked-beam levels without looking at annotations."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import BLOCK, separate, templates
from lab.experiments.microphone_array.spatial_meeting import CASES, OTHER_CASES, reference

HOP = 1024


def levels(wav, scores):
    cov = templates(wav, scores)
    chunks = []
    with sf.SoundFile(wav) as stream:
        for x in stream.blocks(blocksize=BLOCK*16, dtype="float32"):
            y = separate(x, cov)
            n = y.shape[1] // HOP
            if n:
                chunks.append(np.sqrt(np.mean(y[:, :n*HOP].reshape(len(cov), n, HOP)**2, axis=2)).T)
    return np.concatenate(chunks)


def measure(cache, source, folder, keys):
    manifest = json.loads((folder / "manifest.json").read_text())
    for key in keys:
        ref = reference(cache, key)
        wav = source / (key + ".wav")
        grid = folder / (key + ".npy")
        if (not manifest["estimate"] or not manifest["energy_filter"] or
                sha256(wav) != ref["source_audio_sha256"] or sha256(grid) != manifest[grid.name]):
            raise ValueError("Unexpected source or direction grid")
        scores = np.load(grid)
        dest = folder / (key + ".levels.npz")
        rms = levels(wav, scores)
        if not np.isfinite(rms).all() or len(rms) != round(ref["duration"]*16000)//HOP:
            raise ValueError("Invalid beam output")
        with dest.open("xb") as file:
            np.savez(file, levels=rms, grid=manifest[grid.name], source=ref["source_audio_sha256"])
        print(key, rms.shape, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--other", action="store_true")
    args = parser.parse_args()
    measure(args.cache, args.source, args.folder, OTHER_CASES if args.other else CASES)
