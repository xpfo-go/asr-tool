"""Character-level MeetEval timing sensitivity for a frozen multi-beam transcript."""

import argparse
import json
from pathlib import Path

from meeteval.io import SegLST
from meeteval.wer.wer.time_constrained import time_constrained_minimum_permutation_word_error_rate

from lab.experiments.microphone_array.beam_align_score import attach, digest
from lab.experiments.microphone_array.beam_transcript import assemble
from lab.experiments.microphone_array.spatial_meeting import RATE, reference
from lab.experiments.microphone_array.spatial_score import compact


def characters(groups):
    """One point per character. Fall back to uniform midpoints for invalid groups."""
    for group in groups:
        text = compact(group["text"])
        a = group["spans"][0][0]/RATE
        b = group["spans"][-1][1]/RATE
        for j, char in enumerate(text):
            t = (a+(b-a)*(j+.5)/len(text) if group["starts"] is None else a+group["starts"][j])
            if not a <= t < b:
                raise ValueError("Invalid character timestamp")
            yield dict(start_time=t, end_time=t, speaker=str(group["direction"]), words=char)


def constrained(words, groups, collar):
    refs = SegLST([dict(start_time=w["start"], end_time=w["end"], speaker=w["speaker"],
                        words=" ".join(compact(w["text"]))) for w in words])
    hyp = SegLST(list(characters(groups)))
    score = time_constrained_minimum_permutation_word_error_rate(
        refs, hyp, collar=collar, reference_pseudo_word_level_timing="character_based",
        hypothesis_pseudo_word_level_timing=None)
    return {k: getattr(score, k) for k in ("length", "errors", "insertions", "deletions",
                                          "substitutions", "assignment")}


def evaluate(cache, folder, predictions, key):
    meta = assemble(folder)
    ref = reference(cache, key)
    if meta["source"] != ref["source_audio_sha256"] or meta["samples"] != round(ref["duration"]*RATE):
        raise ValueError("Wrong recording")
    rows = map(json.loads, predictions.read_text().splitlines())
    groups, failures = attach(meta["groups"], rows, digest(folder/"decode.jsonl"))
    cp = json.loads((folder/"report.json").read_text())["cp"]
    scores = {}
    for collar in (1, 5):
        score = constrained(ref["words"], groups, collar)
        if score["length"] != cp["length"] or score["errors"] < cp["errors"]:
            raise ValueError("Unexpected change in normalization or speaker assignment cost")
        scores[str(collar)] = score
    return dict(id=key, log=digest(predictions), failures=failures, cp=cp, collars=scores)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "folder", "predictions"):
        parser.add_argument(name, type=Path)
    parser.add_argument("key")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.cache, args.folder, args.predictions, args.key)))
