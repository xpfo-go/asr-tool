"""Measure text consequences of automatic direction activity on the same six starts."""

import argparse
import json
from pathlib import Path

import numpy as np

from lab.experiments.microphone_array.beam_detector import folds, inputs
from lab.experiments.microphone_array.beam_activity import exact_error, timeline
from lab.experiments.microphone_array.beam_levels import HOP
from lab.experiments.microphone_array.beam_timing import joint
from lab.experiments.microphone_array.beam_transcript import assemble, write_groups
from lab.benchmarks.continuous_replay import reference_for
from lab.metrics.metrics import error_counts
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import templates
from lab.experiments.microphone_array.spatial_meeting import CASES, OTHER_CASES, RATE
from lab.experiments.microphone_array.spatial_score import compact, stream_errors


def prepare(cache, folder, modes, whole=None):
    for key in ((whole,) if whole else CASES+OTHER_CASES):
        ref, _, scores = inputs(cache, key)
        samples = round(ref["duration"]*RATE) if whole else len(reference_for(ref["id"])[1])//2
        src = cache/"spatial-dev"
        wav = (src if key in CASES else src/"others")/(key+".wav")
        cov = templates(wav, scores)
        with np.load(folder/(key+".npz")) as data:
            train = next(t for t, test in folds(bool(data["by_room"]) if "by_room" in data else False) if key in test)
            if (data["source"].item() != ref["source_audio_sha256"] or
                    set(data["train"]) != set(train)):
                raise ValueError("Wrong source or training fold")
            for mode in modes:
                mask = data[mode][:samples//HOP]
                target = folder/f"{key}-{mode}{'-full' if whole else ''}"
                write_groups(wav, target, ref["source_audio_sha256"], mask, cov, samples=samples)
                print(key, mode, flush=True)


def coverage(word, groups, mapping):
    """Time support and literal recovery for one speaker, without crediting other beams."""
    a, b = round(word["start"]*RATE), round(word["end"]*RATE)
    if b <= a or not compact(word["text"]):
        raise ValueError("Invalid reference unit")
    chunks = []
    samples = 0
    for g in groups:
        if g["direction"] != mapping.get(word["speaker"]) or not compact(g["text"]):
            continue
        overlap = sum(max(0, min(b, stop)-max(a, start)) for start, stop in g["spans"])
        if overlap:
            chunks.append(compact(g["text"]))
            samples += overlap
    if samples > b-a:
        raise ValueError("Repeated direction interval")
    text = "".join(chunks)
    target = compact(word["text"])
    return dict(start=word["start"], end=word["end"], coverage=samples/(b-a),
                opening_present=target[:2] in text, phrase_present=target in text)


def evaluate(cache, folder, modes, logs=None, audio=None):
    if logs is not None:
        from lab.benchmarks.continuous_replay import KEYS, OTHER_KEYS, score
        from lab.experiments.dictation.headset_control import selected
        score(audio, logs, keys=KEYS+OTHER_KEYS)
    for key in CASES+OTHER_CASES:
        full, _, _ = inputs(cache, key)
        ref, pcm = reference_for(full["id"])
        n = len(pcm)//2
        speakers = sorted({w["speaker"] for w in ref["words"]})
        refs = ["".join(w["text"] for w in ref["words"] if w["speaker"] == s) for s in speakers]
        grid = timeline(ref["turns"], n, HOP)
        probes = []
        if logs is not None:
            probes = list(selected(ref["id"], ref, logs))
        for mode in modes:
            meta = assemble(folder/f"{key}-{mode}")
            if meta["source"] != full["source_audio_sha256"] or meta["samples"] != n:
                raise ValueError("Mismatched excerpt")
            streams = [""]*meta["directions"]
            sent = np.zeros((n//HOP, len(streams)), dtype=bool)
            raw = sent.copy()
            groups = meta["groups"]
            for g in groups:
                i = g["direction"]
                streams[i] += g["text"]
                for a, b in g["spans"]:
                    raw[a//HOP:b//HOP, i] = True
                    if compact(g["text"]):
                        sent[a//HOP:b//HOP, i] = True
            with np.load(folder/(key+".npz")) as data:
                if not np.array_equal(raw, data[mode][:n//HOP]):
                    raise ValueError("Lost activity during grouping")
            matches = joint(ref, groups)
            focus = [dict(index=i, **coverage(w, groups, matches["mapping"])) for i,w in probes]
            print(json.dumps(dict(id=key, mode=mode, groups=len(groups), activity=exact_error(grid, raw),
                                  probe_log=sha256(logs/(ref["id"]+".jsonl")) if logs else None,
                                  focus=focus,
                                  nonempty=exact_error(grid, sent), cp=stream_errors(refs, streams),
                                  joint=matches,
                                  chronological=error_counts(ref["text"], " ".join(g["text"] for g in groups), True))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "score"))
    parser.add_argument("cache", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("modes", nargs="+", choices=("adaptive", "learned"))
    parser.add_argument("--whole", choices=CASES+OTHER_CASES)
    parser.add_argument("--audio", type=Path, help="Original excerpt WAVs for checking --logs")
    parser.add_argument("--logs", type=Path, help="Optional audited 0.6B logs for post-hoc opening review")
    args = parser.parse_args()
    if bool(args.audio) != bool(args.logs):
        parser.error("Use --logs together with --audio")
    if args.action == "prepare":
        prepare(args.cache, args.folder, args.modes, args.whole)
    elif args.whole:
        parser.error("Score full recordings with beam_transcript.py --score")
    else:
        evaluate(args.cache, args.folder, args.modes, args.logs, args.audio)
