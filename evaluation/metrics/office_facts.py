"""Aligned literal fact screens and blind sampling for untimed Earnings-21 references."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import unicodedata

from rapidfuzz.distance import Levenshtein

from evaluation.metrics.metrics import error_counts
from evaluation.validation.mono_audit import read, sample, write
from evaluation.datasets.office_calls import CALLS, REV
from evaluation.validation.provenance import sha256, validate_case

SCALES = {"hundred", "thousand", "million", "billion", "trillion", "millions", "billions"}
UNITS = SCALES | {"dollars", "cents", "percent", "euros", "pounds", "yen"}
NEGATION = {"no", "not", "never", "without", "cannot", "neither", "nor", "none"}


def literal(text):
    """Keep signs, decimal points, grouping, units and currency. Strip sentence punctuation."""
    value = unicodedata.normalize("NFKC", text).casefold().replace("’", "'").replace("−", "-")
    return value.strip('.,!?:;"“”')


def anchors(ref, hyp):
    """One global alignment. Do not borrow identical mentions from another location."""
    links = {}
    for tag, a, b, x, y in Levenshtein.opcodes(ref, hyp):
        if tag == "equal":
            for i in range(a, b):
                links[i] = x + (i-a)
    return links


def mentions(ref):
    tokens = [literal(t) for t in ref["untimed_tokens"]]
    seen = set()
    for e in ref["entities"]:
        a, b = e["begin"], e["end"]
        if not 0 <= a < b <= len(tokens) or e["id"] in seen:
            raise ValueError("Invalid or duplicate entity")
        seen.add(e["id"])
        if e["kind"] in ("MONEY", "PERCENT", "QUANTITY", "CARDINAL"):
            while b < len(tokens) and tokens[b] in UNITS:
                b += 1
        yield dict(e, end=b)
    for i, t in enumerate(tokens):
        if t in NEGATION or t.endswith("n't"):
            yield dict(kind="NEGATION_CUE", id=f"neg-{i}", begin=i, end=i+1)


def screen(ref, text):
    src = [literal(t) for t in ref["untimed_tokens"]]
    raw = text.split()
    dst = [literal(t) for t in raw]
    mapping = anchors(src, dst)
    for item in mentions(ref):
        a, b = item["begin"], item["end"]
        x = mapping.get(a)
        match = x is not None and all(mapping.get(i) == x+i-a for i in range(a, b))
        numeric = item["kind"] in {"MONEY", "PERCENT", "QUANTITY", "CARDINAL"}
        if match and numeric:
            # Adjacent extra scales or detached signs invalidate a literal match.
            y = x + b-a
            if ((y < len(dst) and dst[y] in UNITS) or
                    (x and dst[x-1] in {"-", "+", "$", "£", "€", "minus", "negative", "plus"}
                     and (not a or src[a-1] != dst[x-1]))):
                match = False
        before = next((mapping[j]+1 for j in range(a-1, -1, -1) if j in mapping), 0)
        after = next((mapping[j] for j in range(b, len(src)) if j in mapping), len(dst))
        yield dict(**item, literal_match=match, expected=" ".join(ref["untimed_tokens"][a:b]),
                   aligned_context=" ".join(raw[max(0, before-3):min(after+3, before+24)]),
                   hyp_range=[before, after], status="pending")


def total(rows):
    grouped = defaultdict(Counter)
    for row in rows:
        count = grouped[row["kind"]]
        count["n"] += 1
        count["literal_match"] += int(row["literal_match"])
    return grouped


def inputs(cache):
    frozen = read(cache / "earnings21-selection.json")
    if frozen["revision"] != REV or len(frozen["reference_checksums"]) != len(CALLS):
        raise ValueError("Wrong development selection")
    refs = {}
    for key, checksum in frozen["reference_checksums"].items():
        if not re.fullmatch(r"earnings21-(mono|downmix)-[0-9]+-dev", key):
            raise ValueError("Expected development calls only")
        case = cache / "cases" / key
        ref = read(case / "reference.json")
        validate_case(case, ref, checksum)
        if (ref["split"] != "dev" or ref["corpus"] != "earnings21" or ref["recording"] != key.split("-")[2]
                or ref["recording"] not in CALLS or ref["source_channels"] != CALLS[ref["recording"]][2]
                or (ref["source_channels"] == 1) != ("-mono-" in key)):
            raise ValueError("Unexpected source or channel layout")
        refs[key] = ref
    if {r["recording"] for r in refs.values()} != set(CALLS):
        raise ValueError("Missing call")
    return refs


def draw(cache, seed=20261219, size=25):
    refs = inputs(cache)
    return dict(seed=seed, selection_sha256=sha256(cache / "earnings21-selection.json"),
                ids={k: sample([e["id"] for e in mentions(r)], f"{seed}/{k}", size)
                     for k, r in refs.items()})


def load_run(cache, folder, refs):
    from evaluation.benchmarks.evaluate import row_checksum
    from research.meetings.overlap_errors import check_coverage
    records = read(folder / "report.json")
    manifest = folder / "manifest.json"
    frozen = read(cache / "earnings21-selection.json")["reference_checksums"]
    if (len(records) != len(refs) or {r["id"] for r in records} != set(refs)
            or read(manifest)["references"] != frozen or not read(manifest)["network_denied"]):
        raise ValueError("Missing or unexpected reference or run")
    for row in records:
        key = row["id"]
        ref = refs[key]
        output = folder / (key + ".json")
        if (row["split"] != "dev" or row["speaker_scoring_applicable"] or not row["network_denied"]
                or row["row_sha256"] != row_checksum(row) or row["manifest_sha256"] != sha256(manifest)
                or row["audio_sha256"] != ref["audio_sha256"] or row["reference_sha256"] != frozen[key]
                or row["output_sha256"] != sha256(output) or row["log_sha256"] != sha256(folder / (key + ".log"))):
            raise ValueError("Unverified output")
        raw = read(output)
        if "windows" in raw:
            check_coverage(raw["windows"], round(ref["duration"]*16000))
            text = " ".join(w["result"]["text"] for w in raw["windows"] if w["result"]["text"])
        else:
            text = raw["text"]
        score = error_counts(ref["text"], text)
        if (row["reference_words"], row["word_errors"]) != (score["length"], score["errors"]):
            raise ValueError("Word score changed")
        yield key, text, score


def analyze(cache, folder, roster):
    refs = inputs(cache)
    if roster != draw(cache):
        raise ValueError("Different pre-inference sample")
    results = {}
    groups = defaultdict(list)
    for key, text, score in load_run(cache, folder, refs):
        rows = list(screen(refs[key], text))
        groups[refs[key]["domain"]].extend(rows)
        random_ids = set(roster["ids"][key])
        remaining = defaultdict(list)
        for row in rows:
            if not row["literal_match"] and row["id"] not in random_ids:
                remaining[row["kind"]].append(row["id"])
        chosen = {i for k, ids in sorted(remaining.items())
                  for i in sample(ids, f'{roster["seed"]}/{key}/{k}', 2)}
        for row in rows:
            row["review_group"] = ("random" if row["id"] in random_ids else
                                   "stratified" if row["id"] in chosen else None)
        results[key] = dict(score=score, totals=total(rows), rows=rows,
                            remaining={k: len(ids) for k, ids in remaining.items()})
    return dict(by_domain={k: total(rows) for k, rows in groups.items()}, calls=results,
                manifest_sha256=sha256(folder / "manifest.json"), roster=roster)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("draw", type=Path)
    parser.add_argument("--run", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if bool(args.run) != bool(args.output):
        parser.error("Supply both --run and --output to score")
    if args.run:
        write(args.output, analyze(args.cache, args.run, read(args.draw)))
    else:
        write(args.draw, draw(args.cache))
