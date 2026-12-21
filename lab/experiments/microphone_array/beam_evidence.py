"""Offline speech evidence on every separated direction, independent of transcripts."""

import argparse
from pathlib import Path

import numpy as np
import soundfile as sf

from lab.experiments.microphone_array.beam_detector import inputs
from lab.experiments.microphone_array.beam_levels import HOP
from lab.experiments.microphone_array.beam_vad import MODEL_SHA, STEP
from lab.validation.provenance import sha256
from lab.experiments.microphone_array.spatial_filter import BLOCK, separate, templates
from lab.experiments.microphone_array.spatial_meeting import CASES, OTHER_CASES, RATE


def probabilities(session, tracks):
    """One recurrent state per direction. Reset at the start of each recording."""
    if (tracks.ndim != 2 or len(tracks) not in range(2, 7) or tracks.shape[1] < HOP
            or not np.isfinite(tracks).all() or tracks.dtype != np.float32 or HOP != 2*STEP):
        raise ValueError("Expected finite float32 beam audio")
    n = tracks.shape[1]//HOP
    padded = np.pad(tracks[:, :n*HOP], ((0, 0), (64, 0)))
    sr = np.array(RATE, dtype=np.int64)
    state = np.zeros((2, len(tracks), 128), dtype=np.float32)
    values = np.empty((n*2, len(tracks)), dtype=np.float32)
    for i in range(n*2):
        block = padded[:, i*STEP:(i+1)*STEP+64]
        result, state = session.run(None, dict(input=block, state=state, sr=sr))
        if result.shape != (len(tracks), 1) or state.shape != (2, len(tracks), 128):
            raise ValueError("Unexpected recurrent model output")
        values[i] = result[:, 0]
    if not np.isfinite(values).all() or values.min() < 0 or values.max() > 1:
        raise ValueError("Invalid speech likelihood")
    return values.reshape(n, 2, -1).mean(axis=1)


def measure(cache, key, session, output):
    ref, levels, scores = inputs(cache, key)
    source = cache/"spatial-dev"/("" if key in CASES else "others")/(key+".wav")
    fingerprint = sha256(source)
    if fingerprint != ref["source_audio_sha256"]:
        raise ValueError("Wrong microphone source")
    cov = templates(source, scores)
    with sf.SoundFile(source) as stream:
        if stream.channels != 8 or stream.samplerate != RATE or stream.frames != round(ref["duration"]*RATE):
            raise ValueError("Wrong recording geometry")
        tracks = np.empty((len(cov), stream.frames), dtype=np.float32)
        start = 0
        for block in stream.blocks(blocksize=BLOCK*16, dtype="float32"):
            tracks[:, start:start+len(block)] = separate(block, cov)
            start += len(block)
    if start != tracks.shape[1] or sha256(source) != fingerprint:
        raise ValueError("Incomplete or modified input")
    energy = np.sqrt(np.mean(tracks[:, :len(levels)*HOP].reshape(len(cov), -1, HOP)**2, axis=2)).T
    if not np.allclose(energy, levels, rtol=1e-5, atol=1e-9):
        raise ValueError("Direction levels differ from the original detector")
    # Fixed whole-recording gain per direction. Do not boost only suspected weak regions.
    scale = .05 / np.maximum(np.percentile(levels, 95, axis=0), 1e-6)
    tracks *= scale[:, None].astype(np.float32)
    np.clip(tracks, -1, 1, out=tracks)
    speech = probabilities(session, tracks)
    with (output/(key+".npz")).open("xb") as stream:
        np.savez(stream, source=fingerprint, model=MODEL_SHA, speech=speech, scale=scale)
    print(key, len(speech), speech.mean(axis=0), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "model", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("keys", nargs="+", choices=CASES+OTHER_CASES)
    args = parser.parse_args()
    if sha256(args.model) != MODEL_SHA or len(set(args.keys)) != len(args.keys):
        parser.error("Unexpected Silero model or repeated meeting")
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    engine = ort.InferenceSession(str(args.model), options, providers=["CPUExecutionProvider"])
    args.output.mkdir()
    for key in args.keys:
        measure(args.cache, key, engine, args.output)
