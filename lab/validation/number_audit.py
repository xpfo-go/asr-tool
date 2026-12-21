"""Conservative, read-only diagnostics for integers in FLEURS Mandarin dev audio."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import unicodedata

from rapidfuzz.distance import Levenshtein

from lab.metrics.metrics import error_counts
from lab.validation.provenance import sha256, validate_case

DIGITS = "零一二三四五六七八九"
INTEGER = re.compile(r"(?<![0-9.+−-])(?<![0-9],)(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?![0-9]|[.,][0-9])")


def spoken_forms(digits):
    """Enumerate standard Mandarin spellings only, excluding ambiguous shorthand."""
    if len(digits) > 5 or digits.startswith("0"):
        return set()
    chars = "".join(DIGITS[int(d)] for d in digits)
    result = {chars, chars.replace("零", "〇")}
    cardinal = ""
    pending_zero = False
    for i, char in enumerate(chars):
        place = len(chars) - 1 - i
        if char == "零":
            pending_zero = bool(cardinal)
            continue
        if pending_zero:
            cardinal += "零"
            pending_zero = False
        if char != "一" or place != 1 or cardinal:
            cardinal += char
        cardinal += ("", "十", "百", "千", "万")[place]
    result.add(cardinal)
    if digits == "2" or cardinal.startswith(("二百", "二千", "二万")):
        result.add("两" + cardinal[1:])
    return result


def compact(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def inspect_numbers(reference, hypothesis):
    # Require unique literal context on both sides. Do not remove signs, decimal
    # points or separators from hypotheses before checking the captured value.
    source, target = compact(reference), compact(hypothesis)
    # Alignment only provides a review excerpt. Do not score a number by
    # searching for a convenient occurrence near an approximate offset.
    alignment = Levenshtein.opcodes(source, target)
    findings = []
    for match in INTEGER.finditer(source):
        value = match.group().replace(",", "")
        left, right = source[max(0, match.start() - 3):match.start()], source[match.end():match.end() + 3]
        outcome, actual, span = "unresolved", None, None
        for size in (3, 2):
            a, b = left[-size:], right[:size]
            if not a or not b:
                continue
            # One occurrence on both sides of the comparison. Repeated phrases
            # should not lend their numbers to an unrelated sentence.
            pattern = re.compile(re.escape(a) + r"(.{0,12}?)" + re.escape(b))
            if pattern.findall(source) != [match.group()]:
                continue
            found = list(pattern.finditer(target))
            if len(found) != 1:
                continue
            actual = found[0].group(1)
            span = found[0].span(1)
            if actual == value or (len(value) <= 5 and not value.startswith("0") and actual == format(int(value), ",")):
                outcome = "digits"
            elif actual in spoken_forms(value):
                outcome = "spoken"
            else:
                outcome = "review"
            break
        op = next(op for op in alignment if op.src_start <= match.start() < op.src_end)
        position = min(op.dest_end, op.dest_start + match.start() - op.src_start)
        excerpt = target[max(0, position - 14):position + 22]
        findings.append(dict(offset=match.start(), context=left + match.group() + right,
                             approximate_excerpt=excerpt, value=value,
                             observed=actual, outcome=outcome, observed_span=span))
    return findings


def integer_sensitivity(reference, hypothesis):
    """Diagnostic CER only. Use exact, unambiguous matches and never write revised text."""
    target = compact(hypothesis)
    edits = sorted((item["observed_span"], item["value"]) for item in inspect_numbers(reference, hypothesis)
                   if item["outcome"] == "spoken")
    boundary = len(target)
    for (a, b), value in reversed(edits):
        if b > boundary:
            raise ValueError("Overlapping integer evidence")
        target = target[:a] + value + target[b:]
        boundary = a
    counts = error_counts(reference, target, True)
    return dict(matched=len(edits), errors=counts["errors"], length=counts["length"])


def locate(reference, findings):
    """Attach a public source clip range, never an inferred word timestamp."""
    pieces = [compact(u["text"]) for u in reference["words"]]
    if "".join(pieces) != compact(reference["text"]):
        raise ValueError("Utterances do not reproduce the character offsets")
    offset = 0
    for unit, piece in zip(reference["words"], pieces):
        for item in findings:
            if offset <= item["offset"] < offset + len(piece):
                item["clip_start"] = unit["start"]
                item["clip_end"] = unit["end"]
        offset += len(piece)
    return findings


def raw_transcript(raw):
    """Preserve the exact ASR draft for both Qwen windows and timed segment adapters."""
    if "windows" in raw:
        return " ".join(w["result"]["text"] for w in raw["windows"])
    if "".join(s["text"] for s in raw["segments"]) != raw["text"]:
        raise ValueError("Timed segments do not reproduce raw transcript")
    return raw["text"]


def audit(folder, cases):
    rows = json.loads((folder / "report.json").read_text())
    manifest = folder / "manifest.json"
    expected = json.loads(manifest.read_text())["references"]
    if len(rows) != len(expected) or {r["id"] for r in rows} != set(expected):
        raise ValueError("Incomplete recording set")
    totals, findings = Counter(), []
    for row in rows:
        key = row["id"]
        if not re.fullmatch(r"fleurs-cmn-\d+-replay-dev", key):
            raise ValueError("Only FLEURS Mandarin development data is supported")
        case = cases / key
        ref = json.loads((case / "reference.json").read_text())
        validate_case(case, ref, expected[key])
        path = folder / (key + ".json")
        if sha256(manifest) != row["manifest_sha256"] or sha256(path) != row["output_sha256"]:
            raise ValueError("Run or output changed")
        raw = json.loads(path.read_text())
        text = raw_transcript(raw)
        if error_counts(ref["text"], text, True)["errors"] != row["character_errors"]:
            raise ValueError("Transcript score changed")
        for item in locate(ref, inspect_numbers(ref["text"], text)):
            totals[item["outcome"]] += 1
            findings.append(dict(id=key, **item))
    return {"counts": totals, "items": findings}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("cases", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.folder, args.cases), ensure_ascii=False, indent=2))
