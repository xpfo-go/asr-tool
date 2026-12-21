"""Restore internal audio in fixed ASR crops. Never use a reference transcript."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.ndimage import maximum_filter1d, uniform_filter1d

from lab.experiments.microphone_array.beam_transcript import assemble
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import separate, templates
from lab.experiments.microphone_array.spatial_meeting import RATE


def support_gain(spans, length):
    first = spans[0][0]
    supported = np.zeros(length, dtype=bool)
    for a, b in spans:
        supported[a-first:b-first] = True
    return uniform_filter1d(maximum_filter1d(supported, 641).astype(np.float32), 641)


def restore(source, grid, original, target):
    meta = assemble(original)
    manifest = json.loads((grid.parent/"manifest.json").read_text())
    if (sha256(source) != meta["source"] or not manifest["estimate"] or not manifest["energy_filter"]
            or sha256(grid) != manifest[grid.name] or source.stem != grid.stem):
        raise ValueError("Mismatched direction grid or source")
    cov = templates(source, np.load(grid))
    if len(cov) != meta["directions"]:
        raise ValueError("Unexpected number of directions")
    target.mkdir()
    changed = 0
    with sf.SoundFile(source) as audio:
        if audio.frames != meta["samples"] or audio.samplerate != RATE or audio.channels != 8:
            raise ValueError("Expected full eight-channel audio")
        for group in meta["groups"]:
            del group["text"]
            spans = group["spans"]
            src = original/group["path"]
            dst = target/group["path"]
            if len(spans) == 1:
                dst.symlink_to(src.resolve())
                continue
            start, stop = spans[0][0], spans[-1][1]
            audio.seek(start)
            data = audio.read(stop-start, dtype="float32")
            track = separate(data, cov)[group["direction"]] if group["separated"] else data[:, 0]
            prior, rate = sf.read(src, dtype="float32")
            if (rate != RATE or len(track) != stop-start or not np.isfinite(track).all()
                    or not np.array_equal(prior, track*support_gain(spans, len(track)))):
                raise ValueError("Cannot reproduce the frozen masked waveform")
            sf.write(dst, track, RATE, subtype="FLOAT")
            group["sha256"] = sha256(dst)
            changed += 1
    if sha256(source) != meta["source"]:
        raise ValueError("Source changed")
    (target/"groups.json").write_text(json.dumps(meta, indent=2))
    print(source.stem, changed, len(meta["groups"]), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "grid", "original", "target"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    restore(args.source, args.grid, args.original, args.target)
