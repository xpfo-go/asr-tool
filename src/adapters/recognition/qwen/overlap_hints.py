"""Optional local evidence for replaying overlap inside a continuous speaker turn."""

from draft_archive import BOUNDARY, letters
from moss_meeting import MAX_TOKENS, MODEL, PROMPT, local_model, paragraphs


def candidates(parts, turns, duration_ms):
    """Use original neighbours only. A hint must never support another hint."""
    width = min(duration_ms, 12000)
    for i in range(1, len(parts) - 1):
        left, part, right = parts[i-1:i+2]
        who = left["speaker"]
        if (not part["overlap"] or part["speaker"] or not who or who != right["speaker"]
                or left["overlap"] or right["overlap"]):
            continue
        a, b = part["start_ms"], part["end_ms"]
        if (a - left["end_ms"] > 500 or right["start_ms"] - b > 500
                or b - a >= width or BOUNDARY.search(left["text"]) or BOUNDARY.search(part["text"])):
            continue
        if not any(t["speaker"] == who and (t["confidence"] >= 0 or t["confidence"] == -2)
                   and t["start"] * 1000 < left["end_ms"] and t["end"] * 1000 > right["start_ms"]
                   for t in turns):
            continue
        start = max(0, min(duration_ms - width, a - (width - (b - a)) // 2))
        yield i, who, start, start + width


def corroborated(neighbours, turns, offset):
    """The same local utterance must contain both edges and the whole phrase."""
    left, part, right = neighbours
    before, phrase, after = (letters(p["text"]) for p in neighbours)
    if not before or not phrase or not after:
        return False

    def intersects(p, t):
        return p["end_ms"] > offset + t["start_ms"] and p["start_ms"] < offset + t["end_ms"]

    matches = [t for t in turns if intersects(part, t) and phrase in letters(t["text"])]
    # Clip identities have no meaning across clips or in the original draft.
    if len({t["speaker"] for t in matches}) != 1:
        return False
    context = before[-1] + phrase + after[0]
    return any(intersects(left, t) and intersects(right, t) and context in letters(t["text"])
               for t in matches)


def review(draft, audio, folder, progress):
    import numpy as np

    parts = draft["paragraphs"]
    jobs = list(candidates(parts, draft["speaker_turns"], len(audio) // 16))
    hints = {}
    failed = 0
    if jobs:
        with local_model(folder) as model:
            for index, (i, who, a, b) in enumerate(jobs):
                pcm = np.asarray(audio[a * 16:b * 16], dtype=np.float32)
                if pcm.any():
                    result = model.generate(pcm, temperature=0., prompt=PROMPT, max_tokens=MAX_TOKENS)
                    try:
                        if result.generation_tokens >= MAX_TOKENS:
                            raise ValueError("Incomplete overlap review")
                        turns = paragraphs(result.text.strip(), b - a)
                    except ValueError:
                        failed += 1
                    else:
                        if corroborated(parts[i-1:i+2], turns, a):
                            hints[i] = who
                if progress:
                    progress("analyzing_speakers", 80 + 19 * (index + 1) // len(jobs), 100)
    for i, who in hints.items():
        parts[i]["speaker_hint"] = who
    draft["overlap_review"] = dict(model=MODEL, candidates=len(jobs), hints=len(hints), failed=failed)
