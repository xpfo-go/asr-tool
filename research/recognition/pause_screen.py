"""Screen causal endpoint policies without decoding or excluding any source clip."""

import argparse
import json
from pathlib import Path

import numpy as np

from evaluation.benchmarks.live_evaluate import percentile
from evaluation.benchmarks.mixed_replay import RATE, cases
from research.dictation.mlx_live_probe import schedule
from evaluation.validation.provenance import sha256

STEP = 512
MODEL_SHA = "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3"


def probabilities(session, pcm):
    # Silero v6.2 OnnxWrapper, 16 kHz, one stream. Reset at file boundaries.
    state = np.zeros((2, 1, 128), dtype=np.float32)
    padded = np.pad(pcm, (64, -len(pcm) % STEP))
    for pos in range(0, len(pcm), STEP):
        block = padded[pos:pos+64+STEP]
        result, state = session.run(None, dict(input=block[None], state=state, sr=np.array(RATE, dtype=np.int64)))
        yield min(pos+STEP, len(pcm)), float(result.item())


def endpoints(scores, length, silence_ms, cap_seconds):
    # Hysteresis follows Silero's VADIterator. Close at detection time, without backdating.
    start = 0
    active = False
    quiet = None
    for end, probability in scores:
        if probability >= .5:
            active = True
            quiet = None
        elif probability < .35 and active and quiet is None:
            quiet = end
        paused = (probability < .35 and quiet is not None and end-quiet >= silence_ms*RATE/1000)
        if paused or end-start+STEP > cap_seconds*RATE or end == length:
            yield start/RATE, end/RATE
            start = end
            active = False
            quiet = None


def measure(words, ranges):
    waits = [max([0] + [b-w["end"] for a, b in ranges if a < w["end"] and b > w["start"]])
             for w in words]
    return dict(cuts=len(ranges), inside=sum(any(w["start"] < b < w["end"] for w in words) for a, b in ranges),
                late=sum(d > 2 for d in waits), over_1500ms=sum(d > 1.5 for d in waits),
                p95=percentile(waits, .95))


def screen(model):
    import onnxruntime as ort
    if sha256(model) != MODEL_SHA:
        raise ValueError("Expected Silero v6.2 ONNX")
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = opts.inter_op_num_threads = 1
    session = ort.InferenceSession(str(model), opts, providers=["CPUExecutionProvider"])
    for ref, original in cases():
        pcm = original.astype("float32") / 32768
        scores = list(probabilities(session, pcm))
        for cap in (10, 4, 2, 1.28):
            for delay in (64, 128, 224):
                intervals = list(endpoints(scores, len(pcm), delay, cap))
                yield dict(id=ref["id"], method="silero", cap=cap, pause_ms=delay,
                           **measure(ref["words"], intervals))
            for quiet in (4, 8):
                intervals = [(a/RATE, b/RATE) for a, b, final in schedule(
                    pcm, adaptive=quiet == 4, quiet_frames=quiet, max_seconds=cap) if final]
                yield dict(id=ref["id"], method="adaptive" if quiet == 4 else "fixed",
                           cap=cap, pause_ms=quiet*80, **measure(ref["words"], intervals))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    print(json.dumps(list(screen(parser.parse_args().model)), indent=2))
