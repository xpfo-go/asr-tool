"""Measure support for an isolated continuation after each frozen ASR crop."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from lab.experiments.microphone_array.beam_align_score import attach
from lab.experiments.microphone_array.beam_guard import read_source
from lab.experiments.microphone_array.beam_islands import (
    ERES_SHA, anchors, normalized, occupied, similarity, voice_feature)
from lab.experiments.microphone_array.beam_levels import HOP
from lab.experiments.microphone_array.beam_vad import MODEL_SHA
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import FFT, separate, templates
from lab.experiments.microphone_array.spatial_meeting import RATE


def horizon(prob, speech):
    """Return a 64 ms frame count, including two hangover frames when available."""
    if (prob.ndim != 1 or prob.shape != speech.shape or len(prob) > 40
            or not all(np.isfinite(x).all() and np.all((x >= 0) & (x <= 1)) for x in (prob, speech))):
        raise ValueError("Invalid continuation observations")
    active = (speech >= .5) | ((speech >= .3) & (prob >= .15))
    last = -1
    for j, value in enumerate(active):
        if value:
            last = j
        elif j-last >= 4:
            break
    if last < 3 or active[:last+1].sum() < 4 or np.mean(speech[:min(12, last+1)]) < .50:
        return 0
    return min(len(prob), last+3)


def ranges(groups, samples, prob, voice):
    if prob.shape != voice.shape or len(prob) != samples//HOP:
        raise ValueError("Wrong recording length")
    later = {}
    result = []
    for j in reversed(range(len(groups))):
        g = groups[j]
        i = g["direction"]
        a, b = g["spans"][0][0], g["spans"][-1][1]
        stop = later.get(i, samples)
        if stop < b:
            raise ValueError("Overlapping windows")
        later[i] = a
        start = (b+HOP-1)//HOP
        end = min(stop//HOP, start+40)
        edge = (b-a)/RATE-g["starts"][-1] if g["starts"] else None
        if end-start < 5 or (edge is not None and edge > .8+1e-6):
            continue
        size = horizon(prob[start:end, i], voice[start:end, i])
        if not size:
            continue
        span = slice(start, start+size)
        result.append(dict(index=j, direction=i, start=b, end=(start+size)*HOP,
                           edge=edge, mean_vad=float(voice[span, i].mean()),
                           mean_prob=float(prob[span, i].mean())))
    return result[::-1]


def appended(audio, cov, start, end):
    """Keep the extension transform independent of the original waveform."""
    a = max(0, start-FFT)
    audio.seek(a)
    tracks = separate(audio.read(end-a, dtype="float32"), cov)[:, start-a:]
    if tracks.shape != (len(cov), end-start) or not np.isfinite(tracks).all():
        raise ValueError("Bad separated tail")
    return tracks


def evidence(source, grid, original, predictions, root, extractor, *, output):
    meta, _, raw, hashes = read_source(original, predictions)
    key = source.stem
    manifest = json.loads((grid.parent/"manifest.json").read_text())
    path = root/"prob"/(key+".npy")
    records = map(json.loads, (root/"prob/activity.jsonl").read_text().splitlines())
    record, = (r for r in records if r["id"] == key and r["mode"] == "connected" and r["threshold"] == .5)
    if (sha256(source) != meta["source"] or record["source"] != meta["source"]
            or sha256(path) != record["probability_sha256"] or not manifest["estimate"]
            or not manifest["energy_filter"] or sha256(grid) != manifest[grid.name] or grid.stem != key):
        raise ValueError("Unexpected recording or grid")
    prob = np.load(path)
    with np.load(root/"evidence"/(key+".npz")) as data:
        if data["source"].item() != meta["source"] or data["model"].item() != MODEL_SHA:
            raise ValueError("Wrong VAD evidence")
        voice = data["speech"]
    groups, _ = attach(meta["groups"], raw, hashes["decode"])
    crops = ranges(groups, meta["samples"], prob, voice)
    cov = templates(source, np.load(grid))
    used = occupied(meta)
    if len(cov) != meta["directions"] or prob.shape != used.shape:
        raise ValueError("Different directions")
    positions = [anchors(prob, voice, used, i) for i in range(len(cov))]
    output.mkdir()
    with sf.SoundFile(source) as audio:
        if audio.frames != meta["samples"] or audio.samplerate != RATE or audio.channels != 8:
            raise ValueError("Expected full array audio")

        def track(i, a, b):
            audio.seek(a)
            return separate(audio.read(b-a, dtype="float32"), cov)[i]

        centers = np.stack([normalized(np.mean([voice_feature(extractor, track(i, a, b))
                                                for a, b in intervals], axis=0))
                            for i, intervals in enumerate(positions)])
        for j, row in enumerate(crops):
            i = row["direction"]
            tracks = appended(audio, cov, row["start"], row["end"])
            pcm = tracks[i]
            rms = np.sqrt(np.mean(tracks.astype(float)**2, axis=1))
            row["ratio"] = float(rms[i]/max(1e-8, np.delete(rms, i).max()))
            row["cosine"], row["margin"] = similarity(voice_feature(extractor, pcm), centers, i)
            path = output/f'{row["index"]:05d}.wav'
            sf.write(path, pcm, RATE, subtype="FLOAT")
            row["sha256"] = sha256(path)
            if (j+1) % 100 == 0:
                print(key, j+1, len(crops), flush=True)
    if sha256(source) != meta["source"] or sha256(original/"decode.jsonl") != hashes["decode"]:
        raise ValueError("Changed source or transcript")
    report = dict(id=key, source=meta["source"], model=ERES_SHA, grid=sha256(grid),
                  parent=hashes, anchors=positions, candidates=crops)
    with (output/"report.json").open("x") as stream:
        json.dump(report, stream, indent=2)
    print(key, len(crops), "complete", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "grid", "original", "predictions", "root", "model", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if sha256(args.model) != ERES_SHA:
        parser.error("Expected ERes2Net base")
    import sherpa_onnx
    config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(args.model), num_threads=1, provider="cpu")
    evidence(args.source, args.grid, args.original, args.predictions, args.root,
             sherpa_onnx.SpeakerEmbeddingExtractor(config), output=args.output)
