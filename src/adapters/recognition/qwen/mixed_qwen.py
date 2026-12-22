#!/usr/bin/env python3
"""Optional offline mixed Chinese/English review. Writes an auditable JSON draft."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from draft_archive import attach_archive, fingerprint as digest, milliseconds
from qwen_mlx import (LARGE_HASH, LARGE_ID, MAX_TOKENS, Q8_HASH, Q8_ID, SAMPLE_RATE, decode_windows,
                      publish, transcript)


def scripts(text):
    return len(re.findall(r"[一-鿿]", text)), len(re.findall(r"[A-Za-z]+", text))


def choose(primary, alternate):
    """Use only model evidence. Keep the primary if there is no clear disagreement."""
    han, latin = scripts(primary)
    other_han, other_latin = scripts(alternate)
    if other_han >= 12 and other_latin >= 3:
        if not han:
            return alternate, "missing_han"
        if not latin:
            return alternate, "missing_latin"
    return primary, None


def review(primary, second_pass, *, same_model=False):
    """The second pass sees only the exact audio range under review."""
    if primary["model"] != LARGE_ID or primary["settings"]["language"] != "auto":
        raise ValueError("Expected automatic 1.7B decoding")
    parts, checks = [], []
    cursor = 0
    for window in primary["windows"]:
        start = round(window["start"] * SAMPLE_RATE)
        stop = round(window["end"] * SAMPLE_RATE)
        if start != cursor or stop <= start or stop - start != window["samples"]:
            raise ValueError("Invalid primary interval")
        cursor = stop
        original = window["result"]["text"]
        selected = window["result"]
        reason = None
        han, latin = scripts(original)
        # Chinese conditioning targets auto-English translations. Do not reinterpret
        # silent windows, third languages or Chinese-only speech as bilingual.
        check = not (han and latin)
        if same_model:
            check = not han and latin > 0 and selected.get("lang") == ["English"]
        if check:
            backup = failure = None
            try:
                extra = second_pass(start, stop)
                if (len(extra) != 1 or extra[0]["samples"] != stop - start or
                        extra[0]["start"] != 0 or round(extra[0]["end"] * SAMPLE_RATE) != stop - start):
                    raise ValueError("Backup did not reproduce the requested interval")
                backup = extra[0]["result"]
                _, reason = choose(original, backup["text"])
                if reason and not same_model:
                    selected = backup
            except (RuntimeError, ValueError) as exc:
                if not same_model:
                    raise
                failure = type(exc).__name__
            checks.append({"start": window["start"], "end": window["end"],
                           "primary": window["result"], "alternate": backup,
                           "replaced": bool(reason) and not same_model, "reason": reason,
                           **({"error": failure} if failure else {})})
        parts.append({"start": window["start"], "end": window["end"],
                      "samples": window["samples"], "model": Q8_ID if reason and not same_model else LARGE_ID,
                      "result": selected})
    if not cursor or cursor != round(primary["duration"] * SAMPLE_RATE):
        raise ValueError("Incomplete primary timeline")
    return {"duration": primary["duration"], "timing": "approximate",
            "speakers_available": False, "primary_model": LARGE_ID,
            "backup_model": LARGE_ID if same_model else Q8_ID,
            "backup_language": "Chinese" if same_model else "auto",
            "primary_settings": primary["settings"], "checks": checks, "windows": parts,
            "text": transcript(parts)}


def single_model_draft(model, audio, evaluate):
    """Keep exactly one model and the original PCM resident for both passes."""
    started = time.monotonic()
    windows = decode_windows(model, audio, SAMPLE_RATE, 60, MAX_TOKENS, evaluate)
    primary = dict(model=LARGE_ID, duration=len(audio)/SAMPLE_RATE, windows=windows,
                   settings=dict(language="auto", backend="mlx", temperature=0,
                                 window_seconds=60, max_tokens=MAX_TOKENS,
                                 window_policy="fixed_nonoverlapping",
                                 elapsed_seconds=time.monotonic()-started))

    def retry(start, stop):
        return decode_windows(model, audio[start:stop], SAMPLE_RATE, 60, MAX_TOKENS,
                              evaluate, language="Chinese")

    review_started = time.monotonic()
    result = review(primary, retry, same_model=True)
    result["review_seconds"] = time.monotonic()-review_started
    result["primary_text"] = transcript(windows)
    return result


def attach_alternatives(draft):
    """Never substitute a prompted translation for the original ASR paragraph."""
    by_start = {p["start_ms"]: p for p in draft["paragraphs"]}
    for check in draft["checks"]:
        if check["reason"] != "missing_han" or check["replaced"]:
            continue
        paragraph = by_start.get(milliseconds(check["start"]))
        if (paragraph and paragraph["text"] == check["primary"]["text"].strip()
                and paragraph["end_ms"] <= milliseconds(check["end"])):
            paragraph["language_alternative"] = check["alternate"]["text"]


def backup_decoder(path, recording, duration):
    model = audio = None

    def decode(start, stop):
        nonlocal model, audio
        import mlx.core as mx
        from mlx_audio.stt.utils import load_audio, load_model
        if model is None:
            mx.set_cache_limit(256 * 1024**2)
            model = load_model(str(path))
            audio = load_audio(str(recording), sr=SAMPLE_RATE)
            if audio.ndim != 1 or len(audio) != round(duration * SAMPLE_RATE):
                raise ValueError("Backup input differs from primary audio")
        return decode_windows(model, audio[start:stop], SAMPLE_RATE, 60, MAX_TOKENS, mx.eval)
    return decode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--primary", required=True, type=Path, help="1.7B 8-bit directory")
    parser.add_argument("--backup", type=Path,
        help="Optional 0.6B 8-bit directory. Otherwise reuse 1.7B with a Chinese hint.")
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    if os.path.lexists(args.output):
        parser.error("Output already exists")
    recording = args.audio.resolve(strict=True)
    same_model = args.backup is None
    directory = args.primary.resolve(strict=True)
    if not recording.is_file() or digest(directory / "model.safetensors") != LARGE_HASH:
        parser.error("Expected a local recording and verified 1.7B 8-bit primary model")
    audio_hash = digest(recording)
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    if same_model:
        import mlx.core as mx
        from mlx_audio.stt.utils import load_audio, load_model
        mx.set_cache_limit(256 * 1024**2)
        model = load_model(str(directory))
        mx.eval(model.parameters())
        audio = load_audio(str(recording), sr=SAMPLE_RATE)
        if audio.ndim != 1 or not len(audio):
            parser.error("Expected non-empty mono audio")
        result = single_model_draft(model, audio, mx.eval)
    else:
        backup = args.backup.resolve(strict=True)
        if digest(backup / "model.safetensors") != Q8_HASH:
            parser.error("Expected verified 0.6B 8-bit backup")
        # Release the large model and its Metal cache before opening the small one.
        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(tmp) / "primary.json"
            subprocess.run([sys.executable, str(Path(__file__).with_name("qwen_mlx.py")),
                            str(recording), "-m", str(directory), "-o", str(draft)], check=True)
            primary = json.loads(draft.read_text(encoding="utf-8"))
        result = review(primary, backup_decoder(backup, recording, primary["duration"]))
    attach_archive(result, args.audio, audio_hash)
    if same_model:
        attach_alternatives(result)
    result["audio_sha256"] = audio_hash
    publish(args.output, json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
