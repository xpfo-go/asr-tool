"""Controlled mono meeting separation. No multichannel features or speaker identities at inference."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

WEIGHTS = "4f238ff0ae1409eff9f6caf76502576976bd45188cd73eba19124688bc442b19"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def cases(cache, other=False):
    from lab.experiments.microphone_array.spatial_meeting import CASES, OTHER_CASES, RATE, reference, select
    for followup in ((False,) if other else (False, True)):
        for key in (OTHER_CASES if other else CASES):
            ref = reference(cache, key)
            wav = cache / "cases" / ref["id"] / "audio.wav"
            for i, clip in enumerate(select(ref["words"], followup=followup)):
                start, end = [round(clip[k] * RATE) for k in ("start", "end")]
                audio, rate = sf.read(wav, start=start, stop=end, dtype="float32")
                if rate != RATE or audio.shape != (end-start,):
                    raise ValueError("Invalid source")
                yield f"{int(followup)}-{key}-{i}", clip, audio


def prepare(cache, folder, other=False):
    folder.mkdir()
    for name, _, audio in cases(cache, other):
        sf.write(folder / f"{name}-0.wav", audio, 16000, subtype="FLOAT")


def separate(folder, model_dir):
    import torch
    from modelscope.models.audio.separation.m2.mossformer import MossFormer2
    weights = model_dir / "pytorch_model.pt"
    if digest(weights) != WEIGHTS:
        raise ValueError("Unexpected separation model")
    torch.set_num_threads(4)
    model = MossFormer2(str(model_dir))
    model.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True), strict=True)
    model.eval()
    paths = sorted(folder.glob("*-0.wav"))
    if not paths:
        raise ValueError("No controls")
    with (folder / "separation.jsonl").open("x") as log, torch.inference_mode():
        for path in paths:
            audio, rate = sf.read(path, dtype="float32")
            if rate != 16000 or audio.ndim != 1 or not np.isfinite(audio).all():
                raise ValueError("Expected finite 16 kHz mono input")
            down = resample_poly(audio, 1, 2)
            result = model(torch.from_numpy(down).unsqueeze(0)).numpy()[0]
            if result.shape != (len(down), 2) or not np.isfinite(result).all():
                raise ValueError("Invalid separation result")
            peaks = np.max(abs(result), axis=0)
            tracks = [resample_poly(down, 2, 1)[:len(audio)]]
            for track, peak in zip(result.T, peaks):
                normalized = track * (.5/peak) if peak else track
                tracks.append(resample_poly(normalized, 2, 1)[:len(audio)])
            name = path.stem[:-2]
            hashes = [digest(path)]
            for j, track in enumerate(tracks, 1):
                dest = folder / f"{name}-{j}.wav"
                if dest.exists() or track.shape != audio.shape or not np.isfinite(track).all():
                    raise ValueError("Invalid output or existing track")
                sf.write(dest, track, 16000, subtype="FLOAT")
                hashes.append(digest(dest))
            print(json.dumps(dict(id=name, weights=WEIGHTS, hashes=hashes, peaks=peaks.tolist())),
                  file=log, flush=True)


def apply_gate(peaks, texts):
    from lab.experiments.microphone_array.spatial_score import deduplicate
    if len(peaks) != 2 or not np.isfinite(peaks).all() or min(peaks) < 0:
        raise ValueError("Invalid output levels")
    if min(peaks) < .1*max(peaks) or not all(t.strip() for t in texts[2:]):
        return [0]
    return deduplicate([2, 3], texts, [0, 0, *peaks], nested=True)


def conservative_gate(peaks, texts):
    """Abstain if one separated stream already explains most of the original."""
    from rapidfuzz.distance import LCSseq
    from lab.experiments.microphone_array.spatial_score import compact
    selected = apply_gate(peaks, texts)
    original = compact(texts[0])
    if len(original) < 8:
        return [0]
    if any(LCSseq.similarity(original, compact(texts[i])) >= .8*len(original) for i in selected):
        return [0]
    return selected


def score(cache, folder, other=False):
    from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID
    from lab.experiments.microphone_array.spatial_score import stream_errors
    from lab.metrics.metrics import error_counts
    def indexed(filename, key):
        lines = (folder / filename).read_text().splitlines()
        by_key = {r[key]: r for r in map(json.loads, lines)}
        if len(by_key) != len(lines):
            raise ValueError("Duplicate inference output")
        return by_key
    sources = indexed("separation.jsonl", "id")
    logs = indexed("decode.jsonl", "path")
    totals = defaultdict(Counter)
    results = []
    for name, clip, audio in cases(cache, other):
        source = sources.pop(name)
        if source["weights"] != WEIGHTS or len(source["hashes"]) != 4:
            raise ValueError("Invalid separation manifest")
        texts = []
        for j, checksum in enumerate(source["hashes"]):
            path = folder / f"{name}-{j}.wav"
            row = logs.pop(path.name)
            if (row["sha256"] != checksum or digest(path) != checksum or row["model"] != LARGE_ID
                    or row["samples"] != len(audio)):
                raise ValueError("Wrong audio, length or model")
            samples, rate = sf.read(path, dtype="float32")
            if rate != 16000 or samples.shape != audio.shape or (j == 0 and not np.array_equal(audio, samples)):
                raise ValueError("Different source audio")
            texts.append(row["text"])
        selected = apply_gate(source["peaks"], texts)
        conservative = conservative_gate(source["peaks"], texts)
        refs = defaultdict(str)
        for word in clip["words"]:
            refs[word["speaker"]] += word["text"]
        stats = {}
        for mode, indices in (("original", [0]), ("narrow", [1]), ("both", [2,3]), ("gate", selected),
                              ("conservative", conservative)):
            cost = stream_errors(list(refs.values()), [texts[j] for j in indices])
            totals[clip["peak"], mode].update(cost)
            stats[mode] = cost["errors"]
        plain = error_counts(" ".join(w["text"] for w in clip["words"]), texts[0], True)
        results.append(dict(id=name, start=clip["start"], end=clip["end"], peak=clip["peak"],
                            length=plain["length"], original_errors=plain["errors"], cp=stats,
                            selected=selected, conservative=conservative, peaks=source["peaks"]))
    if logs or sources:
        raise ValueError("Unexpected extra inference outputs")
    return dict(clips=results, totals=[dict(peak=k, mode=m, **v) for (k,m),v in sorted(totals.items())])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "separate", "score"))
    parser.add_argument("cache", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--other", action="store_true")
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.cache, args.folder, args.other)
    elif args.action == "separate":
        separate(args.folder, args.cache / "mossformer2-modelscope")
    else:
        print(json.dumps(score(args.cache, args.folder, args.other), indent=2))
