#!/usr/bin/env python3
"""Evaluation entry point for the optional local MLX decoder."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src/adapters/recognition/qwen"))
try:
    from qwen_mlx import (IncompleteGeneration, LARGE_ID, Q8_ID, decode_windows, main, publish,
                          transcript, validate_generation, vocabulary)
finally:
    sys.path.pop(0)

__all__ = [
    "IncompleteGeneration", "LARGE_ID", "Q8_ID", "decode_windows", "main", "publish",
    "transcript", "validate_generation", "vocabulary",
]

if __name__ == "__main__":
    # Match the file worker's reusable Metal buffer budget on Apple Silicon.
    import mlx.core as mx
    mx.set_cache_limit(256 * 1024**2)
    main(benchmark=True)
