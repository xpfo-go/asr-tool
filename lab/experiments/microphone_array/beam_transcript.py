"""Experimental offline eight-microphone transcription by acoustic direction.

Prepare and assemble are reference-free. Only score reads AliMeeting annotations.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter1d
import soundfile as sf

from lab.experiments.microphone_array.beam_activity import adaptive_activity
from lab.experiments.microphone_array.beam_levels import HOP, levels
from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_activity import turns
from lab.experiments.microphone_array.spatial_filter import directions, templates, separate
from lab.experiments.microphone_array.spatial_meeting import RATE


def speech_groups(mask, samples, gap=.95, limit=14):
    """Merge nearby same-direction spans, splitting long speech without gaps."""
    batches = []
    for i in range(mask.shape[1]):
        units = turns(mask[:, i:i+1], samples, HOP)
        current = []
        for t in units:
            lo, hi = round(t["start"]*RATE), round(t["end"]*RATE)
            if current and (lo-current[-1][1] > gap*RATE or hi-current[0][0] > limit*RATE):
                batches.append((i, current))
                current = []
            while hi-lo > limit*RATE:
                # Avoid leaving a tiny final fragment.
                cut = min(lo + limit*RATE, hi - RATE)
                batches.append((i, [(lo, cut)]))
                lo = cut
            current.append((lo, hi))
        if current:
            batches.append((i, current))
    return sorted(batches, key=lambda x: (x[1][0][0], x[0]))


def prepare(wav, folder, count=None):
    if folder.exists():
        raise FileExistsError(folder)
    source = sha256(wav)
    if count is not None and count not in range(2, 7):
        raise ValueError("Expected 2 to 6 directions")
    scores = directions(wav, count, energy_filter=True)
    mask = adaptive_activity(levels(wav, scores), scores, .18, .6, 3)
    cov = templates(wav, scores)
    write_groups(wav, folder, source, mask, cov, count_provided=count is not None)


def write_groups(wav, folder, source, mask, cov, *, count_provided=False, samples=None):
    """Use the same grouping and audio transform for full and excerpt comparisons."""
    folder.mkdir()
    with sf.SoundFile(wav) as audio:
        n = audio.frames if samples is None else samples
        if not HOP <= n <= audio.frames or mask.shape != (n//HOP, len(cov)) or mask.dtype != bool:
            raise ValueError("Incompatible activity and input dimensions")
        meta = dict(source=source, samples=n, directions=len(cov), count_provided=count_provided, groups=[])
        for j, (i, spans) in enumerate(speech_groups(mask, n)):
            start, end = spans[0][0], spans[-1][1]
            audio.seek(start)
            data = audio.read(end-start, dtype="float32")
            if len(data) != end-start:
                raise ValueError("Incomplete source")
            # Preserve the original waveform when no other direction is active.
            section = mask[start//HOP:end//HOP]
            overlap = bool(np.delete(section, i, axis=1).any())
            track = separate(data, cov)[i] if overlap else data[:, 0]
            supported = np.zeros(len(data), dtype=bool)
            for a,b in spans:
                supported[a-start:b-start] = True
            if not supported.all():
                # Smooth edges of internal pauses without changing the sample clock.
                from scipy.ndimage import uniform_filter1d
                gain = uniform_filter1d(maximum_filter1d(supported, 641).astype(np.float32), 641)
                track = track*gain
            if not np.isfinite(track).all():
                raise ValueError("Non-finite beam")
            path = folder / f"{j:05d}.wav"
            sf.write(path, track, RATE, subtype="FLOAT")
            meta["groups"].append(dict(direction=i, spans=spans, separated=overlap,
                                       path=path.name, sha256=sha256(path)))
    if not meta["groups"] or sha256(wav) != source:
        raise ValueError("No activity or source changed")
    (folder / "groups.json").write_text(json.dumps(meta, indent=2))


def assemble(folder):
    meta = json.loads((folder / "groups.json").read_text())
    rows = [json.loads(line) for line in (folder / "decode.jsonl").read_text().splitlines()]
    if not rows or len(rows) != len(meta["groups"]):
        raise ValueError("Incomplete decoder output")
    if not 2 <= meta["directions"] <= 6 or meta["samples"] <= 0:
        raise ValueError("Invalid recording geometry")
    last = [0]*meta["directions"]
    previous_start = -1
    for j, (group, row) in enumerate(zip(meta["groups"], rows, strict=True)):
        name = f"{j:05d}.wav"
        direction = group["direction"]
        if not 0 <= direction < len(last):
            raise ValueError("Unexpected direction")
        if not group["spans"] or group["spans"][0][0] < previous_start:
            raise ValueError("Missing or unordered speech group")
        previous_start = group["spans"][0][0]
        for a,b in group["spans"]:
            if not last[direction] <= a < b <= meta["samples"]:
                raise ValueError("Unordered or overlapping speech in one direction")
            last[direction] = b
        if (group["path"] != name or row["path"] != name or row["model"] != LARGE_ID or
                group["sha256"] != row["sha256"] or sha256(folder / name) != row["sha256"] or
                row["samples"] != group["spans"][-1][1]-group["spans"][0][0]):
            raise ValueError("Mismatched decoder input")
        group["text"] = row["text"]
    return meta


def score(cache, key, meta):
    from lab.experiments.microphone_array.beam_timing import joint
    from lab.benchmarks.evaluate import diarization_scores
    from lab.experiments.microphone_array.spatial_meeting import reference
    from lab.experiments.microphone_array.spatial_score import compact, stream_errors
    from lab.metrics.metrics import error_counts
    ref = reference(cache, key)
    if ref["source_audio_sha256"] != meta["source"] or round(ref["duration"]*RATE) != meta["samples"]:
        raise ValueError("Wrong source")
    speakers = sorted({w["speaker"] for w in ref["words"]})
    refs = ["".join(w["text"] for w in ref["words"] if w["speaker"] == s) for s in speakers]
    streams = [""]*meta["directions"]
    activity, delivered = [], []
    missing = 0
    for group in meta["groups"]:
        i = group["direction"]
        spans = [dict(start=a/RATE, end=b/RATE, speaker=str(i)) for a,b in group["spans"]]
        activity.extend(spans)
        if compact(group["text"]):
            delivered.extend(spans)
            streams[i] += group["text"]
        else:
            missing += 1
    chronological = " ".join(group["text"] for group in meta["groups"])
    return dict(id=key, groups=len(meta["groups"]), empty=missing,
                joint=joint(ref, meta["groups"]),
                chronological=error_counts(ref["text"], chronological, True),
                before=diarization_scores(ref["turns"], activity, ref["duration"]),
                nonempty=diarization_scores(ref["turns"], delivered, ref["duration"]),
                cp=stream_errors(refs, streams))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--prepare", type=Path)
    actions.add_argument("--score", nargs=2, metavar=("CACHE", "CASE"))
    args = parser.parse_args()
    if args.prepare:
        prepare(args.prepare, args.folder)
    else:
        data = assemble(args.folder)
        if args.score:
            data = score(Path(args.score[0]), args.score[1], data)
        print(json.dumps(data, ensure_ascii=False, indent=2))
