"""Decode a closed segment together with the preceding segment for a causal comparison."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import time

from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID, decode_windows, transcript
from lab.experiments.dictation.mlx_live_probe import RATE, schedule


def ranges(samples, seconds):
    return [(lo, hi) for lo, hi, final in schedule(samples, adaptive=True, quiet_frames=4,
                                                   max_seconds=seconds, soft_limit=True) if final]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("model", type=Path)
    args = parser.parse_args()
    with (args.model/"model.safetensors").open("rb") as stream:
        if not LARGE_ID.endswith("#" + hashlib.file_digest(stream, "sha256").hexdigest()):
            parser.error("Expected Qwen3-ASR 1.7B 8-bit")
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import mlx.core as mx
    import numpy as np
    from mlx_audio.stt.utils import load_audio, load_model
    model = load_model(str(args.model.resolve()))
    mx.eval(model.parameters())
    for path in sorted(args.folder.glob("ali-*-full-dev.wav")):
        audio = load_audio(str(path), sr=RATE)
        mx.eval(audio)
        samples = np.asarray(audio)
        cache = {}
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        for seconds in (4, 6, 2):
            intervals = ranges(samples, seconds)
            for i, (start, end) in enumerate(intervals):
                before = intervals[i-1][0] if i else start
                for lo in (start, before):
                    if (lo, end) not in cache:
                        tick = time.monotonic()
                        text = transcript(decode_windows(model, audio[lo:end], RATE, 20, 8192, mx.eval,
                                                         language="Chinese"))
                        cache[lo, end] = text
                        print(json.dumps(dict(id=path.stem, sha256=digest, model=LARGE_ID, start=lo, end=end,
                                              text=text, elapsed=time.monotonic()-tick),
                                         ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
