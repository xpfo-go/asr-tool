"""Review literal Mandarin phrases on one matched, timed speaker stream per reference."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

import jiwer

from lab.experiments.microphone_array.beam_align import digest
from lab.experiments.microphone_array.beam_combined import combine
from lab.experiments.microphone_array.beam_timing import joint
from lab.experiments.microphone_array.beam_transcript import assemble
from lab.experiments.microphone_array.spatial_meeting import RATE, reference
from lab.experiments.microphone_array.spatial_score import compact


PATTERNS = {
    "negative": re.compile(r"不会|不能|不要|不行|不对|不是|没有|没法|不用|不够|不需要|不可以|不应该"),
    "quantity": re.compile(r"[0-9零〇一二三四五六七八九十百千万亿两]+"
                           r"(?:个左右|分钟|小时|公里|平米|平方米|块钱|万元|个月|岁|天|元|块|万|年|月|日|号|点|辆|个)"),
    "term": re.compile(r"电商|停车位|房租|堵车|邮政车|充电宝|短视频|快手|抖音|世界一家亲|盲盒|搬家公司"),
}


def occurrences(text):
    for name, pattern in PATTERNS.items():
        for match in pattern.finditer(text):
            if name == "quantity" and match.group() in {"一个", "一点", "一块"}:
                continue
            yield name, match


def phrases(words, groups, mapping):
    """Require consecutive equal characters and time support for every owning piece."""
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Ambiguous speaker mapping")
    for speaker in sorted({w["speaker"] for w in words}):
        units = [w for w in words if w["speaker"] == speaker]
        source = [compact(w["text"]) for w in units]
        pieces = [g for g in groups if g["direction"] == mapping.get(speaker)]
        output = [compact(g["text"]) for g in pieces]
        owners = [i for i, text in enumerate(output) for _ in text]
        actual = "".join(output)
        alignment = jiwer.process_characters("".join(source), actual)
        positions = {}
        for op in alignment.alignments[0]:
            if op.type == "equal":
                for j in range(op.ref_end_idx-op.ref_start_idx):
                    positions[op.ref_start_idx+j] = op.hyp_start_idx+j
        cursor = 0
        for word, text in zip(units, source, strict=True):
            for name, match in occurrences(text):
                start = cursor+match.start()
                count = len(match.group())
                offset = positions.get(start)
                status = "unmatched"
                if offset is not None and all(positions.get(start+j) == offset+j for j in range(count)):
                    idx = set(owners[offset:offset+count])
                    timed = all(any(word["start"] < b/RATE and word["end"] > a/RATE
                                    for a, b in pieces[i]["spans"]) for i in idx)
                    status = "timed" if timed else "outside"
                yield dict(speaker=speaker, start=word["start"], end=word["end"],
                           category=name, phrase=match.group(), offset=start, status=status)
            cursor += len(text)


def evaluate(cache, folder, predictions, key):
    meta = assemble(folder)
    ref = reference(cache, key)
    if meta["source"] != ref["source_audio_sha256"] or meta["samples"] != round(ref["duration"]*RATE):
        raise ValueError("Wrong source")
    path = predictions/(folder.name+".jsonl")
    rows = list(map(json.loads, path.read_text().splitlines()))
    two = meta["directions"] == 2
    result, _ = combine(meta, rows, digest(folder/"decode.jsonl"),
                        context_ms=(160, 160) if two else (80, 240), pause_ms=None if two else 960)
    mapping = joint(ref, result["groups"])["mapping"]
    items = list(phrases(ref["words"], result["groups"], mapping))
    counts = {name: Counter(t["status"] for t in items if t["category"] == name) for name in PATTERNS}
    return dict(id=key, alignment=digest(path), counts=counts, items=items)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "room", "predictions"):
        parser.add_argument(name, type=Path)
    parser.add_argument("keys", nargs="+")
    parser.add_argument("--suffix", default="")
    args = parser.parse_args()
    for key in args.keys:
        print(json.dumps(evaluate(args.cache, args.room/(key+args.suffix), args.predictions, key),
                         ensure_ascii=False), flush=True)
