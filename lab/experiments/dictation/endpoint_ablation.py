"""Compare direct streaming replays that change one endpoint setting."""

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

import soundfile as sf

from lab.benchmarks.live_evaluate import score_live, validate_mode
from lab.metrics.metrics import normalize
from lab.validation.provenance import sha256, validate_case


def display_lines(finals):
    """Join adjacent original tokens as in the desktop client, with correction off."""
    lines = []
    previous = None
    for event in sorted(finals, key=lambda e: e["utterance_id"]):
        text = event["text"]
        if not text:
            continue
        if event.get("join_previous") and previous == event["utterance_id"] - 1:
            lines[-1] += text
        else:
            lines.append(text)
        previous = event["utterance_id"]
    return lines


def verify_pair(left, right):
    changes = {key for key in left.keys() | right.keys()
               if key not in left or key not in right or left[key] != right[key]}
    sentences = (changes == {"sentence_endpoints"} and left.get("stream") == "x-asr"
                 and left.get("continuous") and left.get("sentence_endpoints") is False
                 and right.get("sentence_endpoints") is True)
    if (left.get("review") != "none" or left.get("review_models") or not left.get("network_denied")
            or not left.get("references") or not (sentences or changes == {"endpoint_ms"})):
        raise ValueError("Expected direct replays differing only in one endpoint setting")


def deadline_flags(units, records):
    """Pair cuts by reference position. Annotation gaps can include overlap."""
    cuts = [e for e in records if e["type"] == "provisional" and e["reason"] == "endpoint"]
    for i, unit in enumerate(units):
        group = "last"
        if i + 1 < len(units):
            gap = round(units[i + 1]["start"] - unit["end"], 6)
            group = "under_800ms" if gap < .8 else "800_to_1599ms" if gap < 1.6 else "at_least_1600ms"
        covering = [e for e in cuts if e["start"] < unit["end"] and e["end"] > unit["start"]]
        timely = (any(e["text"].strip() for e in covering)
                  and max(e["received_samples"] for e in covering) / 16000 - unit["end"] <= 2)
        yield group, timely


def paired_deadlines(left, right):
    groups = {}
    for (group, before), (other, after) in zip(left, right, strict=True):
        if group != other:
            raise ValueError("Reference gap changed")
        groups.setdefault(group, Counter()).update(
            total=1, baseline=before, candidate=after, gained=after and not before, lost=before and not after)
    return groups


def verified_replays(folder, manifest, cases):
    rows = json.loads((folder / "report.json").read_text())
    if [r["id"] for r in rows] != sorted(manifest["references"]):
        raise ValueError("Missing or duplicated recording")
    digest = sha256(folder / "manifest.json")
    for row in rows:
        key = row["id"]
        if Path(key).name != key or key in ("", ".", ".."):
            raise ValueError("Invalid recording ID")
        path = folder / (key + ".jsonl")
        case = cases / key
        ref = json.loads((case / "reference.json").read_text())
        if (ref["split"] != "dev" or row["manifest_sha256"] != digest or row["output_sha256"] != sha256(path)
                or row["reference_sha256"] != manifest["references"][key]
                or row["audio_sha256"] != ref["audio_sha256"]):
            raise ValueError("Mismatched replay evidence")
        validate_case(case, ref, row["reference_sha256"])
        pcm, rate = sf.read(case / "audio.wav", dtype="float32")
        if pcm.ndim != 1 or rate != 16000:
            raise ValueError("Expected 16 kHz mono audio")
        records = [json.loads(line) for line in path.read_text().splitlines()]
        validate_mode(records, manifest["stream"], manifest["continuous"], not manifest["paced"],
                      manifest["review"], manifest["endpoint_ms"],
                      sentence_endpoints=manifest.get("sentence_endpoints", False))
        report = score_live(ref, records, pcm=pcm)
        if any(row[k] != value for k, value in report.items()):
            raise ValueError("Rescoring changed a saved result")
        yield row, ref, records


def measure(folder, manifest, cases):
    totals, lengths, texts, deadlines = Counter(), [], {}, []
    for row, ref, records in verified_replays(folder, manifest, cases):
        key = row["id"]
        units = ref["words"] if ref.get("text_timing") == "utterance" else []
        flags = list(deadline_flags(units, records))
        if len(flags) != row["reference_units"] or sum(ok for _, ok in flags) != row["cuts_within_2s"]:
            raise ValueError("Paired deadlines disagree with replay score")
        deadlines.extend(flags)
        lines = display_lines(e for e in records if e["type"] == "final")
        texts[key] = "".join("".join(lines).split())
        lengths.extend(len(normalize(line).replace(" ", "")) for line in lines)
        totals.update(errors=row["final_cer"]["errors"], characters=row["final_cer"]["length"],
                      finals=row["utterances"], reference_units=row["reference_units"],
                      within_2s=row["cuts_within_2s"], missing=row["ends_without_text"])
    return texts, deadlines, dict(totals, endpoint_ms=manifest["endpoint_ms"],
                                  sentence_endpoints=manifest.get("sentence_endpoints", False), lines=len(lengths),
                                  short_lines=sum(n <= 2 for n in lengths),
                                  median_length=median(lengths) if lengths else None)


def compare(baseline, candidate, cases):
    left, right = [json.loads((path / "manifest.json").read_text()) for path in (baseline, candidate)]
    verify_pair(left, right)
    initial, before, a = measure(baseline, left, cases)
    final, after, b = measure(candidate, right, cases)
    return dict(baseline=a, candidate=b, by_reference_gap=paired_deadlines(before, after),
                changed_ignoring_whitespace=[k for k in initial if initial[k] != final[k]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "candidate", "cases"):
        parser.add_argument(name, type=Path)
    print(json.dumps(compare(**vars(parser.parse_args())), indent=2))
