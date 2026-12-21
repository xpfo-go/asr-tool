"""Try masked Souden on frozen single-span separated crops, with no reference boundaries."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from lab.experiments.microphone_array.beam_guard import read_source
from lab.experiments.microphone_array.beam_souden import variants
from lab.experiments.microphone_array.beam_transcript import assemble
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import templates
from lab.experiments.microphone_array.spatial_meeting import RATE


def selection(groups, count=30):
    eligible = []
    for i, g in enumerate(groups):
        if not g["separated"] or len(g["spans"]) != 1 or g.get("separated_tail_samples"):
            continue
        a, b = g["spans"][0]
        if 1.5*RATE <= b-a <= 8*RATE:
            eligible.append(i)
    if not 0 < count <= len(eligible):
        raise ValueError("Insufficient eligible groups")
    return [eligible[j] for j in np.linspace(0, len(eligible)-1, count, dtype=int)]


def prepare(source, grid, original, output):
    meta = assemble(original)
    manifest = json.loads((grid.parent/"manifest.json").read_text())
    if (sha256(source) != meta["source"] or not manifest["estimate"] or not manifest["energy_filter"]
            or sha256(grid) != manifest[grid.name] or grid.stem != source.stem):
        raise ValueError("Unexpected recording or direction grid")
    cov = templates(source, np.load(grid))
    indices = selection(meta["groups"])
    output.mkdir()
    with sf.SoundFile(source) as audio:
        if (audio.channels != 8 or audio.samplerate != RATE or audio.frames != meta["samples"]
                or len(cov) != meta["directions"]):
            raise ValueError("Unexpected array geometry")
        for j, g in enumerate(meta["groups"]):
            del g["text"]
            path = output/g["path"]
            prior = original/g["path"]
            if j not in indices:
                path.symlink_to(prior.resolve(strict=True))
                continue
            a, b = g["spans"][0]
            audio.seek(a)
            signals = variants(audio.read(b-a, dtype="float32"), cov, g["direction"])
            frozen, rate = sf.read(prior, dtype="float32")
            if rate != RATE or not np.array_equal(frozen, signals["frozen"]):
                raise ValueError("Failed to reproduce control PCM")
            sf.write(path, signals["masked"], RATE, subtype="FLOAT")
            g["sha256"] = sha256(path)
    if sha256(source) != meta["source"]:
        raise ValueError("Recording changed")
    with (output/"groups.json").open("x") as stream:
        json.dump(dict(meta, replaced=indices, parent_decode=sha256(original/"decode.jsonl")), stream)


def verify(original, output):
    old, new = [read_source(p, p.parent) for p in (original, output)]
    before, after = old[0], new[0]
    indices = selection(before["groups"])
    if (indices != after["replaced"] or old[3]["decode"] != after["parent_decode"]
            or any(before[k] != after[k] for k in ("source", "samples", "directions"))):
        raise ValueError("Wrong trial inputs")
    changes = []
    for j, (g, h) in enumerate(zip(before["groups"], after["groups"], strict=True)):
        if dict(g, sha256=h["sha256"], text=h["text"]) != h:
            raise ValueError("Geometry changed")
        if j not in indices:
            if g != h or old[2][j]["items"] != new[2][j]["items"]:
                raise ValueError("Unselected crop changed")
        elif g["text"] != h["text"]:
            changes.append(dict(group=j, start=g["spans"][0][0]/RATE, direction=g["direction"],
                                before=g["text"], after=h["text"]))
    return dict(id=output.name, selected=len(indices), changes=changes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--prepare", nargs=2, metavar=("SOURCE", "GRID"), type=Path)
    args = parser.parse_args()
    if args.prepare:
        prepare(*args.prepare, args.original, args.output)
    else:
        print(json.dumps(verify(args.original, args.output), ensure_ascii=False))
