"""Offline endpoint-only ASR probe. Measures compute, never claims live latency."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import time

from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID, Q8_ID, decode_windows, transcript


def segments(records, samples):
    if not records or records[0].get("type") != "run_start" or records[-1].get("type") != "run_end":
        raise ValueError("Incomplete replay")
    if records[0]["sample_rate"] != 16000 or records[-1]["received_samples"] != len(samples):
        raise ValueError("Replay input length mismatch")
    cursor = 0
    identities = []
    ranges = []
    for event in records:
        if event["type"] != "provisional" or event.get("reason") != "endpoint":
            continue
        lo, hi = (round(event[k] * 16000) for k in ("start", "end"))
        if not cursor <= lo < hi <= len(samples) or any(samples[cursor:lo]):
            raise ValueError("Unverified endpoint coverage")
        cursor = hi
        identities.append(event["utterance_id"])
        ranges.append((lo, hi))
    if (any(samples[cursor:]) or identities != list(range(1, len(identities) + 1)) or
            identities != [e["utterance_id"] for e in records if e["type"] == "final"]):
        raise ValueError("Unverified final coverage")
    return ranges


def screen(folder, model, model_id, load_audio, mx, np, *, soft_limit, relative_pause=False):
    """Reuse identical intervals across schedules without consulting annotations."""
    from lab.experiments.dictation.mlx_live_probe import RATE, schedule
    settings = [(10, 8, False), (6, 8, False), (6, 4, False),
                (6, 4, True), (4, 4, True), (2, 4, True)]
    if soft_limit:
        settings = [(6, 4, True), (4, 4, True), (10, 4, True)]
    if relative_pause:
        settings = [(n, 4, True) for n in (2, 3, 4, 6)]
    paths = sorted(folder.glob("ali-*-full-dev.wav"))
    if not paths:
        raise ValueError("No meeting excerpts found")
    for wav in paths:
        digest = hashlib.sha256(wav.read_bytes()).hexdigest()
        audio = load_audio(str(wav), sr=RATE)
        mx.eval(audio)
        samples = np.asarray(audio)
        cache = {}
        for seconds, quiet, adaptive in settings:
            clips = []
            for start, end, final in schedule(samples, max_seconds=seconds,
                                              quiet_frames=quiet, adaptive=adaptive, soft_limit=soft_limit,
                                              relative_pause=relative_pause):
                if not final:
                    continue
                if (start, end) not in cache:
                    windows = decode_windows(model, audio[start:end], RATE, 10, 8192, mx.eval,
                                             language="Chinese")
                    cache[start, end] = transcript(windows)
                clips.append(dict(start=start / RATE, end=end / RATE, text=cache[start, end]))
            print(json.dumps(dict(id=wav.stem, audio_sha256=digest, model=model_id,
                                  max_seconds=seconds, quiet_frames=quiet, adaptive=adaptive,
                                  soft_limit=soft_limit, relative_pause=relative_pause,
                                  clips=clips), ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path, nargs="?")
    parser.add_argument("--soft-limit", action="store_true")
    parser.add_argument("--relative-pause", action="store_true")
    parser.add_argument("--screen", action="store_true")
    parser.add_argument("cases", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--language", choices=["Chinese", "auto"], help="Default auto for logs, Chinese for --screen")
    args = parser.parse_args()
    if args.screen and args.language == "auto":
        parser.error("Meeting screen requires Chinese final decoding")
    args.language = args.language or ("Chinese" if args.screen else "auto")
    if args.relative_pause and not args.screen:
        parser.error("--relative-pause requires --screen")
    if args.soft_limit and not args.screen:
        parser.error("--soft-limit requires --screen")
    if args.screen == bool(args.logs):
        parser.error("Provide either replay logs or --screen")
    with (args.model / "model.safetensors").open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    model_id = next((m for m in (LARGE_ID, Q8_ID) if m.endswith("#" + digest)), None)
    if args.screen and model_id != LARGE_ID:
        parser.error("Meeting screen requires 1.7B 8-bit")
    if not model_id:
        parser.error("Expected verified local 8-bit model")
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import mlx.core as mx
    import numpy as np
    from mlx_audio.stt.utils import load_audio, load_model
    model = load_model(str(args.model.resolve()))
    mx.eval(model.parameters())
    if args.screen:
        return screen(args.cases, model, model_id, load_audio, mx, np,
                      soft_limit=args.soft_limit, relative_pause=args.relative_pause)
    for path in sorted(args.logs.glob("ascend-*-mixed-dev.jsonl")):
        wav = args.cases / path.stem / "audio.wav"
        with wav.open("rb") as stream:
            fingerprint = hashlib.file_digest(stream, "sha256").hexdigest()
        data = path.read_bytes()
        records = [json.loads(line) for line in data.splitlines()]
        audio = load_audio(str(wav), sr=16000)
        mx.eval(audio)
        clips = []
        for start, end in segments(records, np.asarray(audio)):
            begin = time.monotonic()
            windows = decode_windows(model, audio[start:end], 16000, 10, 8192, mx.eval,
                                     language=None if args.language == "auto" else args.language)
            clips.append(dict(start=start / 16000, end=end / 16000, text=transcript(windows),
                              elapsed_seconds=time.monotonic() - begin))
        print(json.dumps(dict(id=path.stem, audio_sha256=fingerprint, model=model_id,
                              source_sha256=hashlib.sha256(data).hexdigest(), language=args.language,
                              clips=clips), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
