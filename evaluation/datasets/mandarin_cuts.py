"""Pair FLEURS replays by original clip and measure errors around actual ASR cuts."""

import argparse
from collections import Counter, defaultdict
import json
import re
import unicodedata
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from evaluation.metrics.metrics import normalize
from evaluation.validation.number_audit import audit


def chars(text):
    return normalize(text).replace(" ", "")


def script(char):
    if "a" <= char <= "z":
        return "latin"
    if "0" <= char <= "9":
        return "digits"
    return "other"


def parenthetical_names(text):
    normalized = unicodedata.normalize("NFKC", text)
    return [s.strip() for s in re.findall(r"\(([^()]+)\)", normalized)
            if s.strip() and all(c.isspace() or (c.isalpha() and "LATIN" in unicodedata.name(c, ""))
                                 for c in s)]


def cost_by_clip(ref, windows):
    """Align the whole replay once. Charge boundary insertions to the following clip."""
    units = ref["words"]
    parts = [chars(unit["text"]) for unit in units]
    source = "".join(parts)
    if not all(parts) or not source or source != chars(ref["text"]):
        raise ValueError("Invalid reference clips")
    owners = [i for i, part in enumerate(parts) for _ in part]
    target = chars(" ".join(w["result"]["text"] for w in windows))
    counts = [Counter() for _ in units]
    scripts = [Counter() for _ in units]
    for edit in Levenshtein.editops(source, target):
        owner = owners[min(edit.src_pos, len(owners)-1)]
        counts[owner][edit.tag] += 1
        # Insertions have no reference character. Classify the extra output separately.
        if edit.tag == "insert":
            scripts[owner]["insert_" + script(target[edit.dest_pos])] += 1
        else:
            scripts[owner][edit.tag + "_" + script(source[edit.src_pos])] += 1
    cuts = [w["end"] for w in windows[:-1]]
    return [dict(start=u["start"], end=u["end"], length=len(part),
                 names_for_review=parenthetical_names(u["text"]),
                 reference_group=("latin" if re.search("[a-z]", part) else
                                  "digits" if re.search("[0-9]", part) else "other"),
                 cut=any(u["start"] < t < u["end"] for t in cuts),
                 errors=c.total(), edits=dict(c), by_script=dict(sc), reference=dict(Counter(map(script, part))))
            for u, part, c, sc in zip(units, parts, counts, scripts, strict=True)]


def collect(folder, cases, policy):
    audit(folder, cases)  # Verify reference, outputs, manifest and raw CER.
    result = {}
    for row in json.loads((folder/"report.json").read_text()):
        key = row["id"]
        ref = json.loads((cases/key/"reference.json").read_text())
        data = json.loads((folder/(key+".json")).read_text())
        settings = data["settings"]
        if (settings["window_policy"] != policy or settings["window_seconds"] != 60 or
                settings["language"] != "auto" or not row["network_denied"] or row["speaker_scoring_applicable"]):
            raise ValueError("Expected offline 60 s automatic ASR with matching segmentation")
        units = cost_by_clip(ref, data["windows"])
        if sum(u["errors"] for u in units) != row["character_errors"]:
            raise ValueError("Clip counts do not sum to raw errors")
        result[key] = (row["audio_sha256"], (row["reference_sha256"], data["model"]), units)
    return result


def compare(left, right):
    if not left or left.keys() != right.keys():
        raise ValueError("Expected paired recordings")
    totals, strata, rows = defaultdict(Counter), defaultdict(Counter), []
    characters = defaultdict(Counter)
    for key in left:
        if left[key][:2] != right[key][:2]:
            raise ValueError("Input changed")
        for a, b in zip(left[key][2], right[key][2], strict=True):
            group = {(True, False): "baseline_only", (False, True): "candidate_only",
                     (True, True): "both", (False, False): "neither"}[a["cut"], b["cut"]]
            values = dict(clips=1, length=a["length"], baseline=a["errors"], candidate=b["errors"])
            characters["reference"].update(a["reference"])
            characters["baseline"].update(a["by_script"])
            characters["candidate"].update(b["by_script"])
            totals[group].update(values)
            strata[a["reference_group"]].update(values)
            rows.append(dict(id=key, group=group, baseline=a, candidate=b))
    return dict(totals=totals, reference_groups=strata, characters=characters, clips=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--longest-pause", action="store_true")
    args = parser.parse_args()
    left = collect(args.baseline, args.cases, "fixed_nonoverlapping")
    right = collect(args.candidate, args.cases, "longest_nonoverlapping" if args.longest_pause else "quiet_nonoverlapping")
    print(json.dumps(compare(left, right), indent=2))
