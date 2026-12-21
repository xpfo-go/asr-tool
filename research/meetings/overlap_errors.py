"""Diagnose reference-side losses by utterance overlap, without speaker assignment."""

import argparse
from collections import Counter
import json
import re
from pathlib import Path
import wave

import jiwer

from evaluation.metrics.metrics import normalize, covered_seconds
from evaluation.validation.provenance import sha256, validate_case


def overlap_group(word, turns):
    start, end = word["start"], word["end"]
    if end <= start:
        raise ValueError("Invalid reference utterance")
    intervals = ({"start": max(start, t["start"]), "end": min(end, t["end"])}
                 for t in turns if t["speaker"] != word["speaker"]
                 and t["start"] < end and t["end"] > start)
    seconds = covered_seconds(intervals, lambda _: True)
    if not seconds:
        return "none"
    return "majority" if seconds >= (end - start) / 2 else "partial"


def diagnose(reference, text):
    def chars(value):
        return normalize(value).replace(" ", "")

    groups = []
    pieces = []
    spans = []
    for word in reference["words"]:
        piece = chars(word["text"])
        pieces.append(piece)
        group = overlap_group(word, reference["turns"])
        spans.append((len(groups), len(groups) + len(piece), group))
        groups.extend([group] * len(piece))
    source = "".join(pieces)
    if not source or source != chars(reference["text"]):
        raise ValueError("Reference utterances must reconstruct the full transcript")
    alignment = jiwer.process_characters(source, chars(text))
    counts = {key: Counter() for key in sorted(set(groups))}
    deleted = bytearray(len(source))
    for op in alignment.alignments[0]:
        if op.type == "delete":
            deleted[op.ref_start_idx:op.ref_end_idx] = bytes([1]) * (op.ref_end_idx - op.ref_start_idx)
        # Insertions lack a reference character. Keep them separate.
        for key in groups[op.ref_start_idx:op.ref_end_idx]:
            counts[key]["characters"] += 1
            counts[key][op.type] += 1
    # Avoid treating a missed interjection as a lost substantive turn.
    # Length is a diagnostic filter, not an assessment of importance.
    long_units = {key: Counter() for key in counts}
    for start, end, group in spans:
        if end - start >= 6:
            long_units[group]["units"] += 1
            if all(deleted[start:end]):
                long_units[group]["fully_deleted"] += 1
    return {"long_units": long_units, "groups": counts, "insertions": alignment.insertions,
            "errors": alignment.insertions + alignment.substitutions + alignment.deletions}


def repetition_flags(windows):
    """Report exact cycles for review. Genuine repetitions must stay in the ASR score."""
    flags = []
    for window in windows:
        text = normalize(window["result"]["text"]).replace(" ", "")
        for size in range(1, min(64, len(text) // 5) + 1):
            repeats = max(5, (24 + size - 1) // size)
            match = re.search(r"(.{%d})\1{%d,}" % (size, repeats - 1), text)
            if match:
                flags.append(dict(start=window["start"], end=window["end"],
                                  period=size, characters=len(match.group())))
                break
    return flags


def check_coverage(windows, frames):
    cursor = retries = 0
    for w in windows:
        count = w["samples"]
        if (type(count) is not int or count <= 0 or w["start"] != cursor / 16000 or
                w["end"] != (cursor + count) / 16000):
            raise ValueError("Missing or repeated audio samples")
        if not 0 <= w["generation_tokens"] < w["token_budget"]:
            raise ValueError("Unverified model completion")
        cursor += count
        retries += int(w["retried"])
    if cursor != frames or frames <= 0:
        raise ValueError("Missing audio tail")
    return dict(samples=cursor, windows=len(windows), retried_windows=retries)


def run(folder, cases):
    for row in json.loads((folder / "report.json").read_text()):
        key = row["id"]
        if Path(key).name != key or key in ("", ".", "..") or row["split"] != "dev":
            raise ValueError("Expected a development sample")
        path = folder / (key + ".json")
        if sha256(path) != row["output_sha256"]:
            raise ValueError("Output changed")
        case = cases / key
        reference = json.loads((case / "reference.json").read_text())
        validate_case(case, reference, row["reference_sha256"])
        raw = json.loads(path.read_text())
        if reference["audio_sha256"] != row["audio_sha256"] or raw["model"] != row["model"]:
            raise ValueError("Audio or model identity differs from report")
        with wave.open(str(case / "audio.wav"), "rb") as stream:
            if stream.getframerate() != 16000 or stream.getnchannels() != 1:
                raise ValueError("Expected mono 16 kHz source")
            coverage = check_coverage(raw["windows"], stream.getnframes())
        result = diagnose(reference, " ".join(w["result"]["text"] for w in raw["windows"]))
        result["repetition_flags"] = repetition_flags(raw["windows"])
        if result["errors"] != row["character_errors"]:
            raise ValueError("Alignment disagrees with full recording score")
        print(json.dumps({"id": key, "coverage": coverage, **result}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("cases", type=Path)
    args = parser.parse_args()
    run(args.folder, args.cases)
