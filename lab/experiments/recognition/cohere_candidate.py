"""Raw Cohere Transcribe 2 MLX adapter. Read one mono WAV and never open a reference."""

import argparse
import json
import os
from pathlib import Path
import time
import wave


class CheckedTokenizer:
    """The pinned MLX runtime calls decode once per generated chunk, before alignment."""
    def __init__(self, tokenizer, budget):
        self.inner = tokenizer
        self.budget = budget

    def __getattr__(self, key):
        return getattr(self.inner, key)

    def decode(self, ids, **kwargs):
        if len(ids) >= self.budget:
            raise ValueError("Cohere chunk exhausted its token budget")
        return self.inner.decode(ids, **kwargs)


def segments(result, duration):
    parts = result.segments
    # Match mlx-audio's language-dependent joining exactly, including empty chunks.
    for sep in ("", " "):
        if sep.join(part["text"] for part in parts) == result.text:
            break
    else:
        raise ValueError("Cohere chunks do not reconstruct the original text")
    previous = 0
    for i, part in enumerate(parts):
        if part["start"] != previous or not previous < part["end"] <= duration:
            raise ValueError("Non-contiguous Cohere audio")
        previous = part["end"]
        yield dict(part, text=(sep if i else "") + part["text"], speaker=None)
    if previous != duration:
        raise ValueError("Incomplete Cohere audio")


def alignment_counts(parts, duration, result):
    words = [word for part in parts for word in part["words"]]
    previous = 0
    for word in words:
        if not previous <= word["start"] < word["end"] <= duration + .02:
            raise ValueError("Invalid word alignment interval")
        previous = word["start"]
    missed = len(result.unaligned_words or [])
    total = len(words) + missed
    return dict(aligned_words=len(words), unaligned_words=missed,
                alignment_coverage=len(words) / total if total else None, alignment_error=result.alignment_error)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("audio", type=Path)
    parser.add_argument("-m", type=Path, required=True)
    parser.add_argument("-o", type=Path, required=True)
    parser.add_argument("-f", choices=["json"])
    parser.add_argument("--no-speakers", action="store_true", required=True)
    parser.add_argument("--language", default="zh", choices=["zh", "auto", "en"])
    parser.add_argument("--word-timestamps", action="store_true")
    parser.add_argument("--warm-runs", type=int, default=0)
    args = parser.parse_args()
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    import mlx.core as mx
    import numpy as np
    from mlx_audio.stt.utils import load_model

    mx.set_cache_limit(256 * 1024**2)
    with wave.open(str(args.audio)) as stream:
        if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) != (1, 2, 16000):
            raise ValueError("Expected mono PCM16 at 16 kHz")
        data = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")
        if not data.size or data.size != stream.getnframes():
            raise ValueError("Truncated WAV")
    waveform = mx.array(data.astype(np.float32) / 32768)
    duration = len(data) / 16000
    started = time.perf_counter()
    model = load_model(str(args.m))
    mx.eval(model.parameters())
    settings = dict(backend="mlx", requested_backend="auto",
                    selected_backend="metal" if mx.default_device().type == mx.gpu else "cpu",
                    model_load_seconds=time.perf_counter() - started,
                    language=args.language, transcript_mode="verbatim", window_seconds=35,
                    window_policy="quiet", word_timestamps=args.word_timestamps, warm_seconds=[])

    limit = min(1024, model.config.decoder_config.get("max_position_embeddings", 4096)
                - len(model.prompt_tokens(args.language, "verbatim")))
    model._tokenizer = CheckedTokenizer(model._tokenizer, limit)

    def decode():
        start = time.perf_counter()
        result = model.generate(waveform, language=args.language, transcript_mode="verbatim",
                                word_timestamps=args.word_timestamps, max_tokens=1024)
        elapsed = time.perf_counter() - start
        return result, elapsed

    first, settings["elapsed_seconds"] = decode()
    for _ in range(args.warm_runs):
        other, elapsed = decode()
        if other.text != first.text:
            raise ValueError("Text changed on warm replay")
        settings["warm_seconds"].append(elapsed)
    parts = list(segments(first, duration))
    settings["mlx_peak_bytes"] = mx.get_peak_memory()
    if args.word_timestamps:
        settings.update(alignment_counts(parts, duration, first))
    result = dict(model="cohere-2b-q8", text=first.text, language=args.language,
                  duration=duration, segments=parts, decoding_settings=settings)
    with args.o.open("x") as out:
        json.dump(result, out, ensure_ascii=False, allow_nan=False)


if __name__ == "__main__":
    main()
