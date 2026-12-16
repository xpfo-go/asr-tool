#!/usr/bin/env python3
"""Developer-only Qwen3-ASR MLX adapter for the shared evaluation harness."""

import argparse
import json
import sys
import time
from pathlib import Path

MODEL_ID = (
    "mlx-community/Qwen3-ASR-0.6B-4bit"
    "@70ccd0ba0c24b0c78efc313ce81c1c78c64a3dd7"
)
MAX_TOKENS = 8192
SAMPLE_RATE = 16000
WINDOW_SECONDS = 20


def validate_generation(result, max_tokens):
    if len(result.segments) != 1 or result.generation_tokens >= max_tokens:
        raise ValueError("Cannot verify complete generation for this recording")


def decode_windows(model, audio, sample_rate, window_seconds, max_tokens, evaluate):
    window_samples = sample_rate * window_seconds
    windows = []
    for begin in range(0, len(audio), window_samples):
        end = min(begin + window_samples, len(audio))
        result = model.generate(audio[begin:end], language=None, temperature=0.0,
                                verbose=False, max_tokens=max_tokens)
        evaluate(result.text)
        validate_generation(result, max_tokens)
        windows.append({
            "start": begin / sample_rate,
            "end": end / sample_rate,
            "samples": end - begin,
            "generation_tokens": result.generation_tokens,
            "result": {"text": result.text, "lang": sorted(set(result.language or []))},
        })
    return windows


def main():
    import mlx.core as mx
    from mlx_audio.stt.utils import load_audio, load_model

    parser = argparse.ArgumentParser()
    parser.add_argument("audio", type=Path)
    parser.add_argument("-m", "--model-dir", type=Path, required=True)
    parser.add_argument("-f", "--format", choices=["json"], required=True)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--no-speakers", action="store_true")
    args = parser.parse_args()

    if not args.no_speakers:
        parser.error("Qwen3-ASR MLX candidate has no verified speaker timestamps")

    model_started = time.monotonic()
    model = load_model(str(args.model_dir))
    mx.eval(model.parameters())
    model_load_seconds = time.monotonic() - model_started

    audio = load_audio(str(args.audio), sr=SAMPLE_RATE)
    duration = len(audio) / SAMPLE_RATE
    transcription_started = time.monotonic()
    windows = decode_windows(model, audio, SAMPLE_RATE, WINDOW_SECONDS, MAX_TOKENS, mx.eval)
    elapsed_seconds = time.monotonic() - transcription_started

    output = {
        "duration": duration,
        "model": MODEL_ID,
        "settings": {
            "backend": "mlx",
            "model_load_seconds": model_load_seconds,
            "elapsed_seconds": elapsed_seconds,
            "language": "auto",
            "window_policy": "fixed_nonoverlapping",
            "window_seconds": WINDOW_SECONDS,
            "max_tokens": MAX_TOKENS,
            "temperature": 0,
        },
        "windows": windows,
    }
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    print(
        f"mlx_model_load_seconds={model_load_seconds:.3f} "
        f"mlx_inference_seconds={elapsed_seconds:.3f} "
        f"mlx_peak_memory_bytes={mx.get_peak_memory()}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
