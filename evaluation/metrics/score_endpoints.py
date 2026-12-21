"""Compare offline endpoint re-decodes using verified dev audio and event logs."""

import argparse
import json
from pathlib import Path

from evaluation.benchmarks.live_evaluate import percentile
from evaluation.metrics.metrics import error_counts, english_word_counts
from evaluation.validation.provenance import sha256
from evaluation.metrics.score_prefix import CACHE, score_file


def score(logs, rows):
    files = {p.stem: p for p in logs.glob("ascend-*-mixed-dev.jsonl")}
    if not rows or set(files) != {r["id"] for r in rows} or len(files) != len(rows):
        raise ValueError("Incomplete or duplicate endpoint replays")
    if len({(r["model"], r["language"]) for r in rows}) != 1:
        raise ValueError("Mixed models or languages")
    result = []
    elapsed = []
    for row in rows:
        path = files[row["id"]]
        baseline = score_file(path)
        if sha256(path) != row["source_sha256"] or baseline["audio_sha256"] != row["audio_sha256"]:
            raise ValueError("Endpoint inputs changed")
        reference = json.loads((CACHE / "cases" / path.stem / "reference.json").read_text())
        records = [json.loads(line) for line in path.read_text().splitlines()]
        expected = [(e["start"], e["end"]) for e in records if e["type"] == "final"]
        if expected != [(c["start"], c["end"]) for c in row["clips"]]:
            raise ValueError("Different endpoint ranges")
        text = " ".join(c["text"] for c in row["clips"])
        elapsed.extend(c["elapsed_seconds"] for c in row["clips"])
        result.append(dict(id=path.stem, cer=error_counts(reference["text"], text, True),
                           english=english_word_counts(reference["text"], text)))
    return dict(model=rows[0]["model"], language=rows[0]["language"], clips=len(elapsed),
                compute_p95=percentile(elapsed, .95), compute_max=max(elapsed, default=None),
                results=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(score(args.logs, [json.loads(line) for line in args.output.read_text().splitlines()]), indent=2))
