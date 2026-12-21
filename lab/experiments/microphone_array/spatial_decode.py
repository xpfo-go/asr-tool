"""Decode every microphone control and spatial output without reading references."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID, Q8_ID, decode_windows, transcript


def verified_reuse(path, fingerprint, log, previous, load_audio):
    """Floating-point WAV headers may include creation time. Verify both mono signals."""
    if previous is None:
        return None
    if fingerprint == previous["sha256"]:
        return dict(previous, reused=True)
    import numpy as np
    old = log.parent / path.name
    if not old.is_file() or hashlib.sha256(old.read_bytes()).hexdigest() != previous["sha256"]:
        return None
    left, right = (np.asarray(load_audio(str(wav), sr=16000), dtype="<f4") for wav in (old, path))
    if left.shape != (previous["samples"],) or right.shape != left.shape or left.tobytes() != right.tobytes():
        return None
    return dict(previous, reused=True, sha256=fingerprint, source_sha256=previous["sha256"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--reuse", type=Path, help="Optional same-model decodes, matched by exact WAV or mono PCM")
    args = parser.parse_args()
    with (args.model / "model.safetensors").open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    model_id = next((m for m in (LARGE_ID, Q8_ID) if m.endswith("#" + digest)), None)
    if not model_id:
        parser.error("Expected verified 8-bit model")
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import mlx.core as mx
    from mlx_audio.stt.utils import load_audio, load_model
    model = None
    cached = {}
    if args.reuse:
        for line in args.reuse.read_text().splitlines():
            row = json.loads(line)
            if row["model"] != model_id:
                raise ValueError("Mismatched model in reuse log")
            cached[row["path"]] = row
    for path in sorted(args.folder.glob("*.wav")):
        fingerprint = hashlib.sha256(path.read_bytes()).hexdigest()
        previous = verified_reuse(path, fingerprint, args.reuse, cached.get(path.name), load_audio)
        if previous:
            print(json.dumps(previous, ensure_ascii=False), flush=True)
            continue
        if model is None:
            model = load_model(str(args.model.resolve()))
            mx.eval(model.parameters())
        audio = load_audio(str(path), sr=16000)
        mx.eval(audio)
        windows = (decode_windows(model, audio, 16000, 20, 8192, mx.eval, language="Chinese")
                   if mx.any(audio != 0).item() else [])
        print(json.dumps(dict(path=path.name, sha256=fingerprint,
                              samples=len(audio), model=model_id, text=transcript(windows)),
                         ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
