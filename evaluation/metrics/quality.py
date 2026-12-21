"""Paired raw ASR evaluation and separate human review of local rewrites."""

import argparse
import json
from pathlib import Path


def index(rows):
    result = {}
    for row in rows:
        key = row["id"]
        if not key or key in result:
            raise ValueError("Missing or duplicate sample ID")
        result[key] = row
    if not result:
        raise ValueError("Empty evaluation")
    return result


def compare(baseline, candidate):
    left, right = index(baseline), index(candidate)
    if left.keys() != right.keys():
        raise ValueError("Different sample sets")
    if len({(r["split"], r["domain"]) for r in baseline + candidate}) != 1:
        raise ValueError("Report each split and domain separately")
    for rows in (baseline, candidate):
        if len({r["manifest_sha256"] for r in rows}) != 1:
            raise ValueError("Mixed runs")
    if any(r["speaker_scoring_applicable"] for r in baseline + candidate):
        raise ValueError("Compare ASR-only runs with --no-speakers")
    english = all("reference_english_words" in r for r in baseline + candidate)
    if not english and any("reference_english_words" in r for r in baseline + candidate):
        raise ValueError("Different English scoring coverage")
    word_score = baseline[0]["domain"] in {"english-read-replay", "english-meeting",
                                           "english-call-mono", "english-call-downmix"}
    changes = {}
    for key, a in left.items():
        b = right[key]
        for field in ("audio_sha256", "reference_sha256", "reference_characters", "network_denied"):
            if a[field] != b[field]:
                raise ValueError(f"{key}: mismatched {field}")
        changes[key] = {"character_errors": b["character_errors"] - a["character_errors"]}
        if word_score:
            if a["reference_words"] != b["reference_words"]:
                raise ValueError("Different reference word counts")
            changes[key]["word_errors"] = b["word_errors"] - a["word_errors"]
        if english:
            if a["reference_english_words"] != b["reference_english_words"]:
                raise ValueError(f"{key}: different English reference lengths")
            changes[key]["english_word_errors"] = b["english_word_errors"] - a["english_word_errors"]

    def summary(rows):
        units = sum(r["reference_characters"] for r in rows)
        if units <= 0:
            raise ValueError("No reference characters")
        result = {"model": rows[0]["model"], "manifest": rows[0]["manifest_sha256"],
                  "cer": sum(r["character_errors"] for r in rows) / units,
                  "elapsed_seconds": sum(r["elapsed_seconds"] for r in rows)}
        if word_score:
            units = sum(r["reference_words"] for r in rows)
            result["wer"] = sum(r["word_errors"] for r in rows) / units if units else None
        if english:
            words = sum(r["reference_english_words"] for r in rows)
            if words:
                result["english_wer"] = sum(r["english_word_errors"] for r in rows) / words
        return result

    return {"split": baseline[0]["split"], "domain": baseline[0]["domain"],
            "baseline": summary(baseline), "candidate": summary(candidate),
            "candidate_minus_baseline": changes}


def review(rows):
    """Use human judgements on delivered text, including fallbacks in the denominator."""
    samples = index(rows)
    for row in rows:
        for field in ("meaning_preserved", "facts_preserved", "needs_cleanup",
                      "clearer", "raw_ready", "ready_to_use", "fallback"):
            if type(row[field]) is not bool:
                raise ValueError(f"Expected a boolean judgement for {field}")
        if not row["raw"].strip() or not row["delivered"].strip():
            raise ValueError("Missing draft")
        if row["fallback"] and row["raw"] != row["delivered"]:
            raise ValueError("Fallback must preserve the original")
        if row["clearer"] and row["raw"] == row["delivered"]:
            raise ValueError("Unchanged text cannot count as clearer")
    issues = {r["id"] for r in rows if not (r["meaning_preserved"] and r["facts_preserved"])}
    eligible = [r for r in rows if r["needs_cleanup"]]
    useful = sum(r["clearer"] and r["ready_to_use"] and r["id"] not in issues for r in eligible)
    return {"samples": len(samples), "meaning_or_fact_failures": [key for key in samples if key in issues],
            "fact_failures": sum(not r["facts_preserved"] for r in rows),
            "fallbacks": sum(r["fallback"] for r in rows), "needs_cleanup": len(eligible),
            "useful_cleanups": useful, "useful_rate": useful / len(eligible) if eligible else None,
            "raw_ready_rate": sum(r["raw_ready"] for r in rows) / len(rows),
            "ready_rate": sum(r["ready_to_use"] and r["id"] not in issues for r in rows) / len(rows)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    pair = actions.add_parser("asr")
    pair.add_argument("baseline", type=Path)
    pair.add_argument("candidate", type=Path)
    actions.add_parser("cleanup").add_argument("reviews", type=Path)
    args = parser.parse_args()
    if args.action == "asr":
        result = compare(json.loads(args.baseline.read_text()), json.loads(args.candidate.read_text()))
    else:
        result = review(json.loads(args.reviews.read_text()))
    print(json.dumps(result, indent=2, ensure_ascii=False))
