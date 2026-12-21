"""Optional whole-recording check of weak anonymous speaker groups.

Spectral graph and 1.5 s window recipe from 3D-Speaker (Apache-2.0).
Uses the existing local ERes2Net extractor. See docs/THIRD_PARTY.md.
"""

import subprocess

import numpy as np

MODEL = "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"
WINDOW = 24000
HOP = WINDOW // 2
MAX_WINDOWS = 4096  # Bound the dense affinity matrix and eigensolver workspace.


def needs_review(turns):
    """Use the same two independent 1.5 s solo turns as the native pair check."""
    support = {t["speaker"]: 0 for t in turns if t["speaker"]}
    if len(support) < 2:
        return False
    # Split only for measuring solo time. Multiple pieces of one turn count once.
    events = sorted((t[edge], delta, i) for i, t in enumerate(turns)
                    for edge, delta in (("start", 1), ("end", -1)))
    active, counted = set(), set()
    previous = 0
    for when, delta, index in events:
        if len(active) == 1 and when - previous >= 1.5:
            solo = next(iter(active))
            who = turns[solo]["speaker"]
            if who and solo not in counted:
                support[who] += 1
                counted.add(solo)
        if delta < 0:
            active.remove(index)
        else:
            active.add(index)
        previous = when
    return min(support.values()) < 2


def windows(turns, samples):
    """Take the union of detected speech. Never process long silence as a voice."""
    spans = []
    for t in turns:
        a = max(0, round(t["start"] * 16000))
        b = min(samples, round(t["end"] * 16000))
        if spans and a <= spans[-1][1]:
            spans[-1][1] = max(b, spans[-1][1])
        elif a < b:
            spans.append([a, b])
    result = []
    for start, end in spans:
        for a in range(start, end - HOP, HOP):
            if len(result) == MAX_WINDOWS:
                return []  # Never cluster a truncated recording.
            result.append((a, min(end, a + WINDOW)))
    return result


def vectors(worker, audio, chunks, progress):
    result = np.empty((len(chunks), 512), dtype="<f4")
    with subprocess.Popen([worker, "task", "_speaker-vectors", str(len(chunks))],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        try:
            for i, (a, b) in enumerate(chunks):
                segment = np.asarray(audio[a:b], dtype="<f4", order="C")
                if len(segment) < WINDOW:
                    segment = np.resize(segment, WINDOW)
                child.stdin.write(memoryview(segment).cast("B"))
                child.stdin.flush()
                if child.stdout.readinto(result[i]) != result[i].nbytes:
                    raise ValueError("Incomplete voice embedding")
                if progress and i % 16 == 0:
                    progress("analyzing_speakers", 50 + 49 * (i + 1) // len(chunks), 100)
            child.stdin.close()
            if child.stdout.read(1) or child.wait():
                raise ValueError("Voice embedding worker failed")
        except BaseException:
            child.kill()
            raise
    return result


def unit(x):
    lengths = np.linalg.norm(x, axis=1, keepdims=True)
    if not np.isfinite(lengths).all() or np.any(lengths <= 1e-8):
        raise ValueError("Invalid voice vector")
    return x / lengths


def partition(points, k):
    """Deterministic farthest-first seeding followed by Lloyd iterations."""
    centers = [points[np.argmax(np.linalg.norm(points, axis=1))]]
    distance = np.full(len(points), np.inf)
    for _ in range(1, k):
        distance = np.minimum(distance, np.sum((points - centers[-1]) ** 2, axis=1))
        centers.append(points[np.argmax(distance)])
    labels = None
    for _ in range(100):
        new = np.argmin([np.sum((points - c) ** 2, axis=1) for c in centers], axis=0)
        if np.array_equal(new, labels):
            return new
        labels = new
        centers = [points[new == i].mean(axis=0) for i in np.unique(new)]
    raise ValueError("Unstable voice groups")


def cluster(x):
    # 3D-Speaker's weighted affinity graph. Keep the strongest 1.2 percent
    # (at least six including self), then choose 1..15 groups by eigengap.
    normalized = unit(x)
    graph = normalized @ normalized.T
    drop = min(int(.988 * len(x)), len(x) - 6)
    for row in graph:
        row[np.argpartition(row, drop)[:drop]] = 0
    graph = (graph + graph.T) * .5
    np.fill_diagonal(graph, 0)
    degrees = np.abs(graph).sum(axis=1)
    graph *= -1
    np.fill_diagonal(graph, degrees)
    values, basis = np.linalg.eigh(graph)
    k = 1 + int(np.argmax(np.diff(values[:16])))
    labels = partition(basis[:, :k], k)
    del graph, basis
    # Reassign tiny groups and merge similar centroids as in CommonClustering.
    major = np.flatnonzero(np.bincount(labels) > 4)
    if len(major) < 2:
        return None
    centers = unit(np.stack([x[labels == i].mean(0) for i in major]))
    minor = ~np.isin(labels, major)
    labels[minor] = major[np.argmax(normalized[minor] @ centers.T, axis=1)]
    while len(ids := np.unique(labels)) > 1:
        centers = unit(np.stack([x[labels == i].mean(0) for i in ids]))
        affinity = np.triu(centers @ centers.T, 1)
        if affinity.max() < .8:
            return labels
        a, b = np.unravel_index(affinity.argmax(), affinity.shape)
        labels[labels == ids[b]] = ids[a]
    return None


def timeline(chunks, labels):
    turns, names = [], {}
    for (a, b), label in zip(chunks, labels, strict=True):
        who = names.setdefault(label, f"speaker_{len(names) + 1}")
        start, end = a / 16000, b / 16000
        if turns and start <= turns[-1]["end"]:
            if turns[-1]["speaker"] == who:
                turns[-1]["end"] = end
                continue
            start = turns[-1]["end"] = (turns[-1]["end"] + start) / 2
        turns.append(dict(start=start, end=end, speaker=who, confidence=-2.0))
    return turns


def review(worker, audio, turns, model, progress):
    if model != MODEL or not needs_review(turns):
        return None
    chunks = windows(turns, len(audio))
    if len(chunks) < 40:
        return None
    labels = cluster(vectors(worker, audio, chunks, progress))
    return timeline(chunks, labels) if labels is not None else None
