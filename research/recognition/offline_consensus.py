"""Experimental offline English repair in mixed speech. Keep FireRed timing and originals."""

import argparse
import json
from pathlib import Path
import re

from rapidfuzz.distance import Levenshtein

from evaluation.benchmarks.candidates import native_hypothesis
from evaluation.metrics.metrics import english_word_counts, error_counts
from evaluation.validation.provenance import sha256, validate_case
from evaluation.metrics.quality import compare


# Align only letters. Never write into a number, short acronym or identifier.
RUN = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]{8,}(?![A-Za-z0-9_])")


def letters(text):
    return "".join(re.findall("[A-Za-z]", text)).lower()


def evidence(source, text):
    target = letters(text)
    spaces = set()
    offset = 0
    for match in re.finditer(r"[A-Za-z]+|(?<=[A-Za-z])\s+(?=[A-Za-z])", text):
        if match.group().isspace():
            spaces.add(offset)
        else:
            offset += len(match.group())
    breaks, patches = set(), set()
    for op in Levenshtein.opcodes(source, target):
        if op.tag == "equal":
            for j in range(op.dest_start + 1, op.dest_end):
                if j in spaces:
                    breaks.add(op.src_start + j - op.dest_start)
        else:
            patches.add((op.src_start, op.src_end, target[op.dest_start:op.dest_end]))
    return breaks, patches


def repair(parts, qwen, whisper):
    """Only alter letters when both independent decoders propose the same local edit."""
    source = letters(" ".join(parts))
    q_spaces, q_edits = evidence(source, qwen)
    w_spaces, w_edits = evidence(source, whisper)
    shared = {i: (j, value) for i, j, value in q_edits & w_edits if max(j - i, len(value)) <= 4}
    position = 0

    def replace(match):
        nonlocal position
        word = match.group()
        start = position
        position += len(word)
        if not RUN.match(match.string, match.start()) or not word.isupper():
            return word
        out = []
        i = start
        while i < position:
            if i != start and (i in q_spaces or i in w_spaces):
                out.append(" ")
            if start < i < position - 1 and i in shared:
                j, value = shared[i]
                if j < position:
                    out.append(value.upper())
                    if j > i:
                        i = j
                        continue
            out.append(word[i - start])
            i += 1
        return "".join(out)

    return [re.sub("[A-Za-z]+", replace, part) for part in parts]


def run(folders, cases, output):
    reports = [json.loads((f / "report.json").read_text()) for f in folders]
    for rows in reports[1:]:
        compare(reports[0], rows)
    for folder, report in zip(folders, reports):
        manifest = folder / "manifest.json"
        if sha256(manifest) != report[0]["manifest_sha256"]:
            raise ValueError("Manifest mismatch")
        if set(json.loads(manifest.read_text())["references"]) != {r["id"] for r in report}:
            raise ValueError("Incomplete run")
    by_id = [{r["id"]: r for r in rows} for rows in reports]
    output.mkdir()
    results = []
    for key in by_id[0]:
        if not re.fullmatch(r"ascend-[A-Za-z0-9-]+", key):
            raise ValueError("Expected ASCEND samples")
        raw, fingerprints = [], []
        for directory, rows in zip(folders, by_id):
            file = directory / (key + ".json")
            digest = sha256(file)
            if digest != rows[key]["output_sha256"]:
                raise ValueError("Modified decoder result")
            raw.append(json.loads(file.read_text()))
            fingerprints.append(digest)
        first = native_hypothesis(raw[0], "firered-aed")
        second = native_hypothesis(raw[1], "qwen3-mlx-8bit")
        segments = first["segments"]
        parts = repair([s["text"] for s in segments], second["text"], raw[2]["text"])
        text = "".join(parts)
        draft = {"id": key, "audio_sha256": by_id[0][key]["audio_sha256"],
                 "parents": fingerprints, "text": text,
                 "segments": [dict(s, original_text=s["text"], text=t) for s, t in zip(segments, parts)]}
        case = cases / key
        reference = json.loads((case / "reference.json").read_text())
        validate_case(case, reference, by_id[0][key]["reference_sha256"])
        if reference["audio_sha256"] != draft["audio_sha256"]:
            raise ValueError("Reference audio mismatch")
        (output / (key + ".json")).write_text(json.dumps(draft, ensure_ascii=False, indent=2))
        results.append({"id": key, "cer": error_counts(reference["text"], text, characters=True),
                        "english": english_word_counts(reference["text"], text)})
    (output / "scores.json").write_text(json.dumps(results, indent=2))
    for metric in ("cer", "english"):
        errors = sum(r[metric]["errors"] for r in results)
        length = sum(r[metric]["length"] for r in results)
        print(metric, errors, length, errors / length if length else None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("firered", "qwen", "whisper", "cases", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    run([args.firered, args.qwen, args.whisper], args.cases, args.output)
