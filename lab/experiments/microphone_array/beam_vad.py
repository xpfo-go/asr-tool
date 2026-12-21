"""Optional offline Silero speech evidence from the first microphone."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.ndimage import maximum_filter1d

from lab.experiments.microphone_array.beam_levels import HOP
from lab.experiments.recognition.pause_screen import MODEL_SHA, STEP, probabilities
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_meeting import CASES, OTHER_CASES, RATE, reference


def pool(values, samples):
    """Average the two 32 ms observations in each 64 ms direction frame."""
    values = np.asarray(values, dtype=np.float32)
    if (HOP != 2*STEP or samples < HOP or values.shape != ((samples+STEP-1)//STEP,)
            or not np.isfinite(values).all() or np.any((values < 0) | (values > 1))):
        raise ValueError("Invalid speech observations")
    return values[:2*(samples//HOP)].reshape(-1, 2).mean(axis=1)


def measure(cache, model, output):
    import onnxruntime as ort
    if sha256(model) != MODEL_SHA:
        raise ValueError("Expected Silero v6.2 ONNX")
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = opts.inter_op_num_threads = 1
    session = ort.InferenceSession(str(model), opts, providers=["CPUExecutionProvider"])
    output.mkdir()
    for key in CASES + OTHER_CASES:
        ref = reference(cache, key)
        folder = cache / "spatial-dev"
        wav = (folder if key in CASES else folder/"others") / (key+".wav")
        source = sha256(wav)
        if source != ref["source_audio_sha256"]:
            raise ValueError("Unexpected audio")
        with sf.SoundFile(wav) as stream:
            if stream.channels != 8 or stream.samplerate != RATE or stream.frames != round(ref["duration"]*RATE):
                raise ValueError("Invalid microphone recording")
            pcm = np.concatenate([x[:, 0].copy() for x in stream.blocks(blocksize=RATE*10, dtype="float32")])
        values = pool([p for _, p in probabilities(session, pcm)], len(pcm))
        np.savez(output/(key+".npz"), source=source, model=MODEL_SHA, speech=values)
        print(key, len(values), flush=True)


def trim(mask, adaptive, speech, *, width=5):
    """Keep all predicted directions if any beam or the first microphone supports speech."""
    if (mask.ndim != 2 or adaptive.shape != mask.shape or mask.dtype != bool
            or adaptive.dtype != bool or speech.shape != (len(mask),)
            or not np.isfinite(speech).all() or np.any((speech < 0) | (speech > 1))
            or width < 1 or width % 2 != 1):
        raise ValueError("Invalid activity or speech observations")
    keep = adaptive.any(axis=1) | (maximum_filter1d(speech, width) >= .35)
    return mask & keep[:, None]


def screen(cache, original, observations, output):
    from lab.experiments.microphone_array.beam_activity import exact_error, timeline
    from lab.experiments.microphone_array.beam_detector import folds
    from lab.benchmarks.evaluate import diarization_scores
    from lab.experiments.microphone_array.spatial_activity import turns

    output.mkdir()
    for train, test in folds(by_room=True):
        for key in test:
            ref = reference(cache, key)
            source = ref["source_audio_sha256"]
            samples = round(ref["duration"] * RATE)
            with np.load(original/(key+".npz")) as data, np.load(observations/(key+".npz")) as vad:
                if (data["source"].item() != source or vad["source"].item() != source
                        or vad["model"].item() != MODEL_SHA or not data["calibrated"].item()
                        or not data["by_room"].item() or set(data["train"]) != set(train)
                        or "vad" in data or len(data["learned"]) != samples//HOP):
                    raise ValueError("Expected original room split and matching microphone")
                mask, old, speech = data["learned"], data["adaptive"], vad["speech"]
            grid = timeline(ref["turns"], samples, HOP)
            labels, durations, indices = grid
            choices = {"original": mask, "mic_only": mask & (maximum_filter1d(speech, 9) >= .35)[:, None],
                       "adaptive_only": mask & old.any(axis=1, keepdims=True),
                       "wide": trim(mask, old, speech, width=9), "learned": trim(mask, old, speech)}
            for mode, pred in choices.items():
                metrics = exact_error(grid, pred)
                silence = float((durations * ~labels.any(axis=1) * pred[indices].sum(axis=1)).sum())
                if mode == "learned":
                    check = diarization_scores(ref["turns"], turns(pred, samples, HOP), samples/RATE)
                    if any(abs(value-check[k]) > 1e-6 for k, value in metrics.items()):
                        raise ValueError("Trimmed DER differs from pyannote")
                    np.savez(output/(key+".npz"), source=source, train=train, by_room=True,
                             calibrated=True, vad=MODEL_SHA, learned=pred, adaptive=old)
                print(json.dumps(dict(id=key, mode=mode, silence=silence, **metrics)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("observations", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--model", type=Path)
    action.add_argument("--screen", type=Path, help="Room-held-out detector output")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.model and args.output is None:
        measure(args.cache, args.model, args.observations)
    elif args.screen and args.output:
        screen(args.cache, args.screen, args.observations, args.output)
    else:
        parser.error("Supply --output only when using --screen")
