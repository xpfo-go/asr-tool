"""Score all spatial streams, including duplicates and extra output, on dev excerpts."""

import argparse
from collections import Counter, defaultdict
from itertools import permutations
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from rapidfuzz.distance import Levenshtein, Indel, LCSseq

from lab.metrics.metrics import error_counts, normalize
from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID
from lab.experiments.microphone_array.spatial_filter import BLOCK
from lab.experiments.microphone_array.spatial_meeting import CASES, RATE, reference, select
from lab.validation.provenance import sha256


def compact(text):
    return normalize(text).replace(" ", "")


def fourgrams(streams):
    counts = Counter()
    for stream in streams:
        chars = compact(stream)
        counts.update(chars[i:i+4] for i in range(len(chars)-3))
    return counts


def match_streams(refs, outputs):
    """Minimum character cost with one unique stream per reference speaker."""
    n = max(len(refs), len(outputs))
    source = list(map(compact, refs)) + [""] * (n - len(refs))
    target = list(map(compact, outputs)) + [""] * (n - len(outputs))
    costs = [[Levenshtein.distance(a, b) for b in target] for a in source]
    order = min(permutations(range(n)), key=lambda p: sum(costs[i][j] for i, j in enumerate(p)))
    return source, target, order


def stream_errors(refs, outputs):
    source, target, order = match_streams(refs, outputs)
    counts = Counter()
    for i, j in enumerate(order):
        if not source[i]:
            counts["insertions"] += len(target[j])
            counts["errors"] += len(target[j])
            continue
        row = error_counts(source[i], target[j], True)
        counts.update({k: row[k] for k in ("length", "errors", "insertions", "deletions", "substitutions")})
    grams_ref, grams_hyp = fourgrams(refs), fourgrams(outputs)
    counts.update(ref4=grams_ref.total(), hyp4=grams_hyp.total(), hit4=(grams_ref & grams_hyp).total())
    return counts


def route(scores, start, end, texts, threshold=.4):
    """Use mono unless at least two directions have independent acoustic support."""
    segment = scores[round(start * RATE / BLOCK):round(end * RATE / BLOCK)]
    if len(texts) != scores.shape[1] + 1 or not len(segment):
        raise ValueError("Invalid spatial grid")
    active = [i + 1 for i, v in enumerate(segment.max(axis=0)) if v > threshold]
    return active if len(active) > 1 else [0]


def nested_duplicate(a, b):
    # For differently sized outputs, check whether most of the shorter
    # utterance is echoed in the longer stream in the same order.
    size = min(len(a), len(b))
    return size >= 12 and LCSseq.similarity(a, b) >= .8 * size


def deduplicate(active, texts, levels, *, nested=False):
    """Suppress near-duplicate leakage, preserving the stronger separated track."""
    if active == [0]:
        return active
    kept = []
    for i in sorted(active, key=lambda j: -levels[j]):
        a = compact(texts[i])
        if any(min(len(a), len(compact(texts[j]))) >= 8 and
               (Indel.normalized_similarity(a, compact(texts[j])) >= .65 or
                (nested and nested_duplicate(a, compact(texts[j])))) for j in kept):
            continue
        kept.append(i)
    return sorted(kept) if len(kept) > 1 else [0]


def _score_clip(clip, scores, texts, levels, totals, clip_id):
    count = len(texts) - 1
    active = route(scores, clip["start"], clip["end"], texts)
    kept = deduplicate(active, texts, levels)
    nested = deduplicate(active, texts, levels, nested=True)
    words = clip["words"]
    refs = defaultdict(str)
    for word in words:
        refs[word["speaker"]] += word["text"]
    mono = error_counts(" ".join(w["text"] for w in words), texts[0], True)
    result = {}
    for policy, indices in (("mono", [0]), ("all", range(1, count+1)), ("routed", active),
                            ("guarded", kept), ("nested", nested)):
        outputs = [texts[j] for j in indices]
        cost = stream_errors(list(refs.values()), outputs)
        totals[clip["peak"], policy].update(cost)
        result[policy] = cost["errors"]
    print(json.dumps(dict(id=clip_id, kept=kept, peak=clip["peak"], length=mono["length"],
                          mono_cer_errors=mono["errors"], active=active, cp=result)))


def evaluate(cache, folder, *, followup=False, gated=False):
    rows = [json.loads(line) for line in (folder / "decode.jsonl").read_text().splitlines()]
    decoded = {row["path"]: row for row in rows}
    clips = json.loads((folder / "clips.json").read_text())
    totals = defaultdict(Counter)
    used = set()
    for key in CASES:
        ref = reference(cache, key)
        scores = np.load(folder / (key + ".npy"))
        count = len({w["speaker"] for w in ref["words"]})
        if scores.shape != (round(ref["duration"] * RATE) // BLOCK, count) or not np.isfinite(scores).all():
            raise ValueError("Bad direction scores")
        for i, clip in enumerate(select(ref["words"], followup=followup)):
            saved = clips.pop(0)
            if gated:
                clip["gated"] = True
            tracks = saved.pop("tracks")
            if saved.pop("scores_sha256") != sha256(folder / (key + ".npy")):
                raise ValueError("Direction scores changed")
            if saved.pop("id") != f"{key}-{i}" or saved != clip or len(tracks) != count + 1:
                raise ValueError("Unexpected selection")
            texts = []
            levels = []
            for j, track in enumerate(tracks):
                name = f"{key}-{i}-{j}.wav"
                row = decoded[name]
                if (track["path"] != name or sha256(folder / name) != track["sha256"] or
                        track["sha256"] != row["sha256"] or row["model"] != LARGE_ID or
                        row["samples"] != round((clip["end"] - clip["start"]) * RATE)):
                    raise ValueError("Audio or model mismatch")
                used.add(name)
                data, rate = sf.read(folder / name, dtype="float32")
                if rate != RATE or len(data) != row["samples"] or data.ndim != 1:
                    raise ValueError("Invalid track")
                if j == 0:
                    original, _ = sf.read(cache / "cases" / ref["id"] / "audio.wav",
                                          start=round(clip["start"] * RATE), frames=len(data), dtype="float32")
                    if not np.array_equal(original, data):
                        raise ValueError("Different baseline channel")
                levels.append(float(np.mean(data**2)**.5))
                if levels[-1] != track["rms"]:
                    raise ValueError("Invalid track level")
                texts.append(row["text"])
            _score_clip(clip, scores, texts, levels, totals, f"{key}-{i}")
    if clips or len(rows) != len(used) or used != set(decoded):
        raise ValueError("Extra clips or decodes")
    for (peak, policy), counts in sorted(totals.items()):
        print(json.dumps(dict(peak=peak, policy=policy, **counts)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--followup", action="store_true")
    parser.add_argument("--gated", action="store_true")
    args = parser.parse_args()
    evaluate(args.cache, args.folder, followup=args.followup, gated=args.gated)
