"""Sensitivity analysis for reviewed FLEURS Mandarin parenthetical readings only.

Never write modified references or use these decisions for decoding or acceptance.
"""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import unicodedata

from evaluation.datasets.mandarin_cuts import parenthetical_names
from evaluation.metrics.metrics import error_counts
from evaluation.validation.number_audit import audit

REVIEWED = "adbc96a85b082306b0264a94a419cd60460b7ce7e788c68508ea2b866c8d79b5"

# Replay number, clip onset, extra reading heard after the Chinese phrase.
HEARD = {("02", 172.18, "CEP"), ("10", 51.0, "NPWS"), ("10", 51.0, "NSW"),
         ("10", 159.52, "Ring"), ("14", 126.1, "AI")}


def reviewed_text(number, unit, decisions):
    def review(match):
        names = parenthetical_names(match.group())
        if not names:
            return match.group()
        item = (number, unit["start"], names[0])
        if item in decisions:
            raise ValueError("Ambiguous reading")
        decisions[item] = item in HEARD
        return match.group() if decisions[item] else ""

    return re.sub(r"\([^()]+\)", review, unicodedata.normalize("NFKC", unit["text"]))


def screen(folder, cases):
    references = json.loads((folder/"manifest.json").read_text())["references"]
    if hashlib.sha256(json.dumps(references, sort_keys=True).encode()).hexdigest() != REVIEWED:
        raise ValueError("Only the reviewed reference set is valid")
    audit(folder, cases)
    rows = json.loads((folder/"report.json").read_text())
    decisions = {}
    totals = Counter()
    for row in rows:
        key = row["id"]
        ref = json.loads((cases/key/"reference.json").read_text())
        number = key.split("-")[2]
        text = " ".join(reviewed_text(number, u, decisions) for u in ref["words"])
        data = json.loads((folder/(key+".json")).read_text())
        result = " ".join(w["result"]["text"] for w in data["windows"])
        counts = error_counts(text, result, True)
        totals.update({k: v for k,v in counts.items() if k != "error_rate"})
    if len(rows) != 18 or len(decisions) != 63 or not HEARD.issubset(decisions):
        raise ValueError("Expected reviewed development replays")
    return dict(diagnostic_only=True, counts=totals, rate=totals["errors"]/totals["length"],
                readings=[dict(replay=n, start=start, term=name, heard=heard)
                          for (n, start, name), heard in decisions.items()])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("cases", type=Path)
    args = parser.parse_args()
    print(json.dumps(screen(args.folder, args.cases), indent=2, ensure_ascii=False))
