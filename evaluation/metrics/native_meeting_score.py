"""Score native public meeting replay events with the same time and text anchors as MLX."""

import argparse
import json
from pathlib import Path

from evaluation.benchmarks.continuous_replay import KEYS, verified_input, deadline_counts
from evaluation.benchmarks.live_evaluate import score_live
from evaluation.validation.provenance import sha256
from research.dictation.native_endpoint_control import schedule, LARGE_ID
from evaluation.metrics.metrics import error_counts


def score(folder, logs, control=None):
    controls = list(map(json.loads, control.read_text().splitlines())) if control else []
    if control and [c["id"] for c in controls] != list(KEYS):
        raise ValueError("Expected exactly three paired recordings")
    rows = []
    for key in KEYS:
        ref, wav, pcm, _ = verified_input(folder, key)
        log = logs/(key+".jsonl")
        events = list(map(json.loads, log.read_text().splitlines()))
        row = score_live(ref, events, pcm=pcm)
        if not row["paced"]:
            raise ValueError("Expected real-time pacing")
        for label, kind in [("endpoint", "provisional"), ("delivered", "final")]:
            clips = [e for e in events if e["type"] == kind and (kind == "final" or e["reason"] == label)]
            clips.sort(key=lambda e: e["utterance_id"])
            row[label] = deadline_counts(ref["words"], clips)
        row.update(audio_sha256=sha256(wav), log_sha256=sha256(log), settings=events[0],
                   reference_sha256=ref["reference_sha256"], units=len(ref["words"]))
        if control:
            clips_final = sorted((e for e in events if e["type"] == "final"), key=lambda e: e["utterance_id"])
            candidate = controls[len(rows)]
            clips = candidate["clips"]
            if (candidate["model"] != LARGE_ID or row["log_sha256"] != candidate["log_sha256"] or
                    row["audio_sha256"] != candidate["audio_sha256"] or
                    [(c["start"], c["end"]) for c in clips] !=
                    [(a/16000, b/16000) for a,b in schedule(events, len(pcm))]):
                raise ValueError("Mismatched control")
            # Diagnostic only. Rejected review text can contain hallucinations.
            row["empty_finals"] = sum(not e["text"] for e in clips_final)
            for field, fallback in (("empty_review", [e.get("review_text", "") for e in clips_final]),
                                    ("empty_qwen", [c["text"] for c in clips])):
                text = " ".join(e["text"] or alternative for e, alternative in zip(clips_final, fallback, strict=True))
                row[field] = error_counts(ref["text"], text, True)
            row["control"] = error_counts(ref["text"], " ".join(c["text"] for c in clips), True)
            row["control_zero_compute"] = deadline_counts(
                ref["words"], [dict(c, emitted_seconds=c["end"]) for c in clips])
        rows.append(row)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("logs", type=Path)
    parser.add_argument("--control", type=Path)
    args = parser.parse_args()
    print(json.dumps(score(args.folder, args.logs, args.control), indent=2))
