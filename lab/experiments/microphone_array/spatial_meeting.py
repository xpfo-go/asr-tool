"""Offline eight-channel AliMeeting development probes, with separate scoring."""

import argparse
import json
from pathlib import Path
import shutil
import tarfile
import tempfile

import numpy as np
import soundfile as sf

from lab.validation.provenance import sha256, validate_case

CASES = ("R8001_M8004_MS801", "R8007_M8010_MS803", "R8009_M8018_MS809")
OTHER_CASES = ("R8007_M8011_MS806", "R8009_M8019_MS810", "R8009_M8020_MS810")
RATE = 16000


def reference(cache, key):
    if key not in CASES + OTHER_CASES:
        raise ValueError("Expected fixed dev case")
    case = cache / "cases" / f"ali-{key}-full-dev"
    ref = json.loads((case / "reference.json").read_text())
    pinned = json.loads((cache / "ali-manual-selection.json").read_text())["reference_checksums"]
    validate_case(case, ref, pinned[case.name])
    if ref["recording"] != key or ref["split"] != "dev" or ref["source_channels"] != 8:
        raise ValueError("Unexpected recording")
    return ref


def extract(cache, folder, cases=CASES):
    refs = {f"Eval_Ali/Eval_Ali_far/audio_dir/{k}.wav": reference(cache, k) for k in cases}
    archive = cache / "sources" / "Eval_Ali.tar.gz"
    if {r["source_sha256"] for r in refs.values()} != {sha256(archive)}:
        raise ValueError("Unexpected archive")
    folder.mkdir()
    with tempfile.TemporaryDirectory(dir=folder) as temp, tarfile.open(archive, "r|gz") as tar:
        seen = set()
        for member in tar:
            if member.name not in refs:
                continue
            if member.name in seen or not member.isfile():
                raise ValueError("Duplicate or invalid member")
            seen.add(member.name)
            ref = refs[member.name]
            wav = Path(temp) / (ref["recording"] + ".wav")
            with tar.extractfile(member) as src, wav.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if sha256(wav) != ref["source_audio_sha256"]:
                raise ValueError("Source audio checksum mismatch")
            print(wav.name, sf.info(wav).frames, flush=True)
        if seen != set(refs):
            raise ValueError("Missing recording")
        for wav in Path(temp).glob("*.wav"):
            wav.rename(folder / wav.name)


def select(words, *, followup=False):
    """Controlled excerpt selection, never an online boundary detector."""
    runs, end = [], -1
    for word in sorted(words, key=lambda w: w["start"]):
        if word["start"] > end + .10:
            runs.append([])
        runs[-1].append(word)
        end = max(end, word["end"])
    buckets = {1: [], 2: [], 3: []}
    for run in runs:
        start, end = run[0]["start"], max(w["end"] for w in run)
        if not 4 < end - start < 18:
            continue
        speakers = sorted({w["speaker"] for w in run})
        active = np.zeros((len(speakers), round((end - start) * 100)), bool)
        for w in run:
            active[speakers.index(w["speaker"]), round((w["start"] - start)*100):round((w["end"] - start)*100)] = True
        count = active.sum(axis=0)
        peak = int(count.max())
        if peak in buckets:
            buckets[peak].append((int((count == peak).sum()), start, end, run))
    for peak, options in buckets.items():
        subset = slice(2, 6) if followup else slice(0, 2)
        for length, start, end, run in sorted(options, key=lambda t: -t[0])[subset]:
            yield dict(peak=peak, start=start, end=end, peak_seconds=length/100, words=run)


def prepare(cache, folder, out, *, followup=False, gated=False):
    from lab.experiments.microphone_array.spatial_filter import directions, templates, separate, restrict
    out.mkdir()
    clips = []
    for key in CASES:
        ref = reference(cache, key)
        wav = folder / (key + ".wav")
        if sha256(wav) != ref["source_audio_sha256"]:
            raise ValueError("Source audio checksum mismatch")
        count = len({w["speaker"] for w in ref["words"]})
        scores = directions(wav, count)
        cov = templates(wav, scores)
        grid_path = out / (key + ".npy")
        np.save(grid_path, scores)
        fingerprint = sha256(grid_path)
        with sf.SoundFile(wav) as stream:
            for i, clip in enumerate(select(ref["words"], followup=followup)):
                lo, hi = (round(clip[k] * RATE) for k in ("start", "end"))
                stream.seek(lo)
                audio = stream.read(hi-lo, dtype="float32")
                if len(audio) != hi-lo:
                    raise ValueError("Truncated excerpt")
                clip["id"] = f"{key}-{i}"
                clip["scores_sha256"] = fingerprint
                clip["tracks"] = []
                beams = separate(audio, cov)
                if gated:
                    clip["gated"] = True
                    beams = restrict(beams, scores, lo)
                tracks = [audio[:, 0], *beams]
                for j, track in enumerate(tracks):
                    if not np.isfinite(track).all():
                        raise ValueError("Non-finite output")
                    dest = out / f"{key}-{i}-{j}.wav"
                    sf.write(dest, track, RATE, subtype="FLOAT")
                    clip["tracks"].append(dict(path=dest.name, sha256=sha256(dest),
                                               rms=float(np.mean(track**2)**.5)))
                clips.append(clip)
                print(clip["id"], clip["peak"], lo/RATE, hi/RATE, flush=True)
    (out / "clips.json").write_text(json.dumps(clips, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--prepare", type=Path)
    parser.add_argument("--followup", action="store_true")
    parser.add_argument("--gated", action="store_true")
    parser.add_argument("--other", action="store_true", help="Extract additional continuous dev cases")
    args = parser.parse_args()
    if args.prepare and args.other:
        parser.error("--other applies to extraction only")
    if args.prepare:
        prepare(args.cache, args.folder, args.prepare, followup=args.followup, gated=args.gated)
    else:
        extract(args.cache, args.folder, OTHER_CASES if args.other else CASES)
