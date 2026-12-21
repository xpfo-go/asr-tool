"""Paired mono replay diagnostics with unchanged references and per-source reporting."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from evaluation.benchmarks.evaluate import row_checksum
from research.recognition.mlx_qwen_candidate import LARGE_ID
from evaluation.validation.mono_audit import audit, export, freeze, inventory, read, verified, write
from research.meetings.mono_sensitivity import marker_counts
from evaluation.validation.number_audit import inspect_numbers
from research.meetings.overlap_errors import check_coverage
from evaluation.validation.provenance import sha256
from evaluation.metrics.quality import compare
from evaluation.benchmarks.speechio_replay import SEED, SHA

# Broad source-side screens. A marker can be part of a word or a name.
MARKERS = {
    "negation": r"没有|不能|不|没|无|未|否|别",
    "number": r"[零〇一二三四五六七八九十百千万亿两0-9]+",
    "filler": r"[啊呃嗯]",
    "latin": r"[A-Za-z]+",
}


def summarize(folder, refs, aligned):
    sources = defaultdict(Counter)
    markers = defaultdict(Counter)
    resource = Counter()
    digit_forms = {}
    for row in read(folder / "report.json"):
        key = row["id"]
        if row["row_sha256"] != row_checksum(row) or row["log_sha256"] != sha256(folder / (key + ".log")):
            raise ValueError("Unverified row or log")
        ref, units = refs[key], aligned[key]
        stats = sources[ref["recording"]]
        stats.update({k: sum(u[k] for u in units) for k in ("length", "errors", "insert", "delete", "substitute")})
        stats["perfect"] += sum(not u["errors"] for u in units)
        stats["units"] += len(units)
        output = read(folder / (key + ".json"))
        # Reverse screen: denominator is integer spans emitted by this decoder.
        # Keep punctuation and signs. Never translate this into a corrected CER.
        digit_forms[key] = inspect_numbers(output["text"], ref["text"])
        if "windows" in output:
            check_coverage(output["windows"], round(ref["duration"]*16000))
            for w in output["windows"][:-1]:
                stats["cuts"] += 1
                stats["inside"] += int(any(u["start"] < w["end"] < u["end"] for u in ref["words"]))
        resource["seconds"] += row["elapsed_seconds"]
        resource["peak_rss"] = max(resource["peak_rss"], row["resources"]["peak_sampled_tree_rss_bytes"])
        text = "".join(u["aligned"] for u in units)
        for kind, pattern in MARKERS.items():
            markers[kind].update(marker_counts(ref["text"], text, pattern))
    combined = Counter()
    for stats in sources.values():
        combined.update(stats)
    return dict(sources=sources, totals=combined, markers=markers, resource=resource,
                output_integer_forms=digit_forms)


def validate_decoder(manifest, base, role):
    request = dict(prompt="", speakers=False)
    if role == "whisper":
        request.update(candidate="whisper", language="auto")
    else:
        request.update(candidate="qwen3-mlx-1.7b-8bit", language="Chinese", window_seconds=60)
        if role == "longest":
            request["longest_pause"] = True
        if (manifest["models"]["model.safetensors"]["sha256"] != LARGE_ID.split("#")[1]
                or manifest != dict(base, requested_settings=request)):
            raise ValueError("Unpaired MLX configurations")
    if manifest["requested_settings"] != request or not manifest["network_denied"]:
        raise ValueError("Unexpected decoder settings")


def diagnose(cache, folder, others, output):
    root = cache / "cases"
    selection = read(cache / "speechio-selection.json")
    draw = freeze(root, folder, selection["seed"], len(selection["random"]))
    if (draw["random"] != selection["random"] or selection["seed"] != SEED
            or len(selection["random"]) != 25 or selection["source_sha256"] != SHA):
        raise ValueError("Pre-inference draw changed")
    refs = inventory(root, folder)
    if any(r["corpus"] != "speechio" or r["source_sha256"] != SHA for r in refs.values()):
        raise ValueError("Expected SpeechIO development replays")
    runs = {}
    base = read(folder / "manifest.json")
    for role, candidate in zip(("fixed", "longest", "whisper"), (folder, *others), strict=True):
        manifest = read(candidate / "manifest.json")
        validate_decoder(manifest, base, role)
        if manifest["references"] != selection["reference_checksums"] or candidate.name in runs:
            raise ValueError("Different source set or duplicate run name")
        compare(read(folder / "report.json"), read(candidate / "report.json"))
        runs[candidate.name] = summarize(candidate, refs, verified(candidate, refs))
    report = audit(root, folder, draw, 5, others)
    export(root, folder, report, output, None)
    write(output / "summary.json", runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "output", "baseline"):
        parser.add_argument(name, type=Path)
    parser.add_argument("others", type=Path, nargs=2, help="Longest-pause Qwen followed by Whisper")
    args = parser.parse_args()
    diagnose(args.cache, args.baseline, args.others, args.output)
