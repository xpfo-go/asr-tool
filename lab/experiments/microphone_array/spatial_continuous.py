"""No internal annotation cuts: test spatial ASR on contiguous meetings."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from lab.benchmarks.continuous_replay import excerpt_end
from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import BLOCK, directions, templates, separate, restrict
from lab.experiments.microphone_array.spatial_meeting import CASES, OTHER_CASES, RATE, reference
from lab.experiments.microphone_array.spatial_score import deduplicate, route, stream_errors


def intervals(samples, block=10*RATE):
    start = 0
    while start < samples:
        end = min(start + block, samples)
        if samples - end < 3*RATE:
            end = samples
        yield start, end
        start = end


def prepare(cache, source, out, cases=CASES, *, estimate=False, energy_filter=False, whole=False):
    out.mkdir()
    manifest = {}
    for key in cases:
        ref = reference(cache, key)
        wav = source / (key + ".wav")
        if sha256(wav) != ref["source_audio_sha256"]:
            raise ValueError("Wrong eight-channel audio")
        scores = directions(wav, None if estimate else len(set(w["speaker"] for w in ref["words"])),
                            energy_filter=energy_filter)
        count = scores.shape[1]
        grid = out / (key + ".npy")
        np.save(grid, scores)
        manifest[grid.name] = sha256(grid)
        cov = templates(wav, scores)
        with sf.SoundFile(wav) as stream:
            n = stream.frames if whole else excerpt_end(ref["words"])
            for start, end in intervals(n):
                samples = stream.read(end-start, dtype="float32")
                if len(samples) != end-start:
                    raise ValueError("Truncated input")
                tracks = separate(samples, cov)
                short = restrict(tracks, scores, start)
                active = route(scores, start/RATE, end/RATE, [None]*(1+count))
                for i, track in enumerate([samples[:, 0], *tracks, *short]):
                    if (whole and 0 < i <= count) or (i and 1+(i-1)%count not in active):
                        continue
                    dest = out / f"{key}-{start}-{i}.wav"
                    sf.write(dest, track, RATE, subtype="FLOAT")
                    manifest[dest.name] = sha256(dest)
    manifest["whole"] = whole
    manifest["estimate"] = estimate
    manifest["energy_filter"] = energy_filter
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))


def _read_direction_scores(folder, key, manifest, ref, estimate):
    grid = folder / (key + ".npy")
    if sha256(grid) != manifest.pop(grid.name):
        raise ValueError("Directions changed")
    scores = np.load(grid)
    count = scores.shape[1]
    if (not 2 <= count <= 6 or len(scores) != round(ref["duration"] * RATE) // BLOCK or
            not np.isfinite(scores).all() or
            (not estimate and count != len(set(w["speaker"] for w in ref["words"])))):
        raise ValueError("Invalid direction grid")
    return scores, count


def _speaker_references(ref, samples):
    refs = defaultdict(str)
    for word in ref["words"]:
        if word["end"] <= samples / RATE:
            refs[word["speaker"]] += word["text"]
    return list(refs.values())


def _stream_variants(count, whole):
    variants = [("restricted", count), ("nested", count)]
    if not whole:
        return [("guarded", 0), *variants, ("combined", count)]
    return variants


def score(cache, folder, cases=CASES):
    manifest = json.loads((folder / "manifest.json").read_text())
    whole = manifest.pop("whole", False)
    estimate = manifest.pop("estimate", False)
    energy_filter = manifest.pop("energy_filter", False)
    rows = [json.loads(line) for line in (folder / "decode.jsonl").read_text().splitlines()]
    outputs = {r["path"]:r for r in rows}
    if len(outputs) != len(rows):
        raise ValueError("Duplicate outputs")
    results = []
    for key in cases:
        ref = reference(cache, key)
        n = round(ref["duration"] * RATE) if whole else excerpt_end(ref["words"])
        refs = _speaker_references(ref, n)
        scores, count = _read_direction_scores(folder, key, manifest, ref, estimate)
        variants = _stream_variants(count, whole)
        modes = {mode: [""] * count for mode in ["mono", "dominant", *(m for m, _ in variants)]}
        decisions = []
        for start, end in intervals(n):
            active = route(scores, start/RATE, end/RATE, [None]*(count+1))
            levels, texts = [], []
            for i in range(2*count+1):
                if (whole and 0 < i <= count) or (i and 1+(i-1)%count not in active):
                    levels.append(0)
                    texts.append("")
                    continue
                path = folder / f"{key}-{start}-{i}.wav"
                row = outputs.pop(path.name)
                if (manifest.pop(path.name) != row["sha256"] or sha256(path) != row["sha256"] or
                        row["samples"] != end-start or row["model"] != LARGE_ID):
                    raise ValueError("Unexpected decode")
                data, rate = sf.read(path, dtype="float32")
                if rate != RATE or data.shape != (end-start,):
                    raise ValueError("Unexpected track")
                if i == 0:
                    original, _ = sf.read(cache / "cases" / ref["id"] / "audio.wav",
                                          start=start, frames=end-start, dtype="float32")
                    if not np.array_equal(data, original):
                        raise ValueError("Wrong mono control")
                levels.append(float(np.mean(data**2)**.5))
                texts.append(row["text"])
            modes["mono"][0] += texts[0]
            primary = scores[round(start/BLOCK):round(end/BLOCK)].mean(axis=0).argmax()
            modes["dominant"][primary] += texts[0]
            decision = dict(start=start/RATE, end=end/RATE, active=active)
            for mode, extra in variants:
                candidates = [i+extra for i in active if i and texts[i+extra].strip()]
                kept = deduplicate(candidates, texts, levels, nested=mode == "nested")
                if mode == "combined" and decision["guarded"] == [0]:
                    kept = [0]
                decision[mode] = kept
                for i in kept:
                    k = i-extra-1 if i else primary
                    modes[mode][k] += texts[i]
            decisions.append(decision)
        results.append(dict(id=key, whole=whole, estimate=estimate, energy_filter=energy_filter, directions=count,
                            decisions=decisions, streams=modes,
                            metrics={m: stream_errors(refs, out) for m,out in modes.items()}))
    if outputs or manifest:
        raise ValueError("Unexpected inputs or outputs")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--other", action="store_true")
    parser.add_argument("--estimate", action="store_true", help="Estimate direction count during preparation")
    parser.add_argument("--energy-filter", action="store_true")
    parser.add_argument("--whole", choices=CASES + OTHER_CASES, help="Single full development meeting")
    args = parser.parse_args()
    if args.energy_filter and not args.estimate:
        parser.error("--energy-filter requires --estimate")
    if args.estimate and not args.source:
        parser.error("--estimate is for preparation only")
    if args.whole and args.other:
        parser.error("--whole selects a single meeting")
    cases = (args.whole,) if args.whole else OTHER_CASES if args.other else CASES
    if args.source:
        prepare(args.cache, args.source, args.folder, cases, estimate=args.estimate,
            energy_filter=args.energy_filter, whole=bool(args.whole))
    else:
        report = score(args.cache, args.folder, cases)
        if any(row["whole"] != bool(args.whole) for row in report):
            parser.error("Recording scope differs from requested scope")
        print(json.dumps(report, ensure_ascii=False, indent=2))
