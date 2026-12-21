"""Report source and turn-level diagnostics from completed streaming replays."""

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

import jiwer

from lab.benchmarks.live_evaluate import percentile
from lab.experiments.dictation.endpoint_ablation import verified_replays
from lab.experiments.dictation.stable_delivery import POLICIES, alignment, compact, delivery
from lab.validation.provenance import sha256

# Source-side deletion/substitution screens only, independent of insertions.
MARKERS = {"number": r"[零〇一二三四五六七八九十百千万亿两0-9]+",
           "negation": r"没有|不能|不|没|无|未|否|别",
           "latin": r"[a-z]+"}


def source_names(ref):
    sources = ref.get("sources") or [{"id": ref["id"], "start_sample": 0}]
    starts = [s["start_sample"] for s in sources]
    if (starts[0] != 0 or starts != sorted(set(starts)) or
            starts[-1] >= round(ref["duration"] * 16000) or
            len({s["id"] for s in sources}) != len(sources)):
        raise ValueError("Invalid source offsets or duplicate source")
    for unit in ref["words"]:
        pos = bisect_right(starts, round(unit["start"] * 16000)) - 1
        if pos < 0 or (pos + 1 < len(starts) and round(unit["end"] * 16000) > starts[pos + 1]):
            raise ValueError("Reference crosses a source boundary")
        yield sources[pos]["id"]


def turn(unit, following):
    if following is None:
        return "last"
    if following["start"] < unit["end"]:
        return "overlap"
    if not unit.get("speaker") or not following.get("speaker"):
        return "unknown"
    return "same" if unit["speaker"] == following["speaker"] else "switch"


def errors_by_unit(units, finals):
    """Anchor an insertion to the following reference character, or the last."""
    pieces = [compact(u["text"]) for u in units]
    owners = [i for i, piece in enumerate(pieces) for _ in piece]
    if not owners:
        raise ValueError("Empty reference")
    source = "".join(pieces)
    target = "".join(compact(e["text"]) for e in finals)
    errors = [Counter(chars=len(piece)) for piece in pieces]
    wrong = set()
    for op in jiwer.process_characters(source, target).alignments[0]:
        if op.type == "insert":
            owner = owners[min(op.ref_start_idx, len(owners) - 1)]
            errors[owner]["insert"] += op.hyp_end_idx - op.hyp_start_idx
        elif op.type != "equal":
            for i in range(op.ref_start_idx, op.ref_end_idx):
                errors[owners[i]][op.type] += 1
                wrong.add(i)
    offset = 0
    for unit, piece, counts in zip(units, pieces, errors, strict=True):
        sound = unit["text"].strip() in {"[LAUGHTER]", "[SONANT]"}
        counts["sound_labels"] = int(sound)
        for name, pattern in MARKERS.items():
            for match in re.finditer(pattern, piece):
                counts[name] += len(match[0])
                counts[name + "_wrong"] += sum(offset + j in wrong for j in range(*match.span()))
        offset += len(piece)
        counts["errors"] = counts["insert"] + counts["substitute"] + counts["delete"]
        counts["fully_deleted"] = int(len(piece) >= 3 and counts["delete"] == len(piece))
        counts["sound_labels_deleted"] = int(sound and counts["fully_deleted"])
    return errors


def distribution(delays, threshold):
    observed = [x for x in delays if x is not None]
    return dict(total=len(delays), missing=len(delays) - len(observed),
                timely=sum(x <= threshold for x in observed),
                p50=percentile(observed, .50), p95=percentile(observed, .95),
                maximum=max(observed, default=None))


def complete_units(units, events, *, paced):
    """Pair policies on the same final transcript, charging boundary insertions."""
    finals, _, _ = delivery(events, "endpoint", paced)
    times = {p: delivery(events, p, paced)[1] for p in POLICIES}
    totals = Counter(units=len(units), empty=0, text_errors=0, outside_interval=0,
                     clean=0, gained=0, lost=0)
    timely = Counter(dict.fromkeys(POLICIES, 0))
    for (_, match), counts, unit in zip(alignment(units, finals), errors_by_unit(units, finals),
                                        units, strict=True):
        if not match:
            totals["empty"] += 1
        elif counts["errors"]:
            totals["text_errors"] += 1
        elif None in match or match[-1] - match[0] + 1 != len(match):
            totals["outside_interval"] += 1
        else:
            totals["clean"] += 1
            passed = {p for p, stamps in times.items()
                      if all(unit["start"] <= stamps[j] <= unit["end"] + 2 for j in match)}
            timely.update(passed)
            totals["gained"] += int("immediate" in passed and "endpoint" not in passed)
            totals["lost"] += int("endpoint" in passed and "immediate" not in passed)
    return dict(counts=totals, timely=timely)


def sections(ref, events, *, paced=True):
    """For unpaced audio measure input to endpoint, never wall time to final."""
    units = ref["words"]
    names = list(source_names(ref))
    finals = sorted((e for e in events if e["type"] == "final"), key=lambda e: e["utterance_id"])
    if [e["utterance_id"] for e in finals] != list(range(1, len(finals) + 1)):
        raise ValueError("Missing or repeated final ID")
    previous = {}
    previews = []
    cuts = {}
    for event in events:
        if event["type"] == "provisional":
            key = event["utterance_id"]
            if not paced and event.get("reason") == "endpoint":
                cuts[key] = event["received_samples"] / 16000
            if event["text"] and previous.get(key) != event["text"]:
                at = event["emitted_seconds"] if paced else event["received_samples"] / 16000
                previews.append((event["end"], at))
            previous[key] = event["text"]
    groups = defaultdict(list)
    for i, (unit, counts) in enumerate(zip(units, errors_by_unit(units, finals), strict=True)):
        following = units[i+1] if i+1 < len(units) and names[i+1] == names[i] else None
        first = next((at - unit["start"] for end, at in previews
                      if unit["start"] < end <= unit["end"]), None)
        covering = [e for e in finals if e["start"] < unit["end"] and unit["start"] < e["end"]]
        last = None
        if any(e["text"].strip() for e in covering):
            at = max(e["emitted_seconds"] if paced else cuts[e["utterance_id"]] for e in covering)
            last = max(0, at - unit["end"])
        relation = turn(unit, following)
        size = counts["chars"]
        band = "empty" if not size else "1-4" if size <= 4 else "5-12" if size <= 12 else "13+"
        for group in ("all", "source/" + names[i], "turn/" + relation,
                      f"source/{names[i]}/turn/{relation}", f"length/{band}/turn/{relation}",
                      "minute/" + str(int(unit["start"] // 900) * 15)):
            groups[group].append((counts, first, last))
    result = {}
    for group, items in groups.items():
        total = Counter()
        for counts, _, _ in items:
            total.update(counts)
        result[group] = dict(counts=total, first=distribution([x[1] for x in items], 1))
        result[group]["final" if paced else "cut"] = distribution([x[2] for x in items], 2)
    return result


def deadline_stages(units, events):
    """Count the first stage past the deadline, using paced replay clocks."""
    cuts = {e["utterance_id"]: e for e in events
            if e["type"] == "provisional" and e.get("reason") == "endpoint"}
    finals = [e for e in events if e["type"] == "final"]
    counts = Counter(timely=0, missing=0, boundary=0, input=0, notification=0, publication=0)
    for unit in units:
        covering = [e for e in finals if e["start"] < unit["end"] and e["end"] > unit["start"]]
        if not any(e["text"].strip() for e in covering):
            counts["missing"] += 1
            continue
        deadline = unit["end"] + 2
        endpoints = [cuts[e["utterance_id"]] for e in covering]
        if max(e["emitted_seconds"] for e in covering) <= deadline:
            counts["timely"] += 1
        elif max(e["end"] for e in endpoints) > deadline:
            counts["boundary"] += 1
        elif max(e["received_samples"] for e in endpoints) / 16000 > deadline:
            counts["input"] += 1
        elif max(e["emitted_seconds"] for e in endpoints) > deadline:
            counts["notification"] += 1
        else:
            counts["publication"] += 1
    return counts


def analyze(folder, cases):
    manifest = json.loads((folder / "manifest.json").read_text())
    paced = manifest["paced"]
    if not manifest["network_denied"] or not manifest["references"] or (not paced and manifest["review"] != "none"):
        raise ValueError("Expected offline replays, unpaced requires direct decoding")
    reports = {}
    for row, ref, events in verified_replays(folder, manifest, cases):
        if (not ref.get("words") or ref.get("text_timing") != "utterance"
                or paced and (row["resources"]["timing_consistent"] is not True
                              or row["elapsed_seconds"] > row["resources"]["elapsed_seconds"] + 1)):
            raise ValueError("Missing utterance timings or inconsistent clocks")
        groups = sections(ref, events, paced=paced)
        total = groups["all"]
        last = total["final" if paced else "cut"]
        if (paced and total["first"]["p95"] != row["utterance_onset_to_text_p95_seconds"]
                or last["p95"] != row["utterance_end_to_final_p95_seconds" if paced else "input_wait_p95_seconds"]
                or not paced and last["timely"] != row["cuts_within_2s"]
                or paced and last["timely"] / last["total"] != row["ends_with_final_within_2s_fraction"]
                or total["first"]["missing"] != row["onsets_without_output"]
                or last["missing"] != row["ends_without_text"]
                or total["counts"]["chars"] != row["final_cer"]["length"]
                or total["counts"]["errors"] != row["final_cer"]["errors"]):
            raise ValueError("Section totals disagree with the overall replay")
        stages = deadline_stages(ref["words"], events) if paced else None
        if paced and (stages["timely"] != last["timely"] or stages["missing"] != last["missing"]
                      or stages["boundary"] != row["ends_late_by_cut"]
                      or stages["input"] + stages["notification"] + stages["publication"]
                      != row["ends_late_after_cut"]):
            raise ValueError("Deadline stages disagree with the overall replay")
        reports[row["id"]] = dict(groups=groups, output=row["output_sha256"], deadline_stages=stages,
                                  complete=complete_units(ref["words"], events, paced=paced),
                                  drain=row["drain_seconds"], finals=row["utterances"])
    return dict(clock="wall" if paced else "input", reports=reports,
                scorer=sha256(Path(__file__)), manifest=sha256(folder / "manifest.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("cases", type=Path)
    print(json.dumps(analyze(**vars(parser.parse_args())), indent=2))
