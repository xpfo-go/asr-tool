"""Local two-source listening aid for short, user-selected mono excerpts."""

import os
from pathlib import Path
import sys

import numpy as np
from scipy.signal import resample_poly

from draft_archive import fingerprint

WEIGHTS = "4f238ff0ae1409eff9f6caf76502576976bd45188cd73eba19124688bc442b19"
RATE = 16000
MAX_SAMPLES = 20 * RATE


def load_separator(directory, *, device="cpu"):
    import torch
    from modelscope.models.audio.separation.m2.mossformer import MossFormer2

    weights = directory / "pytorch_model.pt"
    if fingerprint(weights) != WEIGHTS:
        raise ValueError("Unexpected MossFormer2 checkpoint")
    torch.set_num_threads(4)
    model = MossFormer2(str(directory))
    model.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True), strict=True)
    return model.eval().to(device)


def separate(model, audio):
    import torch

    if (audio.ndim != 1 or not RATE <= len(audio) <= MAX_SAMPLES or
            not np.isfinite(audio).all()):
        raise ValueError("Expected 1–20 seconds of finite 16 kHz mono PCM")
    down = resample_poly(audio, 1, 2)
    with torch.inference_mode():
        device = next(model.parameters()).device
        result = model(torch.from_numpy(down).unsqueeze(0).to(device)).cpu().numpy()[0]
    if result.shape != (len(down), 2) or not np.isfinite(result).all():
        raise ValueError("Invalid source estimates")
    peaks = np.max(abs(result), axis=0)
    tracks = np.stack([resample_poly(x * (.5 / peak) if peak else x, 2, 1)[:len(audio)]
                       for x, peak in zip(result.T, peaks, strict=True)])
    return tracks, peaks


def independent_activity(tracks, peaks):
    """Screen out quiet residuals, correlated copies and alternating solo speech."""
    peaks = np.asarray(peaks, dtype=np.float64)
    if (tracks.ndim != 2 or tracks.shape[0] != 2 or not RATE <= tracks.shape[1] <= MAX_SAMPLES
            or peaks.shape != (2,) or not np.isfinite(tracks).all() or not np.isfinite(peaks).all()
            or max(peaks) <= 0 or min(peaks) < .1 * max(peaks)):
        return False
    # Undo per-track gain for level comparisons. Use complete 100 ms frames.
    frame = RATE // 10
    x = tracks[:, :tracks.shape[1] // frame * frame].astype(np.float64).reshape(2, -1, frame)
    rms = np.sqrt(np.mean(x**2, axis=2))
    corr = abs(np.mean(x[0]*x[1], axis=1)) / np.maximum(1e-12, rms[0]*rms[1])
    level = rms * peaks[:, None]
    active = (level > .1 * np.percentile(level, 90, axis=1)[:, None]).all(axis=0)
    shared = active & (level.min(axis=0) >= .18 * level.max(axis=0))
    return bool(np.sum(shared & (corr < .3)) >= 8 and abs(np.corrcoef(tracks)[0, 1]) < .3)


if __name__ == "__main__":
    # Use the isolated Torch environment. The parent supplies only the selected PCM.
    with os.fdopen(os.dup(1), "wb") as output:
        os.dup2(2, 1)
        samples = np.frombuffer(sys.stdin.buffer.read(MAX_SAMPLES*4 + 1), dtype="<f4")
        estimates, levels = separate(load_separator(Path(sys.argv[1]), device="mps"), samples)
        if independent_activity(estimates, levels):
            output.write(estimates.astype("<f4").tobytes())
