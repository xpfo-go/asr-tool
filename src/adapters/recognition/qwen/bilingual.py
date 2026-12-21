"""Opt-in language check for 1.7B auto drafts. Never splice or polish text."""

from concurrent.futures import ThreadPoolExecutor
import re
import subprocess


def preview(worker, pcm):
    proc = subprocess.run([worker, "task", "_bilingual-preview", str(len(pcm))],
                          input=pcm.tobytes(), stdout=subprocess.PIPE,
                          check=True, timeout=30)
    return proc.stdout.decode("utf-8")


def trigrams(text):
    # Overlap within a Han run only. Repetition cannot add distinct evidence.
    return re.findall(r"(?=([一-鿿]{3}))", text)


def eligible(window):
    raw = window["result"]
    return (raw["lang"] == ["English"] and window["samples"] >= 15 * 16000
            and not re.search("[一-鿿]", raw["text"]) and bool(re.search("[a-zA-Z]", raw["text"])))


def select(window, listen, retry):
    """Keep auto unless independent recognition corroborates the Chinese retry."""
    raw = window["result"]
    if not eligible(window):
        return window, None
    check = dict(start=window["start"], end=window["end"], replaced=False)
    try:
        heard = listen()
        check["preview_han"] = len(re.findall("[一-鿿]", heard))
        if check["preview_han"] < 12:
            return window, check
        candidates = retry()
        count = window["samples"]
        if (len(candidates) != 1 or candidates[0]["samples"] != count or
                candidates[0]["start"] != 0 or round(candidates[0]["end"] * 16000) != count
                or candidates[0]["retried"]):
            raise ValueError("Language retry changed the audio range")
        other = dict(candidates[0], start=window["start"], end=window["end"])
        text = other["result"]["text"]
        grams = trigrams(text)
        # Count distinct matches against *all* candidate positions. Repeated
        # phrases must not support their own selection.
        shared = len(set(grams).intersection(trigrams(heard)))
        check.update(candidate_trigrams=len(grams), shared_trigrams=shared)
        if (len(re.findall("[一-鿿]", text)) >= 12 and len(re.findall("[a-zA-Z]+", text)) >= 3
                and re.findall(r"\d+(?:[.,]\d+)*", raw["text"]) == re.findall(r"\d+(?:[.,]\d+)*", text)
                and shared >= 3 and 2 * shared >= len(grams)):
            check.update(replaced=True, original=window)
            return other, check
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
        check["error"] = type(exc).__name__
    return window, check


def review(worker, audio, decode, progress=None, *, align=False):
    """Run one CPU check alongside the next MLX window. Keep MLX on the caller."""
    import numpy as np

    previews = {}
    failures = {}
    pending = None
    with ThreadPoolExecutor(max_workers=1) as pool:
        def listen(start, pcm):
            try:
                previews[start] = preview(worker, pcm)
            except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
                # Do not retain the exception traceback or its PCM on long files.
                failures[start] = type(exc).__name__

        def schedule(window):
            nonlocal pending
            if not eligible(window):
                return
            if pending is not None:
                pending.result()
            start = round(window["start"] * 16000)
            samples = audio[start:start + window["samples"]]
            pending = pool.submit(listen, start, np.array(samples, dtype="<f4"))

        windows = decode(audio, progress=progress, on_window=schedule)
        if pending is not None:
            pending.result()

    primary = " ".join(w["result"]["text"] for w in windows if w["result"]["text"])
    checks = []
    total = len(windows) * (2 if align else 1)
    for index, window in enumerate(windows):
        if progress:
            progress("reviewing", index, total)
        start = round(window["start"] * 16000)
        if start in failures:
            checks.append(dict(start=window["start"], end=window["end"], replaced=False,
                               error=failures[start]))
            continue
        if start not in previews:
            continue
        samples = audio[start:start + window["samples"]]
        windows[index], check = select(window, lambda: previews[start],
                                       lambda: decode(samples, language="Chinese"))
        checks.append(check)
    if progress:
        progress("reviewing", len(windows), total)
    return windows, checks, primary
