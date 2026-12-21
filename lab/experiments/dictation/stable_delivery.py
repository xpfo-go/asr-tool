"""Evaluate causal prefix delivery against immutable development replay logs."""

import argparse
from collections import Counter
import json
from os.path import commonprefix
from pathlib import Path
import re

import jiwer

from lab.experiments.dictation.endpoint_ablation import verified_replays
from lab.metrics.metrics import normalize
from lab.metrics.score_prefix import revisions
from lab.validation.provenance import sha256

POLICIES = ("endpoint", "sentence", "clause", "agreement", "immediate")


def compact(value):
    return normalize(value).replace(" ", "")


def propose(previous, current, policy):
    """Use only the current and preceding preview. Never consult the final."""
    if policy == "endpoint":
        return ""
    if policy == "immediate":
        return current
    if policy == "agreement":
        return commonprefix([previous, current])
    if policy not in ("sentence", "clause"):
        raise ValueError("Unknown prefix policy")
    # A trailing dot or comma can be the start of a decimal or thousands group.
    pattern = r"[。！？!?]|(?<![0-9])[.](?=\s)"
    if policy == "clause":
        pattern += r"|[，、；;]|(?<![0-9]),(?=\s)"
    end = max((match.end() for match in re.finditer(pattern, current)), default=0)
    return current[:end]


def delivery(records, policy, paced):
    """Return delivery times in transcript order, charging conflicts at final."""
    active, completed = {}, {}
    stats = Counter(conflicts=0, early_units=0, early_chars=0, released=0)
    for event in records:
        if event["type"] not in ("provisional", "revision", "final"):
            continue
        key = event["utterance_id"]
        if key in completed:
            raise ValueError("Event after final")
        previous, locked, stamps, conflict = active.get(key, ("", "", [], False))
        text = event["text"]
        now = event["emitted_seconds"] if paced else event["received_samples"] / 16000
        conflict |= not text.startswith(locked)
        if event["type"] == "final":
            n = len(compact(text))
            stats["conflicts"] += int(conflict)
            stats["early_units"] += int(bool(stamps))
            if conflict or len(stamps) > n:
                stamps = []
            stats["early_chars"] += sum(t < now for t in stamps)
            completed[key] = event, stamps + [now] * (n - len(stamps))
            active.pop(key, None)
            continue
        if event["type"] == "provisional" and event.get("reason") != "endpoint" and not conflict:
            proposal = propose(previous, text, policy)
            if len(proposal) > len(locked) and proposal.startswith(locked):
                stamps.extend([now] * (len(compact(proposal)) - len(stamps)))
                locked = proposal
                stats["released"] += 1
        active[key] = text, locked, stamps, conflict
    if active or sorted(completed) != list(range(1, len(completed) + 1)):
        raise ValueError("Missing final")
    finals, times = [], []
    for key in sorted(completed):
        event, stamps = completed[key]
        finals.append(event)
        times.extend(stamps)
    return finals, times, stats


def alignment(units, finals):
    """Index exact character matches with overlapping source and ASR intervals."""
    source = [compact(u["text"]) for u in units]
    target = [compact(e["text"]) for e in finals]
    owners = [i for i, part in enumerate(source) for _ in part]
    events = [e for e, part in zip(finals, target) for _ in part]
    mapping = [None] * len(owners)
    for op in jiwer.process_characters("".join(source), "".join(target)).alignments[0]:
        if op.type != "equal":
            continue
        for pos in range(op.ref_start_idx, op.ref_end_idx):
            j = op.hyp_start_idx + pos - op.ref_start_idx
            unit, event = units[owners[pos]], events[j]
            if unit["start"] < event["end"] and unit["end"] > event["start"]:
                mapping[pos] = j
    offset = 0
    for unit, piece in zip(units, source):
        yield unit, mapping[offset:offset + len(piece)]
        offset += len(piece)


def score(units, mapping, times):
    # Missing, pre-onset and incorrect characters cannot earn deadline credit.
    stats = Counter(reference=0, matched_2s=0, opening_eligible=0, opening_1s=0,
                    units=len(units), exact_unit_2s=0)
    for unit, match in mapping:
        stats["reference"] += len(match)
        def timely(j, deadline):
            return j is not None and unit["start"] <= times[j] <= deadline
        deadline = unit["end"] + 2
        stats["matched_2s"] += sum(timely(j, deadline) for j in match)
        if len(match) >= 2:
            stats["opening_eligible"] += 1
            if all(timely(j, unit["start"] + 1) for j in match[:2]) and match[1] == match[0] + 1:
                stats["opening_1s"] += 1
        if match and all(timely(j, deadline) for j in match) and match[-1] - match[0] + 1 == len(match):
            stats["exact_unit_2s"] += 1
    return stats


def analyze(folder, cases):
    manifest = json.loads((folder / "manifest.json").read_text())
    if not manifest["network_denied"] or not manifest["references"]:
        raise ValueError("Expected offline development replays")
    paced = manifest["paced"]
    totals = {p: Counter() for p in POLICIES}
    rows = []
    for row, ref, events in verified_replays(folder, manifest, cases):
        if ref.get("text_timing") != "utterance" or not ref.get("words"):
            raise ValueError("Requires utterance references")
        if paced and (row["resources"]["timing_consistent"] is not True or
                      row["elapsed_seconds"] > row["resources"]["elapsed_seconds"] + 1):
            raise ValueError("Inconsistent clocks")
        units = ref["words"]
        finals, _, _ = delivery(events, "endpoint", paced)
        mapping = list(alignment(units, finals))
        measures = {}
        for policy in POLICIES:
            _, times, stats = delivery(events, policy, paced)
            stats.update(score(units, mapping, times))
            if stats["reference"] != row["final_cer"]["length"]:
                raise ValueError("Reference length mismatch")
            totals[policy].update(stats)
            measures[policy] = stats
        rows.append(dict(id=row["id"], output=row["output_sha256"], policies=measures,
                         chars=row["final_cer"]["length"], errors=row["final_cer"]["errors"],
                         first_p95=row["utterance_onset_to_text_p95_seconds"],
                         final_p95=row["utterance_end_to_final_p95_seconds"],
                         timely_final=row["ends_with_final_within_2s_fraction"],
                         withdrawn=revisions(events)["withdrawn"], drain=row["drain_seconds"],
                         rss_mib=round(row["resources"]["peak_sampled_tree_rss_bytes"] / 2**20, 1)))
    return dict(clock="wall" if paced else "input", model=manifest["stream"], review=manifest["review"],
                continuous=manifest["continuous"], endpoint_ms=manifest["endpoint_ms"],
                manifest=sha256(folder / "manifest.json"), scorer=sha256(Path(__file__)),
                recordings=rows, totals=totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("cases", type=Path)
    print(json.dumps(analyze(**vars(parser.parse_args())), indent=2))
