"""Test extra separated audio after a word onset close to the crop boundary."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from lab.experiments.microphone_array.beam_align_score import attach, digest
from lab.experiments.microphone_array.beam_transcript import assemble
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import FFT, separate, templates
from lab.experiments.microphone_array.spatial_meeting import RATE


def extensions(groups, samples, *, edge_ms=160, extra_ms=640):
    """Do not cross the next crop in the same direction or the end of the recording."""
    later = {}
    sizes = []
    for group in reversed(groups):
        direction = group["direction"]
        a, b = group["spans"][0][0], group["spans"][-1][1]
        remaining = later.get(direction, samples)-b
        if remaining < 0:
            raise ValueError("Overlapping crops in one direction")
        later[direction] = a
        starts = group["starts"]
        close = starts and b-a-round(starts[-1]*RATE) <= round(edge_ms*RATE/1000)
        sizes.append(min(remaining, round(extra_ms*RATE/1000)) if close else 0)
    return sizes[::-1]


def extend(source, grid, original, predictions, target):
    meta = assemble(original)
    manifest = json.loads((grid.parent/"manifest.json").read_text())
    if (sha256(source) != meta["source"] or not manifest["estimate"] or not manifest["energy_filter"]
            or sha256(grid) != manifest[grid.name] or source.stem != grid.stem):
        raise ValueError("Mismatched direction grid or source")
    cov = templates(source, np.load(grid))
    if len(cov) != meta["directions"]:
        raise ValueError("Unexpected number of directions")
    rows = map(json.loads, predictions.read_text().splitlines())
    log = digest(original/"decode.jsonl")
    groups, _ = attach(meta["groups"], rows, log)
    sizes = extensions(groups, meta["samples"])
    target.mkdir()
    with sf.SoundFile(source) as audio:
        if audio.frames != meta["samples"] or audio.samplerate != RATE or audio.channels != 8:
            raise ValueError("Expected full eight-channel audio")
        for group, size in zip(meta["groups"], sizes, strict=True):
            del group["text"]
            src = original/group["path"]
            dst = target/group["path"]
            if not size:
                dst.symlink_to(src.resolve())
                continue
            b = group["spans"][-1][1]
            # Preserve every original sample. Include preceding samples only for STFT context.
            a = max(0, b-FFT)
            audio.seek(a)
            extra = separate(audio.read(b+size-a, dtype="float32"), cov)[group["direction"], b-a:]
            prior, rate = sf.read(src, dtype="float32")
            if len(extra) != size or not np.isfinite(extra).all() or rate != RATE:
                raise ValueError("Invalid extension")
            sf.write(dst, np.concatenate((prior, extra)), RATE, subtype="FLOAT")
            group["spans"][-1][1] += size
            group["sha256"] = sha256(dst)
            group["separated_tail_samples"] = size
    if sha256(source) != meta["source"] or digest(original/"decode.jsonl") != log:
        raise ValueError("Input changed")
    (target/"groups.json").write_text(json.dumps(meta, indent=2))
    print(source.stem, sum(s > 0 for s in sizes), sum(sizes)/RATE, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "grid", "original", "predictions", "target"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    extend(args.source, args.grid, args.original, args.predictions, args.target)
