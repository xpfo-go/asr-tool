"""Re-decode disputed phrases from full spatial audio. No annotations or text prompts."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from lab.experiments.microphone_array.beam_align import checked_rows, validated_times
from lab.experiments.microphone_array.beam_phrases import occurrences
from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import separate, templates
from lab.experiments.microphone_array.spatial_meeting import RATE
from lab.experiments.microphone_array.spatial_score import compact

PADS = (.75, 1.5, 3.)


def windows(start, samples):
    pos = round(start*RATE)
    if not 0 <= pos < samples:
        raise ValueError("Invalid onset")
    for pad in PADS:
        yield max(0, pos-round(pad*RATE)), min(samples, pos+round((pad+1)*RATE))


def prepare(source, grid, changes, output):
    manifest = json.loads((grid.parent/"manifest.json").read_text())
    records = json.loads(changes.read_text())
    if (sha256(source) != records["source"] or not manifest["estimate"] or not manifest["energy_filter"]
            or sha256(grid) != manifest[grid.name] or source.stem != grid.stem):
        raise ValueError("Mismatched direction grid or source")
    cov = templates(source, np.load(grid))
    clips = []
    output.mkdir()
    with sf.SoundFile(source) as audio:
        if audio.samplerate != RATE or audio.channels != 8:
            raise ValueError("Expected 16 kHz array")
        for i, row in enumerate(records["items"]):
            direction = row["direction"]
            if direction not in range(len(cov)):
                raise ValueError("Unknown direction")
            for start, end in windows(row["start"], audio.frames):
                audio.seek(start)
                track = separate(audio.read(end-start, dtype="float32"), cov)[direction]
                path = output/f"{len(clips):05d}.wav"
                sf.write(path, track, RATE, subtype="FLOAT")
                clips.append(dict(item=i, start=start, end=end, path=path.name, sha256=sha256(path)))
    if sha256(source) != records["source"] or json.loads(changes.read_text()) != records:
        raise ValueError("Source changed")
    with (output/"clips.json").open("x") as f:
        json.dump(dict(source=records["source"], changes=sha256(changes), clips=clips), f)


def support(row, text, starts, start):
    if len(starts) != len(compact(text)):
        raise ValueError("Invalid character times")
    return any(category == row["category"] and m.group() == row["phrase"]
               and abs(start+starts[m.start()]-row["start"]) <= .5
               for category, m in occurrences(compact(text)))


def report(changes, folder, alignments):
    manifest = json.loads((folder/"clips.json").read_text())
    records = json.loads(changes.read_text())
    if sha256(changes) != manifest["changes"] or manifest["source"] != records["source"]:
        raise ValueError("Different comparison")
    log = folder/"decode.jsonl"
    groups = list(map(json.loads, log.read_text().splitlines()))
    aligned = map(json.loads, alignments.read_text().splitlines())
    rows = checked_rows(groups, aligned, sha256(log))
    result = [dict(item=i, direction=r["direction"], side=r["side"], phrase=r["phrase"],
                   start=r["start"], probes=[]) for i, r in enumerate(records["items"])]
    for j, (clip, (group, tokens)) in enumerate(zip(manifest["clips"], rows, strict=True)):
        if (clip["item"] != j//len(PADS) or clip["path"] != group["path"] or group["model"] != LARGE_ID
                or clip["sha256"] != group["sha256"] or sha256(folder/clip["path"]) != clip["sha256"]
                or group["samples"] != clip["end"]-clip["start"]):
            raise ValueError("Mismatched probe")
        i = clip["item"]
        try:
            times = validated_times(tokens, group["text"], group["samples"])
        except ValueError:
            matched = None
        else:
            matched = support(records["items"][i], group["text"], times, clip["start"]/RATE)
        result[i]["probes"].append(dict(path=clip["path"], text=group["text"], matched=matched))
    if any(len(x["probes"]) != len(PADS) for x in result):
        raise ValueError("Incomplete probes")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("changes", type=Path)
    parser.add_argument("folder", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", type=Path, nargs=2, metavar=("WAV", "GRID"))
    mode.add_argument("--report", type=Path, metavar="ALIGNMENTS")
    args = parser.parse_args()
    if args.prepare:
        prepare(*args.prepare, args.changes, args.folder)
    else:
        print(json.dumps(report(args.changes, args.folder, args.report), ensure_ascii=False, indent=2))
