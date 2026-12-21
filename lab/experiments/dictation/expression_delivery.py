"""Measure incomplete expressions in ordered X-ASR output, without changing CER."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from lab.benchmarks.live_evaluate import display_text
from lab.experiments.dictation.endpoint_ablation import verified_replays
from lab.experiments.dictation.live_sections import errors_by_unit
from lab.experiments.dictation.stable_delivery import POLICIES, alignment, compact, delivery, score
from lab.validation.provenance import sha256

# Screen written forms only. Do not infer quantities from isolated 一 or classify intent.
PATTERNS = {
    "quantity": (r"(?:[0-9]+(?:[,.][0-9]+)*[万亿千百]*|[零〇一二三四五六七八九十百千万亿两]+"
                 r"(?:点[零〇一二三四五六七八九]+[万亿千百]*)?)"
                 r"(?:元|块钱|美元|年|月|日|号|天|分钟|小时|公斤|公里|%|％)"),
    "digits": r"[0-9]+(?:[,.][0-9]+)*",
    "negation": r"没有|不能|不可以|不用|不要|不会|不是|并未|并不|无需|无法|不得|未能|没法|没能",
    "latin": r"[a-zA-Z]+(?:['’-][a-zA-Z]+)*",
}
TAIL = re.compile(r"(?:[A-Za-z]+(?:['’-][a-zA-Z]*)*|[0-9]+(?:[.,][0-9]*)*[千万亿百]*|"
                  r"[〇零一二三四五六七八九十百千万亿两点]+|没有|不可以|不可|[不没无未并])$")


def hold_tail(events, paced):
    """Hold a potentially unfinished suffix until more text or finalization."""
    locked = {}
    stamps = {}
    for event in events:
        if event["type"] not in ("provisional", "final"):
            continue
        key, text = event["utterance_id"], event["text"]
        previous = locked.get(key, "")
        if not text.startswith(previous):
            raise ValueError("Released prefix changed")
        if event["type"] == "provisional" and event.get("reason") == "endpoint":
            continue
        match = TAIL.search(text) if event["type"] != "final" else None
        proposal = text[:match.start()] if match else text
        if len(proposal) > len(previous):
            at = event["emitted_seconds"] if paced else event["received_samples"] / 16000
            stamps.setdefault(key, []).extend([at] * (len(compact(proposal)) - len(compact(previous))))
            locked[key] = proposal
    return [t for key in sorted(stamps) for t in stamps[key]]


def spans(text):
    """Preserve punctuation and whitespace while indexing normalized characters."""
    offsets = [0]
    for char in text:
        offsets.append(offsets[-1] + len(compact(char)))
    if "".join(map(compact, text)) != compact(text):
        raise ValueError("Character normalization crosses a boundary")
    pattern = "|".join(f"(?P<{name}>{regex})" for name, regex in PATTERNS.items())
    for match in re.finditer(pattern, text):
        start, end = offsets[match.start()], offsets[match.end()]
        if end - start > 1:
            yield match.lastgroup, start, end


def inspect(events, paced, *, units=None):
    finals, _, _ = delivery(events, "endpoint", paced)
    # Use literal recognizer output, preserving native whitespace and endpoint joins.
    text = display_text({e["utterance_id"]: e for e in finals})
    intervals = list(spans(text))
    counts = {}
    if units:
        mapping = list(alignment(units, finals))
        clean = [pair for pair, c in zip(mapping, errors_by_unit(units, finals), strict=True)
                 if c["errors"] == 0]
    for policy in (*POLICIES, "hold_tail"):
        if policy == "hold_tail":
            times = hold_tail(events, paced)
        else:
            _, times, stats = delivery(events, policy, paced)
            if stats["conflicts"]:
                raise ValueError("Released prefix changed")
        if len(times) != len(compact(text)):
            raise ValueError("Requires a stable append-only transcript")
        if any(b < a for a, b in zip(times, times[1:])):
            raise ValueError("Out-of-order delivery")
        result = {}
        for kind, start, end in intervals:
            gap = times[end - 1] - times[start]
            result.setdefault(kind, Counter()).update(total=1, split=int(gap > 0),
                                                      at_least_1s=int(gap >= 1))
        if units:
            result["delivery"] = score(units, mapping, times)
            result["delivery"]["clean_2s"] = score(units, clean, times)["exact_unit_2s"]
        counts[policy] = result
    return counts


def analyze(folder, cases):
    manifest = json.loads((folder / "manifest.json").read_text())
    if (not manifest["network_denied"] or not manifest["references"] or
            manifest["review"] != "none" or manifest["stream"] != "x-asr"):
        raise ValueError("Expected offline direct X-ASR development replay")
    paced = manifest["paced"]
    reports = {}
    for row, ref, events in verified_replays(folder, manifest, cases):
        if ref.get("text_timing") != "utterance" or not ref.get("words"):
            raise ValueError("Expected reference utterances")
        if paced and (row["resources"]["timing_consistent"] is not True or
                      row["elapsed_seconds"] > row["resources"]["elapsed_seconds"] + 1):
            raise ValueError("Inconsistent clocks")
        reports[row["id"]] = dict(output=row["output_sha256"],
                                  policies=inspect(events, paced, units=ref["words"]))
    return dict(clock="wall" if paced else "input", reports=reports,
                scorer=sha256(Path(__file__)), manifest=sha256(folder / "manifest.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("cases", type=Path)
    print(json.dumps(analyze(**vars(parser.parse_args())), indent=2))
