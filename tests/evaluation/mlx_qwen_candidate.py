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


def validate_generation(result, max_tokens):
    if len(result.segments) != 1 or result.generation_tokens >= max_tokens:
        raise ValueError("Cannot verify complete generation for this recording")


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

    audio = load_audio(str(args.audio), sr=16000)
    duration = len(audio) / 16000
    transcription_started = time.monotonic()
    result = model.generate(audio, language=None, temperature=0.0, verbose=False,
                            max_tokens=MAX_TOKENS)
    mx.eval(result.text)
    validate_generation(result, MAX_TOKENS)
    elapsed_seconds = time.monotonic() - transcription_started
    segment_languages = sorted(set(result.language or []))

    output = {
        "duration": duration,
        "model": MODEL_ID,
        "settings": {
            "backend": "mlx",
            "model_load_seconds": model_load_seconds,
            "elapsed_seconds": elapsed_seconds,
            "language": "auto",
            "chunk_duration_seconds": 1200,
            "max_tokens": MAX_TOKENS,
            "generation_tokens": result.generation_tokens,
            "temperature": 0,
        },
        "windows": [
            {
                "start": 0.0,
                "end": duration,
                "samples": len(audio),
                "result": {"text": result.text, "lang": segment_languages},
            }
        ],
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
