"""Attach anonymous speaker labels to aligned ASR text without rewriting it."""

from contextlib import contextmanager
import math
from pathlib import Path
import sys
import re

from draft_archive import BOUNDARY, letters, milliseconds, pieces

# The aligner can return separate tokens inside a price, date or product ID.
# Do not insert a speaker change or a subtitle break inside such a string.
CONTINUOUS = re.compile(r"[A-Za-z0-9]+(?:[.@_:/+-][A-Za-z0-9]+|(?<=\d),(?=\d)[0-9]+)*")


def token_spans(window, entry):
    """Map aligned words back to the original string. Never split a model token."""
    text = window["result"]["text"]
    if entry.get("status") != "aligned":
        return []
    offsets = {}
    count = 0
    for i, char in enumerate(text):
        size = len(letters(char))
        if size:
            offsets[count] = i
            count += size
    offsets[0] = 0
    offsets[count] = len(text)
    protected = {i for match in CONTINUOUS.finditer(text)
                 for i in range(match.start() + 1, match.end())}
    for pos, i in offsets.items():
        if pos and i < len(text) and text[i].isdigit() and text[i-1] in "$¥￥€£":
            offsets[pos] -= 1
    tokens = entry["tokens"]
    if not count or "".join(letters(t["text"]) for t in tokens) != letters(text):
        return []
    result = []
    previous = window["start"]
    pos = 0
    for token in tokens:
        start, end = token["start"], token["end"]
        next_pos = pos + len(letters(token["text"]))
        if (not previous <= start <= end <= window["end"] or
                next_pos not in offsets or next_pos == pos):
            return []
        a, b = milliseconds(start), milliseconds(end)
        fragment = text[offsets[pos]:offsets[next_pos]]
        if result and (result[-1][0] == a or offsets[pos] in protected):
            result[-1][1] = b
            result[-1][2] += fragment
        else:
            result.append([a, b, fragment])
        pos = next_pos
        previous = end
    if pos != count:
        return []
    # An 80 ms timestamp grid can give a token no duration. Share the
    # next boundary where possible, never stretch through a long pause.
    for i, span in enumerate(result):
        if span[0] == span[1]:
            limit = result[i+1][0] if i+1 < len(result) else milliseconds(window["end"])
            span[1] = min(limit, span[0] + 80)
        if span[0] >= span[1]:
            return []
    return result


def labels(spans, turns):
    """Attribute by acoustic intersection. Abstain on simultaneous or weak support."""
    active = []
    i = 0
    for start, end, text in spans:
        while i < len(turns) and turns[i]["start"] * 1000 < end:
            active.append(turns[i])
            i += 1
        active = [turn for turn in active if turn["end"] * 1000 > start]
        support = {}
        previous_end = start
        last = None
        overlap = False
        for turn in active:
            a, b = max(start, turn["start"] * 1000), min(end, turn["end"] * 1000)
            who = turn["speaker"]
            if a < previous_end and (not who or who != last):
                overlap = True
            if who and (turn["confidence"] >= 0 or turn["confidence"] == -2):
                support[who] = support.get(who, 0) + max(0, b - max(a, previous_end))
            if b > previous_end:
                previous_end, last = b, who
        winner = None
        if not overlap and support:
            best = max(support, key=support.get)
            if support[best] >= .6 * (end - start) and sum(support.values()) - support[best] <= .2 * (end - start):
                winner = best
        yield start, end, text, winner, overlap


def paragraphs_for(window, entry, turns, initial_turns=None):
    spans = token_spans(window, entry)
    if not spans:
        return []
    parts = []
    initial = labels(spans, initial_turns) if initial_turns is not None else None
    for start, end, text, speaker, overlap in labels(spans, turns):
        # A single-track review cannot disprove simultaneous speech.
        if initial is not None and next(initial)[4]:
            speaker, overlap = None, True
        if parts:
            p = parts[-1]
            if (p["speaker"] == speaker and p["overlap"] == overlap and
                    start - p["end_ms"] <= 500 and end - p["start_ms"] <= 15000 and
                    not BOUNDARY.search(p["text"])):
                p["text"] += text
                p["end_ms"] = end
                continue
        parts.append(dict(start_ms=start, end_ms=end, text=text, speaker=speaker,
                          overlap=overlap, timing="approximate"))
    return parts


def attach_speakers(draft, turns, model, *, initial_turns=None):
    """Keep the original windows and text even when a window has no usable times."""
    limit = draft["paragraphs"][-1]["end_ms"] if draft["paragraphs"] else 0
    entries = draft.get("playback", {}).get("windows", [])
    if len(entries) != len(draft["windows"]) or not turns:
        raise ValueError("Missing speaker or word timing")
    last = 0
    for turn in turns:
        a, b, who = turn["start"], turn["end"], turn["speaker"]
        if (not last <= a < b <= draft["duration"] + .02 or
                not math.isfinite(turn["confidence"]) or
                (who is not None and not re.fullmatch(r"speaker_[1-9][0-9]*", who))):
            raise ValueError("Invalid speaker turn")
        last = a
    out = []
    for i, (window, entry) in enumerate(zip(draft["windows"], entries, strict=True)):
        text = window["result"]["text"]
        if not text.strip():
            continue
        if entry["window"] != i:
            raise ValueError("Unexpected playback window")
        parts = paragraphs_for(window, entry, turns, initial_turns)
        if not parts and entry.get("status") == "partial":
            # Preserve sentence playback but abstain from speaker assignment
            # when the final word cannot be placed on the recording.
            parts = [dict(start_ms=milliseconds(a), end_ms=milliseconds(b),
                          text=fragment, speaker=None, overlap=False, timing="approximate")
                     for a, b, fragment in pieces(window, entry)]
        if not parts:
            parts = [dict(start_ms=milliseconds(window["start"]), end_ms=milliseconds(window["end"]),
                          text=text, speaker=None, overlap=False, timing="approximate")]
        if "".join(p["text"] for p in parts) != text:
            raise ValueError("Attribution changed text")
        for p in parts:
            p["text"] = p["text"].strip()
            p["end_ms"] = min(limit, p["end_ms"])
            if (p["end_ms"] <= p["start_ms"] or not p["text"] or
                    (out and out[-1]["end_ms"] > p["start_ms"])):
                raise ValueError("Unplayable attributed paragraph")
            out.append(dict(id=len(out), **p))
    if not any(p["speaker"] for p in out):
        raise ValueError("No supported speaker assignments")
    draft.update(paragraphs=out, speakers_available=True, speaker_turns=turns, speaker_model=model)


def _acoustic_analysis(worker, audio, progress):
    """Only CPU work that depends on the waveform, never on the transcript."""
    def first_pass(phase, done, total):
        progress(phase, done * 50 // total, 100)

    turns, model = analyze(worker, audio, first_pass)
    try:
        from speaker_review import review
        revised = review(worker, audio, turns, model, progress)
    except Exception as exc:
        print(f"Speaker review skipped ({type(exc).__name__})", file=sys.stderr)
        revised = None
    return turns, model, revised


@contextmanager
def background_analysis(worker, audio):
    """Run CPU analysis alongside MLX, surfacing progress only after alignment."""
    from concurrent.futures import ThreadPoolExecutor, CancelledError
    from threading import Event

    stopped = Event()
    listener = None

    def report(phase, done, total):
        if stopped.is_set():
            raise CancelledError()
        if listener is not None:
            listener(phase, done, total)

    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            future = pool.submit(_acoustic_analysis, worker, audio, report)
        except (OSError, RuntimeError):
            # Thread creation is optional. The caller can still run sequentially.
            yield None
            return

        def finish(progress):
            nonlocal listener
            listener = progress
            return future.result()

        try:
            yield finish
        finally:
            stopped.set()


def analyze_draft(draft, worker, audio, progress, *, pending=None, enable_hints=True):
    """Publish assignments on the caller only after alignment succeeds."""
    folder = Path(__file__).resolve().parents[1] / "overlap-model"
    # Managed views link each weight in a real directory. Manual installs
    # link the directory itself. Both layouts go through model verification.
    hints = enable_hints and folder.is_dir()

    def speaker_progress(phase, done, total):
        if progress:
            progress(phase, done * 80 // total if hints else done, 100 if hints else total)

    if pending is None:
        turns, model, revised = _acoustic_analysis(worker, audio, speaker_progress)
    else:
        speaker_progress("analyzing_speakers", 0, 100)
        turns, model, revised = pending(speaker_progress)
    candidate = draft.copy()
    attach_speakers(draft, turns, model)
    if revised is not None:
        try:
            attach_speakers(candidate, revised, model, initial_turns=turns)
            candidate.update(initial_speaker_turns=turns, speaker_review="spectral_1500ms")
            draft.update(candidate)
        except Exception as exc:
            print(f"Speaker review skipped ({type(exc).__name__})", file=sys.stderr)
    if hints:
        speaker_progress("analyzing_speakers", 100, 100)
        try:
            from overlap_hints import review as review_overlap
            review_overlap(draft, audio, folder, progress)
        except Exception as exc:
            draft.setdefault("warnings", []).append("overlap_review_unavailable")
            print(f"Overlap review skipped ({type(exc).__name__})", file=sys.stderr)
    if progress:
        progress("analyzing_speakers", 100, 100)


def analyze(worker, audio, progress):
    """Send only PCM over stdin. Child inherits sandbox and task cancellation group."""
    import subprocess
    import numpy as np

    if audio.ndim != 1 or not 0 < len(audio) <= 2**31 - 1:
        raise ValueError("Expected bounded mono PCM")
    turns = []
    model = None
    if progress:
        progress("analyzing_speakers", 0, 1)
    with subprocess.Popen([worker, "task", "_speaker-turns", str(len(audio))],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        try:
            block = 60 * 16000
            for start in range(0, len(audio), block):
                pcm = np.asarray(audio[start:start + block], dtype="<f4", order="C")
                child.stdin.write(memoryview(pcm).cast("B"))
            child.stdin.close()
            for line in child.stdout:
                fields = line.decode("ascii").split()
                if len(fields) == 3 and fields[0] == "progress":
                    done, total = map(int, fields[1:])
                    if progress and 0 <= done <= total and total > 0:
                        progress("analyzing_speakers", done, total)
                elif len(fields) == 2 and fields[0] == "model" and model is None:
                    model = fields[1]
                elif len(fields) == 5 and fields[0] == "turn" and model:
                    speaker = int(fields[3])
                    turns.append(dict(start=float(fields[1]), end=float(fields[2]),
                                      speaker=f"speaker_{speaker+1}" if speaker >= 0 else None,
                                      confidence=float(fields[4])))
                else:
                    raise ValueError("Malformed local speaker analysis")
            if child.wait() or not model or not turns:
                raise ValueError("Speaker analysis unavailable")
        except BaseException:
            child.kill()
            raise
    return turns, model
