"""Pair untimed reference mentions with both decoders and candidate playback ranges."""

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from hashlib import sha256 as digest
import math
from pathlib import Path
import re

from evaluation.validation.mono_audit import excerpt, read, write
from evaluation.metrics.office_facts import analyze, inputs
from evaluation.metrics.quality import compare


def segment_intervals(raw):
    """Map output word positions to complete Whisper segments, including split words."""
    intervals, ends, pieces = [], [], []
    offset = 0
    for segment in raw["segments"]:
        start, end = segment["start"], segment["end"]
        if not 0 <= start <= end <= raw["duration"] + .05:
            raise ValueError("Invalid playback timeline")
        pieces.append(segment["text"])
        offset += len(segment["text"])
        intervals.append((start, end))
        ends.append(offset)
    if "".join(pieces) != raw["text"]:
        raise ValueError("Cannot map segments to output tokens")
    result = []
    for word in re.finditer(r"\S+", raw["text"]):
        i, j = bisect_right(ends, word.start()), bisect_right(ends, word.end()-1)
        result.append((min(t[0] for t in intervals[i:j+1]), max(t[1] for t in intervals[i:j+1])))
    return result


def hint(intervals, span, duration):
    a, b = span
    if not (0 <= a <= b <= len(intervals)) or not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid token range or audio duration")
    if not intervals:
        return None
    # A deletion has no output token. Retain both neighbouring segments if present.
    selected = intervals[a:b] if b > a else intervals[max(0, a-1):a+1]
    start = max(0., min(t[0] for t in selected)-1)
    end = min(duration, max(t[1] for t in selected)+1)
    if end <= start:
        return None
    return [start, end]


def paired(left, right):
    for l, r in zip(left, right, strict=True):
        if any(l[k] != r[k] for k in ("id", "begin", "end", "kind", "expected")):
            raise ValueError("Different fact roster")
        if (l["review_group"] == "random") != (r["review_group"] == "random"):
            raise ValueError("Random draw changed between models")
        outcome = {(True, True): "both", (False, False): "neither",
                   (True, False): "whisper_only", (False, True): "qwen_only"}
        yield l, r, outcome[l["literal_match"], r["literal_match"]]


def build(cache, roster, whisper, qwen, out):
    refs = inputs(cache)
    a, b = (analyze(cache, run, roster) for run in (whisper, qwen))
    left, right = (read(run / "report.json") for run in (whisper, qwen))
    reports, rows, changes = {}, {}, {}
    for domain in sorted({r["domain"] for r in refs.values()}):
        reports[domain] = compare([r for r in left if r["domain"] == domain],
                                  [r for r in right if r["domain"] == domain])
        changes[domain] = defaultdict(Counter)
    out.mkdir()
    (out / "blind").mkdir()
    for key, ref in refs.items():
        raw = read(whisper / (key+".json"))
        intervals = segment_intervals(raw)
        for w, q, outcome in paired(a["calls"][key]["rows"], b["calls"][key]["rows"]):
            changes[ref["domain"]][w["kind"]][outcome] += 1
            group = w["review_group"] or q["review_group"]
            if group is None:
                continue
            uid = f'{key}/{w["id"]}'
            window = hint(intervals, w["hyp_range"], ref["duration"])
            item = dict(group=group, status="pending", kind=w["kind"], outcome=outcome,
                        source_sha256=ref["audio_sha256"], approximate_interval=window,
                        reference_context=" ".join(ref["untimed_tokens"][max(0, w["begin"]-6):w["end"]+6]),
                        whisper=w, qwen=q)
            if window:
                path = out / "blind" / (digest(uid.encode()).hexdigest()[:20]+".wav")
                item.update(clip=path.name, clip_sha256=excerpt(cache / "cases" / key / "audio.wav", *window, path))
            rows[uid] = item
    write(out / "review.json", dict(reports=reports, changes=changes, pending=rows, roster=roster))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "roster", "whisper", "qwen", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    build(args.cache, read(args.roster), args.whisper, args.qwen, args.output)
