"""Screen speech outside the frozen crops using only within-recording voice anchors."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.ndimage import binary_closing

from lab.experiments.microphone_array.beam_levels import HOP
from lab.experiments.microphone_array.beam_transcript import assemble
from lab.experiments.microphone_array.beam_vad import MODEL_SHA
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import separate, templates
from lab.experiments.microphone_array.spatial_meeting import RATE

ERES_SHA = "1a331345f04805badbb495c775a6ddffcdd1a732567d5ec8b3d5749e3c7a5e4b"


def occupied(meta):
    """Block every sample used as ASR context, including masked internal pauses."""
    used = np.zeros((meta["samples"]//HOP, meta["directions"]), dtype=bool)
    for g in meta["groups"]:
        a, b = g["spans"][0][0], g["spans"][-1][1]
        used[a//HOP:(b+HOP-1)//HOP, g["direction"]] = True
    return used


def candidates(prob, voice, used):
    if (prob.shape != voice.shape or used.shape != prob.shape or used.dtype != bool
            or prob.ndim != 2 or not 2 <= prob.shape[1] <= 6 or not prob.size
            or not all(np.isfinite(x).all() and x.min() >= 0 and x.max() <= 1 for x in (prob, voice))):
        raise ValueError("Invalid speech probabilities or crop mask")
    results = []
    for i in range(prob.shape[1]):
        p, v = prob[:, i], voice[:, i]
        peer = np.delete(voice, i, axis=1).max(axis=1)
        weak = (v >= .5) & ((p >= .18) | ((p >= .1) & (v > peer)))
        raw = binary_closing(weak, np.ones(3, dtype=bool)) & ~used[:, i]
        edges = np.flatnonzero(np.diff(np.r_[False, raw, False])).tolist()
        for a, b in zip(edges[::2], edges[1::2], strict=True):
            if (not 4 <= b-a <= 60 or p[a:b].max() < .2
                    or used[max(a-6, 0):b+6, i].any()):
                continue
            # Separate islands have at least three frames between them.
            start, end = max(a-2, 0), min(len(p), b+1)
            results.append(dict(direction=i, start=start*HOP, end=end*HOP, frames=b-a,
                                peak=float(p[a:b].max()), vad=float(v[a:b].mean()),
                                leads=int((v[a:b] > peer[a:b]).sum())))
    return sorted(results, key=lambda x: (x["start"], x["direction"]))


def anchors(prob, voice, used, i, count=8, width=40):
    """Non-overlapping high confidence windows from the same separated direction."""
    other = np.delete(prob, i, axis=1).max(axis=1)
    score = prob[:, i] * voice[:, i] * (1-other)
    size = len(score)//width
    values = score[:size*width].reshape(size, width).mean(axis=1)
    valid = used[:size*width, i].reshape(size, width).all(axis=1)
    order = np.argsort(-values, kind="stable")
    selected = [int(x) for x in order if valid[x] and values[x] > .1][:count]
    if len(selected) < 3:
        raise ValueError("Insufficient independent anchor speech")
    return [(x*width*HOP, (x+1)*width*HOP) for x in selected]


def normalized(vector):
    norm = np.linalg.norm(vector)
    if not np.isfinite(norm) or norm <= 0:
        raise ValueError("Invalid voice feature")
    return vector/norm


def voice_feature(extractor, pcm):
    stream = extractor.create_stream()
    stream.accept_waveform(RATE, np.ascontiguousarray(pcm, dtype=np.float32))
    stream.input_finished()
    if not extractor.is_ready(stream):
        raise ValueError("Insufficient audio")
    return normalized(np.asarray(extractor.compute(stream)))


def similarity(feature, centers, direction):
    sims = centers @ feature
    return float(sims[direction]), float(sims[direction]-np.delete(sims, direction).max())


def extract(source, grid, original, root, extractor, output):
    key = source.stem
    fingerprint = sha256(original/"decode.jsonl")
    meta = assemble(original)
    manifest = json.loads((grid.parent/"manifest.json").read_text())
    path = root/"prob"/(key+".npy")
    data = map(json.loads, (root/"prob/activity.jsonl").read_text().splitlines())
    record, = (r for r in data if r["id"] == key and r["mode"] == "connected" and r["threshold"] == .5)
    if (sha256(source) != meta["source"] or record["source"] != meta["source"]
            or sha256(path) != record["probability_sha256"] or not manifest["estimate"]
            or not manifest["energy_filter"] or sha256(grid) != manifest[grid.name] or grid.stem != key):
        raise ValueError("Different recording or grid")
    prob = np.load(path)
    with np.load(root/"evidence"/(key+".npz")) as evidence:
        if evidence["source"].item() != meta["source"] or evidence["model"].item() != MODEL_SHA:
            raise ValueError("Unexpected VAD input")
        voice = evidence["speech"]
    used = occupied(meta)
    crops = candidates(prob, voice, used)
    cov = templates(source, np.load(grid))
    if len(cov) != meta["directions"]:
        raise ValueError("Different direction count")
    positions = [anchors(prob, voice, used, i) for i in range(len(cov))]
    output.mkdir()
    with sf.SoundFile(source) as audio:
        if audio.frames != meta["samples"] or audio.samplerate != RATE or audio.channels != 8:
            raise ValueError("Expected full array recording")

        def track(i, start, end):
            audio.seek(start)
            return separate(audio.read(end-start, dtype="float32"), cov)[i]

        centers = np.stack([normalized(np.mean([voice_feature(extractor, track(i, a, b))
                                                for a, b in intervals], axis=0))
                            for i, intervals in enumerate(positions)])
        for row in crops:
            i = row["direction"]
            pcm = track(i, row["start"], row["end"])
            row["cosine"], row["margin"] = similarity(voice_feature(extractor, pcm), centers, i)
    if sha256(source) != meta["source"] or sha256(original/"decode.jsonl") != fingerprint:
        raise ValueError("Source or original transcript changed")
    report = dict(source=meta["source"], model=ERES_SHA, grid=sha256(grid),
                  decode=fingerprint, anchors=positions, candidates=crops)
    with (output/"islands.json").open("x") as f:
        json.dump(report, f, indent=2)
    print(key, len(crops), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "grid", "original", "root", "model", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if sha256(args.model) != ERES_SHA:
        parser.error("Expected ERes2Net base")
    import sherpa_onnx
    config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(args.model), num_threads=1, provider="cpu")
    extract(args.source, args.grid, args.original, args.root,
            sherpa_onnx.SpeakerEmbeddingExtractor(config), args.output)
