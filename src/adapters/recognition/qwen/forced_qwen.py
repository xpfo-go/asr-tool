"""Local MLX timestamp inference on already recognized Chinese/English audio."""

import hashlib
import json
import math
import os
from pathlib import Path
from draft_archive import fingerprint as digest, letters
from qwen_mlx import SAMPLE_RATE

# Stable recording metadata uses the original ModelScope revision. Hub transport
# has a different commit for the identical set of files verified by MANIFEST.
ALIGN_ID = "mlx-community/Qwen3-ForcedAligner-0.6B-8bit@998b617c695f61865d444c62051fe51030acef6f"
MANIFEST = "8b08f2c8b9153afa232fccd5c4a62f65672bdc550f67b6cfa09de94c7fd84086"
FILES = ("chat_template.json", "config.json", "generation_config.json", "merges.txt",
         "model.safetensors", "model.safetensors.index.json", "preprocessor_config.json",
         "tokenizer_config.json", "vocab.json")


def load_aligner(directory):
    path = Path(directory).resolve(strict=True)
    hashes = {name: digest(path/name) for name in FILES}
    if hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() != MANIFEST:
        raise ValueError("Unexpected forced alignment weights or configuration")
    allowed = set(FILES) | {"README.md", ".gitattributes", "configuration.json"}
    if any(p.name not in allowed and not p.name.startswith(".") for p in path.iterdir()):
        raise ValueError("Use a dedicated local alignment model directory")
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    from mlx_audio.stt.utils import load_model
    model = load_model(path, strict=True)
    if model.config.model_type != "qwen3_forced_aligner" or model.config.timestamp_segment_time != 80:
        raise ValueError("Expected a forced aligner with 80 ms timestamps")
    return model


def align(model, audio, text):
    """Report local model times without silently clipping out-of-range spans."""
    if audio.ndim != 1 or not len(audio) or not letters(text):
        raise ValueError("Expected nonempty mono audio and a transcript")
    result = model.generate(audio=audio, text=text, language="Chinese")
    return [dict(text=item.text, start=item.start_time, end=item.end_time) for item in result.items]


def _timed_count(items, text, samples, *, allow_partial=False):
    """Reject corrupt sequences. Only a final token touching the cut may lack timing."""
    if not items or not letters(text) or samples <= 0:
        raise ValueError("Missing alignment")
    duration = samples / SAMPLE_RATE
    previous = 0
    count = len(items)
    tokens = []
    for index, item in enumerate(items):
        a, b = item["start"], item["end"]
        token = letters(item["text"])
        if not token or not math.isfinite(a) or not math.isfinite(b) or not previous <= a <= b:
            raise ValueError("Invalid alignment sequence")
        if b > duration + .080001 or a >= duration:
            if not (allow_partial and index > 0 and index == len(items)-1 and a <= duration):
                raise ValueError("Alignment outside waveform")
            count -= 1
        previous = b
        tokens.append(token)
    if "".join(tokens) != letters(text):
        raise ValueError("Alignment changed the recognized text")
    return count


def validated_times(items, text, samples):
    """Strict character starts for callers requiring complete alignment."""
    _timed_count(items, text, samples)
    return [item["start"] for item in items for _ in letters(item["text"])]


def playback_entry(items, text, a, b):
    """Absolute seek hints, never exact word durations. No clipping across groups."""
    if not letters(text):
        return dict(status="empty", tokens=[])
    try:
        count = _timed_count(items, text, b-a, allow_partial=True)
    except ValueError as exc:
        return dict(status="window_only", tokens=[], reason=str(exc))
    tokens = [dict(text=item["text"], start=a/SAMPLE_RATE+item["start"],
                   end=min(b/SAMPLE_RATE, a/SAMPLE_RATE+item["end"])) for item in items[:count]]
    if count < len(items):
        return dict(status="partial", tokens=tokens, untimed_suffix=items[-1]["text"])
    return dict(status="aligned", tokens=tokens)


def alignment_index(model, audio, windows, *, progress=None):
    """Return a separate seek index. Preserve every ASR window, including empty ones."""
    cursor = 0
    entries = []
    for i, window in enumerate(windows):
        a, b = round(window["start"]*SAMPLE_RATE), round(window["end"]*SAMPLE_RATE)
        if a != cursor or b <= a or b > len(audio) or b-a != window["samples"]:
            raise ValueError("Misaligned ASR window")
        cursor = b
        text = window["result"]["text"]
        try:
            items = align(model, audio[a:b], text) if letters(text) else []
            entry = playback_entry(items, text, a, b)
        except (RuntimeError, ValueError, TypeError, IndexError, OverflowError) as exc:
            # Keep good seek points on both sides of an unsupported utterance.
            entry = dict(status="window_only", tokens=[], reason=type(exc).__name__)
        entries.append(dict(window=i, **entry))
        if progress:
            progress("reviewing", i + 1, len(windows))
    if not entries or cursor != len(audio):
        raise ValueError("Incomplete ASR timeline")
    return dict(status="available", model=ALIGN_ID, resolution_seconds=.08, approximate=True,
                windows=entries)
