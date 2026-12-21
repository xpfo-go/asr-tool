"""Exploratory spatial clustering and beamforming for 16 kHz eight-mic inputs."""

import numpy as np
import soundfile as sf

FFT = 512
BLOCK = 8192
WINDOW = np.sqrt(np.hanning(FFT)).astype(np.float32)


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)


def features(blocks):
    """Pairwise GCC-PHAT around physical inter-microphone delays."""
    x = np.fft.rfft(blocks.reshape(len(blocks), -1, FFT, 8) * WINDOW[:, None], axis=2)
    phase = x / (abs(x) + 1e-6)
    i, j = np.triu_indices(8, 1)
    c = np.einsum("btfi,btfj->bfij", phase, phase.conj())[:, :, i, j]
    lags = np.fft.irfft(c, axis=1)
    return np.concatenate([lags[:, -8:], lags[:, :9]], axis=1).reshape(len(x), -1)


def cluster(feat, count):
    # Remove stationary room coloration before selecting distinct directions.
    x = unit(feat - feat.mean(axis=0))
    rng = np.random.default_rng(42)
    trials = [_fit(x, count, rng) for _ in range(8)]
    return max(trials, key=lambda a: a.max(axis=1).sum())


def _fit(x, count, rng):
    centres = x[[rng.integers(len(x))]]
    while len(centres) < count:
        distance = np.maximum(0, 1 - (x @ centres.T).max(axis=1))
        if not distance.sum():
            raise ValueError("Insufficient spatial diversity")
        farthest = rng.choice(len(x), p=distance / distance.sum())
        centres = np.vstack([centres, x[farthest]])
    for _ in range(30):
        labels = (x @ centres.T).argmax(axis=1)
        means = np.eye(count, dtype=np.float32)[labels].T @ x
        if np.min(np.linalg.norm(means, axis=1)) < 1e-6:
            raise ValueError("Insufficient spatial diversity")
        updated = unit(means)
        if np.allclose(updated, centres, atol=1e-5):
            break
        centres = updated
    return x @ centres.T


def recording_features(path):
    with sf.SoundFile(path) as stream:
        if stream.channels != 8 or stream.samplerate != 16000:
            raise ValueError("Expected 16 kHz eight-channel audio")
        scores, levels = [], []
        for block in stream.blocks(blocksize=BLOCK * 32, dtype="float32"):
            n = len(block) // BLOCK
            if n:
                blocks = block[:n * BLOCK].reshape(n, BLOCK, 8)
                scores.append(features(blocks))
                levels.append(np.sqrt(np.mean(blocks**2, axis=(1, 2))))
    if not scores:
        raise ValueError("Recording too short to estimate directions")
    return np.concatenate(scores), np.concatenate(levels)


def estimate_scores(feat):
    """Exploratory two-to-six direction estimate, for known multi-person recordings only."""
    scores = cluster(feat, 2)
    for k in range(3, 7):
        trial = cluster(feat, k)
        if trial.max(axis=1).mean() - scores.max(axis=1).mean() < .06:
            break
        scores = trial
    return scores


def estimate_count(feat, levels):
    """Exclude quiet room blocks only when choosing the number of directions."""
    keep = levels > .25 * np.median(levels)
    if keep.sum() < 16:
        raise ValueError("Insufficient activity for estimating multiple directions")
    return estimate_scores(feat[keep]).shape[1]


def directions(path, count=None, *, energy_filter=False):
    feat, levels = recording_features(path)
    if count is None:
        if not energy_filter:
            return estimate_scores(feat)
        count = estimate_count(feat, levels)
    return cluster(feat, count)


def templates(path, scores):
    """Fit direction-specific spatial covariance from high-margin blocks."""
    cov = []
    with sf.SoundFile(path) as stream:
        for k in range(scores.shape[1]):
            margin = scores[:, k] - np.delete(scores, k, axis=1).max(axis=1)
            idx = np.flatnonzero(margin > 0)
            if len(idx) < 8:
                raise ValueError("Too few independent observations")
            frames = []
            for i in idx[margin[idx].argsort()[-80:]]:
                stream.seek(int(i) * BLOCK)
                frames.append(stream.read(BLOCK, dtype="float32"))
            x = np.fft.rfft(np.vstack(frames).reshape(-1, FFT, 8) * WINDOW[:, None], axis=1)
            x = unit(x).transpose(1, 0, 2)
            cov.append((x.transpose(0, 2, 1) @ x.conj()) / x.shape[1])
    return np.array(cov) + .01 * np.eye(8, dtype=np.complex64)


def separate(samples, cov):
    """Channel-zero Wiener projection with spatial likelihood masking."""
    if samples.ndim != 2 or samples.shape[1] != 8 or not len(samples) or not np.isfinite(samples).all():
        raise ValueError("Invalid spatial input")
    hop = FFT // 2
    padded = np.pad(samples, ((hop, hop + (-len(samples)) % hop), (0, 0)))
    frames = np.lib.stride_tricks.sliding_window_view(padded, FFT, axis=0)[::hop]
    x = np.fft.rfft(frames * WINDOW, axis=2).transpose(2, 1, 0)
    y = unit(x.transpose(0, 2, 1)).transpose(0, 2, 1)
    logits = []
    for c in cov:
        q = (y.conj() * (np.linalg.inv(c) @ y)).sum(axis=1).real
        logits.append(-8 * np.log(q.clip(1e-6)) - np.linalg.slogdet(c)[1][:, None])
    logits = np.stack(logits)
    p = np.exp(logits - logits.max(axis=0))
    p /= p.sum(axis=0)
    gain = cov @ np.linalg.inv(cov.sum(axis=0))
    beam = (gain[:, :, :1] @ x).squeeze(2)
    filtered = beam * np.sqrt(p)
    frames = np.fft.irfft(filtered, axis=1).transpose(0, 2, 1) * WINDOW
    out = np.zeros((len(cov), len(padded)), dtype=np.float32)
    for offset in (0, 1):
        data = frames[:, offset::2].reshape(len(cov), -1)
        out[:, offset * hop:offset * hop + data.shape[1]] += data
    # Symmetric Hann windows do not sum exactly to one at 50% overlap.
    scale = WINDOW[:hop]**2 + WINDOW[hop:]**2
    return out[:, hop:hop + len(samples)] / np.resize(scale, len(samples))


def restrict(samples, scores, offset):
    """Keep 256 ms of context around spatially supported 512 ms blocks."""
    idx = np.arange(offset, offset + samples.shape[1])
    # The final incomplete block was excluded from clustering. Extend
    # the last available estimate, retaining all remaining samples.
    if not len(scores) or offset < 0 or idx[-1] >= (len(scores)+1)*BLOCK:
        raise ValueError("Direction grid cannot cover input")
    blocks = np.minimum(idx // BLOCK, len(scores)-1)
    selected = scores[blocks].T > .25
    left = np.maximum(0, blocks-1)
    right = np.minimum(len(scores)-1, blocks+1)
    def fade(distance):
        return np.clip((BLOCK/2-distance) / 320, 0, 1)
    gain = np.maximum((scores[left].T > .25)*fade(idx % BLOCK),
                      (scores[right].T > .25)*fade(BLOCK - idx % BLOCK))
    return samples * np.maximum(gain, selected).astype(np.float32)
