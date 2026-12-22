"""Offline screen for loss of an entire writing system in bilingual ASR."""

import argparse
import json
from pathlib import Path
import re
import sys

from lab.metrics.metrics import english_word_counts, error_counts
from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID, Q8_ID
from lab.validation.provenance import sha256, validate_case
from lab.metrics.quality import compare


sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src/adapters/recognition/qwen"))
try:
    from mixed_qwen import choose, review
finally:
    sys.path.pop(0)


__all__ = ["LARGE_ID", "Q8_ID", "choose", "load_run", "review", "run", "select"]


def select(primary, alternate):
    if (primary["model"], alternate["model"]) != (LARGE_ID, Q8_ID):
        raise ValueError("Unexpected decoder pair")
    changes, parts = [], []
    for a, b in zip(primary["windows"], alternate["windows"], strict=True):
        if any(a[k] != b[k] for k in ("start", "end", "samples")):
            raise ValueError("Window mismatch")
        text, reason = choose(a["result"]["text"], b["result"]["text"])
        if reason:
            changes.append(dict(start=a["start"], end=a["end"], reason=reason))
        parts.append(text)
    return " ".join(parts), changes


def load_run(folder):
    manifest = folder / "manifest.json"
    rows = json.loads((folder / "report.json").read_text())
    identity = json.loads(manifest.read_text())
    if not identity["network_denied"] or set(identity["references"]) != {r["id"] for r in rows}:
        raise ValueError("Require complete network-denied run")
    if any(r["manifest_sha256"] != sha256(manifest) for r in rows):
        raise ValueError("Manifest mismatch")
    return rows


def run(primary, alternate, cases):
    a, b = load_run(primary), load_run(alternate)
    compare(a, b)
    backup = {r["id"]: r for r in b}
    records = []
    for row in a:
        key = row["id"]
        if not re.fullmatch("ascend-[A-Za-z0-9-]+", key):
            raise ValueError("Expected ASCEND samples")
        inputs = []
        for folder, info in ((primary, row), (alternate, backup[key])):
            path = folder / (key + ".json")
            if sha256(path) != info["output_sha256"]:
                raise ValueError("Changed transcript")
            inputs.append(json.loads(path.read_text()))
        text, changes = select(*inputs)
        case = cases / key
        reference = json.loads((case / "reference.json").read_text())
        validate_case(case, reference, row["reference_sha256"])
        records.append(dict(id=key, changes=changes, cer=error_counts(reference["text"], text, True),
                            english=english_word_counts(reference["text"], text)))
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("primary", "alternate", "cases"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.primary, args.alternate, args.cases), indent=2))
