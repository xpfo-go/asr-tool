"""Offline experiment: recover English boundaries without changing recognized letters."""

import argparse
import difflib
import json
from pathlib import Path
import re

from evaluation.benchmarks.candidates import native_hypothesis
from evaluation.metrics.metrics import english_word_counts, error_counts
from evaluation.validation.provenance import sha256, validate_case
from evaluation.metrics.quality import compare


def restore_spacing(text, evidence):
    """Transfer only boundaries whose adjacent letters align with the second decode."""
    runs = list(re.finditer(r"(?<![A-Za-z0-9_])[A-Za-z]{20,}(?![A-Za-z0-9_])", text))
    if not runs:
        return text
    # Restrict evidence to English word boundaries, excluding punctuation and IDs.
    eligible = {i for run in runs for i in range(run.start() + 1, run.end())}
    positions = [i for i, c in enumerate(text) if c.isascii() and c.isalpha()]
    source = "".join(text[i] for i in positions).lower()
    target = ""
    boundaries = set()
    previous = None
    for match in re.finditer("[A-Za-z]+", evidence):
        if previous is not None and evidence[previous:match.start()].isspace():
            boundaries.add(len(target))
        previous = match.end()
        target += match.group().lower()
    alignment = difflib.SequenceMatcher(None, source, target, autojunk=False)
    if alignment.ratio() < .7:
        return text
    inserts = set()
    for i, j, length in alignment.get_matching_blocks():
        for offset in range(2, length - 1):
            if j + offset in boundaries and positions[i + offset] in eligible:
                inserts.add(positions[i + offset])
    return "".join((" " if i in inserts else "") + c for i, c in enumerate(text))


def experiment(primary, verifier, cases, output=None):
    left, right = [json.loads((folder / "report.json").read_text()) for folder in (primary, verifier)]
    compare(left, right)
    by_id = {r["id"]: r for r in right}
    if output is not None:
        output.mkdir()
    for row in left:
        key = row["id"]
        if Path(key).name != key or key in (".", "..") or row["split"] != "dev":
            raise ValueError("Use development recordings only")
        inputs = []
        for directory, report in ((primary, row), (verifier, by_id[key])):
            path = directory / (key + ".json")
            if sha256(path) != report["output_sha256"]:
                raise ValueError("Candidate output changed")
            inputs.append(json.loads(path.read_text()))
        raw, second = inputs
        first = native_hypothesis(raw, "firered-aed")
        parts = []
        for segment in first["segments"]:
            evidence = " ".join(s["text"] for s in second["segments"]
                                if s["start"] >= segment["start"] and s["end"] <= segment["end"])
            parts.append(restore_spacing(segment["text"], evidence))
        revised = "".join(parts)
        # Reference stays outside the selection path.
        case = cases / key
        reference = json.loads((case / "reference.json").read_text())
        validate_case(case, reference, row["reference_sha256"])
        before, after = [english_word_counts(reference["text"], t) for t in (first["text"], revised)]
        if (before["errors"] != row["english_word_errors"] or
                error_counts(reference["text"], revised, characters=True)["errors"] != row["character_errors"]):
            raise ValueError("Scoring version changed")
        if output is not None:
            draft = {"id": key, "audio_sha256": row["audio_sha256"], "text": revised,
                     "primary_sha256": row["output_sha256"], "verifier_sha256": by_id[key]["output_sha256"],
                     "segments": [dict(s, text=t, original_text=s["text"])
                                  for s, t in zip(first["segments"], parts)]}
            (output / (key + ".json")).write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n")
        changed = sum(p != s["text"] for p, s in zip(parts, first["segments"]))
        print(json.dumps({"id": key, "changed_windows": changed,
                          "english_errors_before": before["errors"], "english_errors_after": after["errors"],
                          "reference_words": after["length"],
                          "character_errors": row["character_errors"]}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firered", type=Path)
    parser.add_argument("whisper", type=Path)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--output", type=Path, help="New directory for experimental drafts")
    args = parser.parse_args()
    experiment(args.firered, args.whisper, args.cases, args.output)
