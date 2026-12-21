"""Experimental local Mandarin draft for stationary multi-person, eight-channel 16 kHz audio."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import soundfile as sf

from lab.experiments.microphone_array.beam_transcript import assemble, prepare
from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID, publish
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_meeting import RATE


def draft(meta):
    """Preserve exact source ranges and uncertainty without claiming named identity."""
    segments = []
    for group in meta["groups"]:
        regions = [dict(start=a/RATE, end=b/RATE) for a,b in group["spans"]]
        segments.append(dict(start=regions[0]["start"], end=regions[-1]["end"],
                             direction=group["direction"]+1, regions=regions,
                             separated=group["separated"], text=group["text"],
                             needs_review=True))
    segments.sort(key=lambda g: (g["start"], g["direction"]))
    if not any(s["text"].strip() for s in segments):
        raise ValueError("No transcript")
    return dict(model=LARGE_ID, language_hint="Chinese", source_sha256=meta["source"],
                duration=meta["samples"]/RATE, sample_rate=RATE, timing="activity_intervals",
                estimated_directions=meta["directions"], count_provided=meta.get("count_provided", False),
                speaker_identity_verified=False,
                segments=segments, text="\n".join(f'方向 {s["direction"]}　{s["text"]}' for s in segments))


def add_playback(result, meta, folder, python, align_model):
    from lab.experiments.microphone_array.beam_align import playback_index
    destination = folder.parent/"alignment"
    command = [str(python), str(Path(__file__).with_name("beam_align.py")),
               str(align_model), str(destination), str(folder)]
    subprocess.run(command, check=True, stdout=sys.stderr)
    for group, segment in zip(meta["groups"], result["segments"], strict=True):
        if (group["direction"]+1 != segment["direction"] or group["text"] != segment["text"]
                or group["spans"][0][0]/RATE != segment["start"]):
            raise ValueError("Segment order changed")
    with (destination/(folder.name+".jsonl")).open() as stream:
        result["playback"] = playback_index(meta["groups"], map(json.loads, stream),
                                            sha256(folder/"decode.jsonl"))


def transcribe(wav, output, python, model, count=None, *, align_model=None, reading_view=False):
    if os.path.lexists(output):
        raise FileExistsError(output)
    if reading_view and align_model is None:
        raise ValueError("Reading view requires an alignment model")
    if not wav.is_file() or not python.is_file() or not model.is_dir():
        raise ValueError("Expected local source, interpreter and model")
    with sf.SoundFile(wav) as audio:
        if audio.channels != 8 or audio.samplerate != RATE or audio.frames < 16*8192:
            raise ValueError("Expected 8 microphones, 16 kHz and at least 8.192 seconds")
    if not LARGE_ID.endswith("#" + sha256(model/"model.safetensors")):
        raise ValueError("Expected verified 1.7B 8-bit model")
    with tempfile.TemporaryDirectory(prefix="array-draft-") as tmp:
        folder = Path(tmp)/"tracks"
        print("Estimating directions and grouping speech", file=sys.stderr)
        prepare(wav, folder, count)
        print("Transcribing speech groups", file=sys.stderr)
        command = [str(python), str(Path(__file__).with_name("spatial_decode.py")), str(folder), str(model)]
        with (folder/"decode.jsonl").open("x") as log:
            subprocess.run(command, check=True, stdout=log)
        meta = assemble(folder)
        result = draft(meta)
        if align_model is not None:
            try:
                add_playback(result, meta, folder, python, align_model)
            except (OSError, ValueError, subprocess.CalledProcessError) as exc:
                print(f"Playback index unavailable: {exc}", file=sys.stderr)
                result["playback"] = {"status": "unavailable", "error": type(exc).__name__}
        if reading_view:
            from lab.experiments.microphone_array.beam_turns import reading_order
            try:
                result["reading"] = reading_order(result)
            except ValueError as exc:
                print(f"Reading view unavailable: {exc}", file=sys.stderr)
                result["reading"] = dict(status="unavailable", reason=str(exc))
        if sha256(wav) != result["source_sha256"]:
            raise ValueError("Source changed during transcription")
        publish(output, json.dumps(result, indent=2, ensure_ascii=False)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("-o", "--output", required=True, type=Path)
    parser.add_argument("--python", type=Path, required=True, help="Local MLX Audio Python interpreter")
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--align-model", type=Path, help="Optional local Qwen3-ForcedAligner 8-bit directory")
    parser.add_argument("--reading-view", action="store_true",
                        help="Add a separate chronological reading view for four aligned directions")
    parser.add_argument("--directions", type=int, choices=range(2, 7), help="Known count of stationary speech sources")
    args = parser.parse_args()
    try:
        transcribe(args.audio, args.output, args.python, args.model.resolve(), args.directions,
                   align_model=args.align_model, reading_view=args.reading_view)
    except FileExistsError:
        parser.error(f"Refusing to overwrite {args.output}")
    except (OSError, ValueError, sf.LibsndfileError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
