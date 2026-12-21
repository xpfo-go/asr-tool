"""Find negation cue disagreements between two raw ASR outputs. No references or edits."""

import argparse
import json
from pathlib import Path
import re
import unicodedata

from rapidfuzz.distance import Levenshtein

from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID
from lab.experiments.recognition.office_review import hint, segment_intervals
from lab.experiments.meetings.overlap_errors import check_coverage
from lab.validation.provenance import sha256


TOKEN = re.compile(r"[a-z]+(?:'[a-z]+)?|[0-9]+|[\u3400-\u9fff]")
NEG = {"no", "not", "never", "without", "cannot", "neither", "nor", "none", "nothing",
       "nobody", "nowhere", "不", "没", "沒", "未", "无", "無", "勿", "别", "別", "非", "否"}


def tokens(text):
    return TOKEN.findall(unicodedata.normalize("NFKC", text).lower().replace("’", "'"))


def cues(words):
    return [w for w in words if w in NEG or w.endswith("n't")]


def differences(whisper, qwen):
    for kind, a, b, x, y in Levenshtein.opcodes(whisper, qwen):
        if kind == "equal":
            continue
        left, right = cues(whisper[a:b]), cues(qwen[x:y])
        if len(left) == len(right):
            continue
        yield dict(whisper_span=[a, b], qwen_span=[x, y], whisper_cues=left, qwen_cues=right,
                   whisper_context=whisper[max(0, a-6):b+6], qwen_context=qwen[max(0, x-6):y+6])


def review(w, q):
    if (w["model"] != "ggml-large-v3-turbo-q8_0" or q["model"] != LARGE_ID
            or abs(w["duration"] - q["duration"]) > .05):
        raise ValueError("Incompatible output pair")
    check_coverage(q["windows"], round(q["duration"]*16000))
    intervals = segment_intervals(w)
    times = [interval for word, interval in zip(w["text"].split(), intervals, strict=True)
             for _ in tokens(word)]
    one = tokens(w["text"])
    two = tokens(" ".join(i["result"]["text"] for i in q["windows"]))
    if len(one) != len(times):
        raise ValueError("Token and playback ranges disagree")
    for row in differences(one, two):
        yield dict(**row, approximate_interval=hint(times, row["whisper_span"], w["duration"]),
                   status="pending")


def load(folder):
    rows = json.loads((folder / "report.json").read_text())
    manifest = folder / "manifest.json"
    expected = json.loads(manifest.read_text())["references"]
    if not expected or len(rows) != len(expected) or {r["id"] for r in rows} != set(expected):
        raise ValueError("Incomplete run")
    results = {}
    for row in rows:
        key = row["id"]
        path = folder / (key+".json")
        if (not re.fullmatch(r"[a-zA-Z0-9_-]+-dev", key) or row["split"] != "dev"
                or not row["network_denied"] or row["speaker_scoring_applicable"]
                or row["manifest_sha256"] != sha256(manifest) or row["output_sha256"] != sha256(path)
                or row["reference_sha256"] != expected[key]):
            raise ValueError("Unverified ASR output")
        results[key] = (row["audio_sha256"], row["output_sha256"], json.loads(path.read_text()))
    return results


def run(whisper, qwen):
    left, right = load(whisper), load(qwen)
    if set(left) != set(right):
        raise ValueError("Different recordings")
    for key, (audio, whash, w) in left.items():
        other, qhash, q = right[key]
        if audio != other:
            raise ValueError("Different waveform")
        yield dict(id=key, audio_sha256=audio, whisper_sha256=whash, qwen_sha256=qhash,
                   seconds=q["duration"], items=list(review(w, q)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("whisper", type=Path)
    parser.add_argument("qwen", type=Path)
    args = parser.parse_args()
    print(json.dumps(list(run(args.whisper, args.qwen)), ensure_ascii=False, indent=2))
