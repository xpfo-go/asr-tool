"""Compare delivered text with frozen ASR finals, using development references only."""

import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import subprocess

from lab.benchmarks.live_evaluate import percentile
from lab.datasets.catalog import workspace
from lab.experiments.dictation.endpoint_ablation import verified_replays
from lab.metrics.metrics import error_counts


def summarize(paths, root):
    totals = {k: Counter() for k in ("raw", "builtin", "delivered")}
    outcomes, changes, latencies = Counter(), Counter(), []
    for path in paths:
        reference = json.loads((root / "cases" / path.stem / "reference.json").read_text())
        if reference["split"] != "dev" or reference["id"] != path.stem:
            raise ValueError("Expected matching development case")
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        if not rows or len({row["id"] for row in rows}) != len(rows):
            raise ValueError("Missing or repeated utterances")
        rows.sort(key=lambda row: row["id"])
        raw_errors = None
        for key, counts in totals.items():
            result = error_counts(reference["text"], " ".join(row[key] for row in rows), True)
            counts.update({k: v for k, v in result.items() if k != "error_rate"})
            if key == "raw":
                raw_errors = result["errors"]
            if key == "delivered":
                delta = result["errors"] - raw_errors
                changes["worse" if delta > 0 else "better" if delta < 0 else "equal"] += 1
        for row in rows:
            status, seconds = row["status"], row["seconds"]
            if status not in {"off", "changed", "unchanged", "rejected", "timeout", "failed"}:
                raise ValueError("Unknown correction status")
            if (status == "changed") != (row["builtin"] != row["delivered"]):
                raise ValueError("Delivered text does not match the reported correction outcome")
            if not math.isfinite(seconds) or seconds < 0:
                raise ValueError("Invalid correction latency")
            outcomes[status] += 1
            if status != "off":
                latencies.append(seconds)
    return dict(totals, outcomes=outcomes, vs_raw=changes,
                p50=percentile(latencies, .5), p95=percentile(latencies, .95))


def verified_inputs(folders, root):
    expected = {}
    settings = None
    for folder in folders:
        manifest = json.loads((folder / "manifest.json").read_text())
        if (manifest["stream"] != "x-asr" or manifest["review"] != "none" or manifest["prompt"]
                or not manifest["network_denied"] or not manifest["references"]):
            raise ValueError("Expected offline X-ASR development replays without review or prompt")
        current = {k: v for k, v in manifest.items() if k != "references"}
        if settings is not None and current != settings:
            raise ValueError("Replays must use the same model, binary and settings")
        settings = current
        for row, _, events in verified_replays(folder, manifest, root / "cases"):
            name = row["id"] + ".jsonl"
            if name in expected or events[0]["type"] != "run_start" or events[-1]["type"] != "run_end":
                raise ValueError("Duplicate or incomplete replay")
            expected[name] = [e for e in events if e["type"] == "final" and e["text"].strip()]
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    parser.add_argument("--events", type=Path, nargs="+", required=True)
    parser.add_argument("--replay", type=Path, help="Run the compiled Swift client into one new report directory")
    args = parser.parse_args()
    root = workspace()
    expected = verified_inputs(args.events, root)
    if args.replay:
        if len(args.reports) != 1 or not os.getenv("ASR_LOCAL_CORRECTION_ENGINE"):
            parser.error("Select ASR_LOCAL_CORRECTION_ENGINE and one new output directory")
        target = args.reports[0]
        target.mkdir(parents=True, mode=0o700)
        for name, finals in expected.items():
            data = "".join(json.dumps(event) + "\n" for event in finals)
            with (target / name).open("x") as output:
                subprocess.run([args.replay.resolve()], input=data, text=True, stdout=output, check=True,
                               timeout=30 + 5 * len(finals))
    for report in args.reports:
        paths = [report / name for name in expected]
        engines = set()
        for path in paths:
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            inputs = [(e["utterance_id"], e["text"].strip()) for e in expected[path.name]]
            if [(r["id"], r["raw"]) for r in rows] != inputs:
                raise ValueError(f"ASR input differs for {path.name}")
            engines.update((r.get("engine"), r.get("model")) for r in rows)
        if len(engines) != 1:
            raise ValueError("Mixed correction engines or models")
        engine, model = engines.pop()
        print(report.name, json.dumps(dict(summarize(paths, root), engine=engine, model=model), sort_keys=True))


if __name__ == "__main__":
    main()
