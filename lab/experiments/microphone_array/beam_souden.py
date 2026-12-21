"""Paired development probe for Souden MVDR on one known target direction per turn."""

import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from lab.experiments.microphone_array.beam_detector import inputs
from lab.experiments.microphone_array.beam_guard import read_source
from lab.experiments.microphone_array.beam_timing import joint
from lab.metrics.metrics import error_counts
from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID
from lab.experiments.meetings.overlap_errors import overlap_group
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import FFT, WINDOW, separate, templates, unit
from lab.experiments.microphone_array.spatial_meeting import CASES, RATE
from lab.experiments.microphone_array.spatial_score import compact


def weights(target, noise):
    """Souden et al. channel-zero reference, input covariances already loaded."""
    if target.shape != noise.shape or target.ndim != 3 or target.shape[1:] != (8, 8):
        raise ValueError("Expected paired eight-channel covariance matrices")
    product = np.linalg.solve(noise, target)
    scale = product.trace(axis1=1, axis2=2)
    if not np.isfinite(product).all() or (scale.real <= 0).any():
        raise ValueError("Unusable spatial covariance")
    return product[:, :, 0]/(scale[:, None]+1e-8)


def variants(samples, cov, direction):
    if (samples.ndim != 2 or samples.shape[1] != 8 or not len(samples)
            or not np.isfinite(samples).all() or direction not in range(len(cov))):
        raise ValueError("Invalid target direction or audio")
    hop = FFT//2
    padded = np.pad(samples, ((hop, hop+(-len(samples)) % hop), (0, 0)))
    frames = np.lib.stride_tricks.sliding_window_view(padded, FFT, axis=0)[::hop]
    x = np.fft.rfft(frames*WINDOW, axis=2).transpose(2, 1, 0)
    y = unit(x.transpose(0, 2, 1)).transpose(0, 2, 1)
    logits = []
    for c in cov:
        q = (y.conj() * np.linalg.solve(c, y)).sum(axis=1).real
        logits.append(-8*np.log(q.clip(1e-6)) - np.linalg.slogdet(c)[1][:, None])
    logits = np.stack(logits)
    p = np.exp(logits-logits.max(axis=0))
    mask = np.sqrt(p[direction]/p.sum(axis=0))
    w = weights(cov[direction], np.delete(cov, direction, axis=0).sum(axis=0))
    z = (w.conj()[:, :, None]*x).sum(axis=1)
    spectra = np.stack([z, z*mask])
    pieces = np.fft.irfft(spectra, axis=1).transpose(0, 2, 1)*WINDOW
    out = np.zeros((2, len(padded)), dtype=np.float32)
    for offset in (0, 1):
        values = pieces[:, offset::2].reshape(2, -1)
        out[:, offset*hop:offset*hop+values.shape[1]] += values
    scale = WINDOW[:hop]**2 + WINDOW[hop:]**2
    signals = out[:, hop:hop+len(samples)]/np.resize(scale, len(samples))
    if not np.isfinite(signals).all():
        raise ValueError("Invalid waveform")
    return dict(mic=samples[:, 0], frozen=separate(samples, cov)[direction],
                souden=signals[0], masked=signals[1])


def select(ref, groups, mapping, *, followup=False):
    """Diagnostic selection using annotations. Never use this to prepare a meeting draft."""
    from lab.experiments.microphone_array.beam_gap_audit import coverage
    missing = coverage(ref["words"], groups, mapping)["long"]
    if not followup:
        for word in missing:
            yield "missing", word
    for category in ("none", "majority"):
        words = [w for w in ref["words"] if len(compact(w["text"])) >= 6 and w not in missing
                 and .6 <= w["end"]-w["start"] <= 4 and overlap_group(w, ref["turns"]) == category]
        if len(words) < 6:
            if followup and category == "majority":
                raise ValueError("Too few overlapping intervals")
            continue
        selected = [words[idx] for idx in np.linspace(0, len(words)-1, 6, dtype=int)]
        if followup:
            if category != "majority":
                continue
            blocked = [(w["start"], w["end"]) for w in missing+selected]
            blocked.extend((w["start"], w["end"]) for w in ref["words"]
                           if len(compact(w["text"])) >= 6 and .6 <= w["end"]-w["start"] <= 4
                           and overlap_group(w, ref["turns"]) == "none")
            available = []
            for w in sorted(words, key=lambda w: w["start"]):
                if any(w["start"] < b and w["end"] > a for a, b in blocked):
                    continue
                available.append(w)
                blocked.append((w["start"], w["end"]))
            if len(available) < 30:
                raise ValueError("Too few independent overlapping intervals")
            selected = [available[idx] for idx in np.linspace(0, len(available)-1, 30, dtype=int)]
        for w in selected:
            yield category, w


def prepare(cache, reviewed, output, keys, *, followup=False):
    output.mkdir()
    records = []
    for key in keys:
        ref, _, scores = inputs(cache, key)
        source = cache/"spatial-dev"/("" if key in CASES else "others")/(key+".wav")
        meta = read_source(reviewed/key, reviewed)[0]
        if sha256(source) != meta["source"] or meta["source"] != ref["source_audio_sha256"]:
            raise ValueError("Wrong recording")
        mapping = joint(ref, meta["groups"])["mapping"]
        cov = templates(source, scores)
        for category, w in select(ref, meta["groups"], mapping, followup=followup):
            i = mapping[w["speaker"]]
            a, b = (round(w[k]*RATE) for k in ("start", "end"))
            x, rate = sf.read(source, start=a, stop=b, dtype="float32")
            if rate != RATE or len(x) != b-a:
                raise ValueError("Invalid reference window")
            for method, pcm in variants(x, cov, i).items():
                if followup and method not in ("frozen", "masked"):
                    continue
                path = output/f"{len(records):05d}.wav"
                sf.write(path, pcm, RATE, subtype="FLOAT")
                records.append(dict(id=key, word=w, direction=i, category=category, method=method,
                                    path=path.name, sha256=sha256(path), samples=len(pcm)))
    with (output/"clips.json").open("x") as f:
        json.dump(records, f, ensure_ascii=False)


def summarize(folder):
    clips = json.loads((folder/"clips.json").read_text())
    rows = map(json.loads, (folder/"decode.jsonl").read_text().splitlines())
    totals = {}
    for item, row in zip(clips, rows, strict=True):
        if (any(item[k] != row[k] for k in ("path", "samples", "sha256"))
                or row["model"] != LARGE_ID or sha256(folder/item["path"]) != row["sha256"]):
            raise ValueError("Wrong decoded audio")
        stat = error_counts(item["word"]["text"], row["text"], True)
        item.update(text=row["text"], errors=stat["errors"])
        key = item["category"]+"-"+item["method"]
        totals.setdefault(key, Counter()).update(errors=stat["errors"], length=stat["length"], clips=1)
    return dict(totals=totals, clips=clips)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--prepare", nargs=2, metavar=("CACHE", "REVIEWED"), type=Path)
    parser.add_argument("--keys", nargs="+")
    parser.add_argument("--followup", action="store_true")
    args = parser.parse_args()
    if args.prepare:
        if not args.keys or len(set(args.keys)) != len(args.keys):
            parser.error("Expected distinct development keys")
        prepare(*args.prepare, args.folder, args.keys, followup=args.followup)
    else:
        print(json.dumps(summarize(args.folder), ensure_ascii=False))
