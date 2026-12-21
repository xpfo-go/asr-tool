"""Check public MLX prefix replay logs against pinned ASCEND development references."""

import argparse
from os.path import commonprefix
import json
import re
from pathlib import Path

import soundfile as sf

from evaluation.benchmarks.live_evaluate import CACHE, percentile, score_live
from evaluation.metrics.metrics import english_word_counts, normalize
from research.recognition.mlx_qwen_candidate import LARGE_ID, Q8_ID
from evaluation.validation.provenance import sha256, validate_case


def prefix_screen(units, records):
    """Diagnostic only. Compare the first two known characters after hesitations."""
    def compact(text):
        text = normalize(text.replace("[UNK]", " "))
        return re.sub(r"^(?:(?:um|uh)\b\s*|[嗯呃]\s*)+", "", text).replace(" ", "")

    changes = []
    previous = {}
    for event in records:
        if event["type"] != "provisional":
            continue
        key = event["utterance_id"]
        if previous.get(key) != event["text"]:
            changes.append(event)
        previous[key] = event["text"]
    delays = []
    stable = []
    one_second_matches = 0
    eligible = 0
    for unit in units:
        prefix = compact(unit["text"])[:2]
        if len(prefix) < 2:
            continue
        eligible += 1
        original_candidates = [e for e in changes if unit["start"] < e["end"] <= unit["end"]
                               and e["start"] >= unit["start"] - .1]
        for event in original_candidates:
            if compact(event["text"]).startswith(prefix):
                delays.append(event["emitted_seconds"] - unit["start"])
                break
        # A later restart within the clip must not be credited to its onset.
        candidates = [e for e in original_candidates if e["start"] <= unit["start"] + .1]
        if not candidates:
            continue
        identity = candidates[0]["utterance_id"]
        updates = [e for e in records if e.get("utterance_id") == identity]
        matches = [compact(e["text"]).startswith(prefix) for e in updates]
        before_deadline = [ok for e, ok in zip(updates, matches)
                           if e["emitted_seconds"] <= unit["start"] + 1 and e["end"] > unit["start"]]
        one_second_matches += int(bool(before_deadline) and before_deadline[-1])
        if updates[-1]["type"] == "final" and matches[-1]:
            last_miss = max((i for i, ok in enumerate(matches) if not ok), default=-1)
            first_stable = updates[last_miss + 1]
            if unit["start"] < first_stable["end"] <= unit["end"]:
                stable.append(first_stable["emitted_seconds"] - unit["start"])
    return {"eligible": eligible, "matched": len(delays),
            "visible_at_1s": one_second_matches,
            "stable_within_1s": sum(v <= 1 for v in stable),
            "stable_matches": len(stable),
            "within_1s": sum(v <= 1 for v in delays), "matched_p95": percentile(delays, .95)}


def revisions(records):
    """Count normalized displayed suffix characters withdrawn before finalization."""
    previous = {}
    erased = updates = total = 0
    for event in records:
        if event["type"] not in ("provisional", "revision", "final"):
            continue
        key = event["utterance_id"]
        old = previous.get(key, "")
        new = normalize(event["text"]).replace(" ", "")
        if old != new:
            updates += 1
            erased += len(old) - len(commonprefix([old, new]))
        if event["type"] == "final":
            total += len(new)
            previous.pop(key, None)
        else:
            previous[key] = new
    return {"withdrawn": erased, "final_characters": total, "changes": updates,
            "withdrawn_per_final_character": erased / total if total else None}


def score_file(path):
    key = path.stem
    pinned = json.loads((CACHE / "ascend-selection.json").read_text())["reference_checksums"]
    case = CACHE / "cases" / key
    ref = json.loads((case / "reference.json").read_text())
    if ref["split"] != "dev":
        raise ValueError("Development replay only")
    validate_case(case, ref, pinned[key])
    pcm, rate = sf.read(case / "audio.wav", dtype="float32")
    if rate != 16000 or pcm.ndim != 1:
        raise ValueError("Expected mono PCM at 16 kHz")
    records = [json.loads(line) for line in path.read_text().splitlines()]
    if not records or records[0].get("model") not in (Q8_ID, LARGE_ID) or records[0].get("paced") is not True:
        raise ValueError("Expected paced 8-bit replay")
    report = score_live(ref, records, pcm=pcm)
    finals = [e for e in records if e["type"] == "final"]
    text = " ".join(e["text"] for e in finals)
    report.update(revisions=revisions(records), model=records[0]["model"], language=records[0].get("language", "auto"),
                  final_language=records[0].get("final_language", "inherit"),
                  stale_previews=records[-1].get("stale_previews", []),
                  max_preview_lag_ms=records[0].get("max_preview_lag_ms"),
                  skipped_prefixes=records[-1].get("skipped_prefixes", []),
                  second_frames=records[0].get("second_frames", 6),
                  first_frames=records[0].get("first_frames", 6),
                  prefix_screen=prefix_screen(ref["words"], records),
                  output_sha256=sha256(path), reference_sha256=pinned[key],
                  audio_sha256=ref["audio_sha256"], english=english_word_counts(ref["text"], text),
                  boundaries_inside_clips=sum(any(u["start"] < e["end"] < u["end"]
                                                  for u in ref["words"]) for e in finals))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps([score_file(f) for f in args.files], indent=2))
