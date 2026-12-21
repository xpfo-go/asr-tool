"""Compare a short, verified recording excerpt with two tentative local source estimates."""

import argparse
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import wave

from draft_archive import fingerprint, letters
from qwen_mlx import LARGE_HASH, SAMPLE_RATE, decode_windows, transcript


def common_length(left, right):
    """Length of a longest common subsequence for bounded short transcripts."""
    masks = {}
    for i, char in enumerate(left):
        masks[char] = masks.get(char, 0) | (1 << i)
    bits = 0
    for char in right:
        merged = bits | masks.get(char, 0)
        bits = merged & ~(merged - ((bits << 1) | 1))
    return bits.bit_count()


def distinct(original, estimates):
    """Reject duplicates and cases where one source already explains the mixture."""
    main = letters(original)
    if len(estimates) != 2 or len(main) < 8:
        return False
    a, b = map(letters, estimates)
    if not a or not b or any(common_length(main, t) >= .8 * len(main) for t in (a, b)):
        return False
    shared = common_length(a, b)
    short = min(len(a), len(b))
    return not ((short >= 8 and 2 * shared >= .65 * (len(a) + len(b))) or
                (short >= 12 and shared >= .8 * short))


def read_audio(path, start_ms, end_ms):
    import numpy as np

    if not 0 <= start_ms < end_ms or not 1000 <= end_ms - start_ms <= 20000:
        raise ValueError("Expected 1–20 seconds")
    options = ["-v", "error", "-protocol_whitelist", "file,pipe"]
    info = subprocess.run(["ffprobe", *options, "-select_streams", "a", "-show_entries",
                           "stream=start_time:format=start_time", "-of", "json", str(path)],
                          check=True, stdout=subprocess.PIPE, timeout=15)
    metadata = json.loads(info.stdout)
    track, = metadata["streams"]
    for t in (metadata.get("format", {}), track):
        if not abs(float(t.get("start_time", 0))) < .001:
            raise ValueError("Unsupported audio timeline")
    result = subprocess.run(["ffmpeg", "-nostdin", *options, "-ss", f"{start_ms/1000:.3f}",
                             "-i", str(path), "-t", f"{(end_ms-start_ms)/1000:.3f}",
                             "-map", "0:a:0", "-ac", "1", "-ar", str(SAMPLE_RATE),
                             "-f", "f32le", "pipe:1"], check=True, stdout=subprocess.PIPE, timeout=30)
    audio = np.frombuffer(result.stdout, dtype="<f4")
    if (abs(len(audio) - (end_ms-start_ms)*16) > 16 or not np.isfinite(audio).all()
            or not SAMPLE_RATE <= len(audio) <= 20*SAMPLE_RATE):
        raise ValueError("Invalid excerpt")
    return audio


def estimate(root, audio):
    import numpy as np

    result = subprocess.run([str(root / "torch/bin/python"), "-E", "-s", "-B",
                             str(root / "asr/overlap_audio.py"), str(root / "separator")],
                            input=audio.tobytes(), stdout=subprocess.PIPE, check=True, timeout=120)
    if not result.stdout:
        return []
    pair = np.frombuffer(result.stdout, dtype="<f4").reshape(2, len(audio))
    if not np.isfinite(pair).all():
        raise ValueError("Invalid estimates")
    return pair


def recognize(root, audio, tracks):
    import mlx.core as mx
    from mlx_audio.stt.utils import load_model

    model_dir = (root / "model").resolve(strict=True)
    if fingerprint(model_dir / "model.safetensors") != LARGE_HASH:
        raise ValueError("Expected local 1.7B 8-bit Qwen")
    mx.set_cache_limit(256 * 1024**2)
    model = load_model(str(model_dir))
    mx.eval(model.parameters())

    def decode(x):
        return transcript(decode_windows(model, mx.array(x), SAMPLE_RATE, 20, 8192,
                                         mx.eval, language="Chinese"))

    original = decode(audio)
    candidates = [decode(track) for track in tracks]
    return candidates if distinct(original, candidates) else []


def wav_base64(samples):
    import numpy as np

    data = io.BytesIO()
    with wave.open(data, "wb") as stream:
        stream.setparams((1, 2, SAMPLE_RATE, 0, "NONE", ""))
        stream.writeframes(np.clip(np.rint(samples*32768), -32768, 32767).astype("<i2").tobytes())
    return base64.b64encode(data.getvalue()).decode("ascii")


def review(root, path, digest, start, end):
    if not path.is_file() or fingerprint(path) != digest:
        raise ValueError("Recording mismatch")
    audio = read_audio(path, start, end)
    tracks = estimate(root, audio)
    texts = recognize(root, audio, tracks) if len(tracks) == 2 else []
    if fingerprint(path) != digest:
        raise ValueError("Recording changed")
    return dict(start_ms=start, end_ms=end, sha256=digest, review_only=True,
                original=wav_base64(audio), candidates=[
                    dict(text=text, audio=wav_base64(track))
                    for text, track in zip(texts, tracks[:len(texts)], strict=True)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("start_ms", type=int)
    parser.add_argument("end_ms", type=int)
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    with os.fdopen(os.dup(1), "w", encoding="utf-8") as output:
        os.dup2(2, 1)
        result = review(Path(__file__).resolve().parents[1], args.recording.resolve(strict=True),
                        args.sha256, args.start_ms, args.end_ms)
        json.dump(result, output, ensure_ascii=False)


if __name__ == "__main__":
    main()
