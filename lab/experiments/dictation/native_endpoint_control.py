"""Decode the native endpoint schedule with Mandarin Qwen, verifying every source interval."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID, decode_windows, transcript


def schedule(records, size):
    endpoints = [r for r in records if r["type"] == "provisional" and r["reason"] == "endpoint"]
    if not endpoints or records[-1]["type"] != "run_end" or records[-1]["received_samples"] != size:
        raise ValueError("Incomplete native replay")
    cursor = 0
    intervals = []
    for i, event in enumerate(endpoints, 1):
        a,b = (round(event[k]*16000) for k in ("start", "end"))
        if event["utterance_id"] != i or not cursor == a < b <= size or b-a > 320000:
            raise ValueError("Unexpected endpoint schedule")
        intervals.append((a,b))
        cursor = b
    if cursor != size:
        raise ValueError("Missing tail")
    return intervals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("logs", type=Path)
    parser.add_argument("model", type=Path)
    args = parser.parse_args()
    with (args.model/"model.safetensors").open("rb") as stream:
        if not LARGE_ID.endswith("#" + hashlib.file_digest(stream, "sha256").hexdigest()):
            parser.error("Expected Qwen3-ASR 1.7B 8-bit")
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import mlx.core as mx
    from mlx_audio.stt.utils import load_audio, load_model
    model = load_model(str(args.model.resolve()))
    mx.eval(model.parameters())
    for path in sorted(args.folder.glob("ali-*-full-dev.wav")):
        data = (args.logs/(path.stem+".jsonl")).read_bytes()
        audio = load_audio(str(path), sr=16000)
        mx.eval(audio)
        intervals = schedule(list(map(json.loads, data.splitlines())), len(audio))
        clips = []
        for a,b in intervals:
            words = decode_windows(model, audio[a:b], 16000, 20, 8192, mx.eval, language="Chinese")
            clips.append(dict(start=a/16000, end=b/16000, text=transcript(words)))
        print(json.dumps(dict(id=path.stem, model=LARGE_ID, log_sha256=hashlib.sha256(data).hexdigest(),
                              audio_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), clips=clips),
                         ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
