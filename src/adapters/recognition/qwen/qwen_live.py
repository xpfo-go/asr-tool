"""Resident local endpoint reviewer for the macOS dictation service."""

import os
from pathlib import Path
import struct
import sys

from qwen_mlx import Q8_HASH, SAMPLE_RATE, decode_windows, fingerprint, transcript

# Private local protocol. Requests count little-endian float32 samples,
# replies count UTF-8 bytes. Zero reply means keep the streaming transcript.
COUNT = struct.Struct("<I")
LIMIT = 20 * SAMPLE_RATE
MAX_REPLY = 8192


def serve(source, sink, decode, *, english=False):
    def reply(payload):
        sink.write(COUNT.pack(len(payload)) + payload)
        sink.flush()

    reply(b"ready-en" if english else b"ready")
    while True:
        header = source.read(COUNT.size)
        if not header:
            return
        if len(header) != COUNT.size:
            raise ValueError("Incomplete audio header")
        count, = COUNT.unpack(header)
        if not 0 < count <= LIMIT:
            raise ValueError("Invalid audio length")
        pcm = source.read(4 * count)
        if len(pcm) != 4 * count:
            raise ValueError("Incomplete audio")
        try:
            payload = decode(pcm).strip().encode("utf-8")
            if len(payload) > MAX_REPLY or b"\x00" in payload:
                payload = b""
        except Exception:
            # Never include transcript text or audio in diagnostics.
            payload = b""
        reply(payload)


def load_decoder(root, *, english=False):
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    model_dir = (root / "model").resolve(strict=True)
    if fingerprint(model_dir / "model.safetensors") != Q8_HASH:
        raise ValueError("Live review requires local Qwen3-ASR 0.6B 8-bit")
    import numpy as np
    import mlx.core as mx
    from mlx_audio.stt.utils import load_model

    mx.set_cache_limit(256 * 1024**2)
    model = load_model(str(model_dir))
    mx.eval(model.parameters())

    def decode(pcm):
        samples = np.frombuffer(pcm, dtype="<f4")
        if not np.isfinite(samples).all():
            raise ValueError("Invalid audio")
        windows = decode_windows(model, mx.array(samples), SAMPLE_RATE, 20, 640,
                                 mx.eval, language="English" if english else "Chinese")
        return transcript(windows)

    # Exercise the decoder before announcing readiness. All-zero PCM is skipped.
    warmup = np.zeros(SAMPLE_RATE, dtype="<f4")
    warmup[0] = 1 / 32768
    decode(warmup.tobytes())
    return decode


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--english"]):
        raise SystemExit("Expected optional --english")
    english = bool(sys.argv[1:])
    # Keep library output off the framed channel, including native stdout.
    with os.fdopen(os.dup(1), "wb") as output:
        os.dup2(2, 1)
        decoder = load_decoder(Path(__file__).resolve().parents[1], english=english)
        serve(sys.stdin.buffer, output, decoder, english=english)
