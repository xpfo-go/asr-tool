"""Create a separate meeting draft with local speaker review cues, never relabel it."""

import argparse
from collections import Counter
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import subprocess

from compare_drafts import validate
from draft_archive import fingerprint, letters, milliseconds
from moss_meeting import MAX_SECONDS, MAX_TOKENS, MODEL, PROMPT, local_model, paragraphs
from qwen_mlx import LARGE_ID, SAMPLE_RATE, decoded_windows, publish
from speaker_draft import token_spans


def timed_words(draft):
    """Recover word owners by position, including repeated phrases."""
    parts = draft["paragraphs"]
    if letters("".join(p["text"] for p in parts)) != letters("".join(
            w["result"]["text"] for w in draft["windows"])):
        raise ValueError("Expected unedited meeting text")
    cursor = 0
    for window, entry in zip(draft["windows"], draft["playback"]["windows"], strict=True):
        spans = token_spans(window, entry)
        for start, end, text in spans:
            while cursor < len(parts) and parts[cursor]["end_ms"] <= start:
                cursor += 1
            if cursor >= len(parts):
                raise ValueError("Missing speaker paragraph")
            p = parts[cursor]
            if start < p["start_ms"] or end > p["end_ms"]:
                raise ValueError("Word outside its paragraph")
            yield start, end, letters(text), p


def disagreements(words, segments, offset):
    """Only link local and global voices that are mutual majorities in this window."""
    left = "".join(w[2] for w in words)
    right = "".join(letters(s["text"]) for s in segments)
    source = [i for i, w in enumerate(words) for _ in w[2]]
    other = [s for s in segments for _ in letters(s["text"])]
    votes, local, acoustic = Counter(), Counter(), Counter()
    matches = [[] for _ in words]
    for a, b, size in SequenceMatcher(None, left, right, autojunk=False).get_matching_blocks():
        for k in range(size):
            i = source[a + k]
            start, end, _, p = words[i]
            segment = other[b + k]
            if (p["overlap"] or start >= offset + segment["end_ms"]
                    or end <= offset + segment["start_ms"]):
                continue
            who, key = p["speaker"], segment["speaker"]
            matches[i].append(key)
            if who:
                votes[key, who] += 1
                local[key] += 1
                acoustic[who] += 1
    mapping = {key: who for (key, who), n in votes.items()
               if 2 * n > max(local[key], acoustic[who])}
    for (start, end, text, p), ids in zip(words, matches):
        if len(ids) != len(text) or len(set(ids)) != 1:
            continue
        suggested = mapping.get(ids[0])
        if suggested and suggested != p["speaker"]:
            yield p, dict(start_ms=start, end_ms=end, candidate=suggested)


def add_checks(draft, windows):
    """Each input window has an independent speaker numbering scheme."""
    if "speaker_check_model" in draft or any("speaker_checks" in p for p in draft["paragraphs"]):
        raise ValueError("Already reviewed. Use the original meeting draft.")
    words = list(timed_words(draft))
    if not words:
        raise ValueError("No aligned meeting words")
    cursor = 0
    for start, end, segments in windows:
        begin = cursor
        while cursor < len(words) and words[cursor][0] < end:
            cursor += 1
        for p, cue in disagreements(words[begin:cursor], segments, start):
            cues = p.setdefault("speaker_checks", [])
            if cues and cues[-1]["candidate"] == cue["candidate"] and cues[-1]["end_ms"] == cue["start_ms"]:
                cues[-1]["end_ms"] = cue["end_ms"]
            else:
                cues.append(cue)
    if cursor != len(words):
        raise ValueError("Missing speaker windows")
    draft["speaker_check_model"] = MODEL


def recognize(model, audio, offset):
    import numpy as np

    size = MAX_SECONDS * SAMPLE_RATE
    for pos in range(0, len(audio), size):
        data = np.asarray(audio[pos:pos + size], dtype=np.float32)
        length = milliseconds(len(data) / SAMPLE_RATE)
        start = offset + milliseconds(pos / SAMPLE_RATE)
        turns = []
        if np.any(data):
            result = model.generate(data, temperature=0., prompt=PROMPT, max_tokens=MAX_TOKENS)
            if result.generation_tokens >= MAX_TOKENS:
                raise ValueError("Incomplete speaker review")
            turns = paragraphs(result.text.strip(), length)
        yield start, start + length, turns


def review_draft(draft, audio, model_dir, progress):
    """Commit cues only after all windows have decoded successfully."""
    if not draft["speakers_available"] or draft["model"] != LARGE_ID or draft["settings"]["language"] != "Chinese":
        raise ValueError("Expected a Chinese Qwen meeting draft")
    candidate = dict(draft, paragraphs=[p.copy() for p in draft["paragraphs"]])
    with local_model(model_dir) as model:
        def chunks():
            progress("analyzing_speakers", 0, len(audio))
            for start, end, turns in recognize(model, audio, 0):
                yield start, end, turns
                progress("analyzing_speakers", min(len(audio), end * SAMPLE_RATE // 1000), len(audio))
        add_checks(candidate, chunks())
    draft.update(candidate)


def check(recording, original, model_dir, output):
    import numpy as np
    if (Path(__file__).parent / "paragraph_audio.py").is_file():
        from paragraph_audio import audio_start_ms, probe_command
    else:
        from src.domains.transcripts.paragraph_audio import audio_start_ms, probe_command

    if os.path.lexists(output):
        raise FileExistsError("Choose an unused output path")
    draft = json.loads(original.read_bytes())
    digest, offset = validate(draft)
    if (draft["model"] != LARGE_ID or not draft["speakers_available"]
            or draft["settings"]["language"] != "Chinese" or fingerprint(recording) != digest):
        raise ValueError("Expected the original recording and a Chinese Qwen meeting draft")
    metadata = json.loads(subprocess.check_output(probe_command(recording.resolve()), timeout=15))
    if (len(metadata["streams"]) != 1 or metadata["streams"][0]["channels"] not in (1, 2)
            or audio_start_ms(metadata) != offset):
        raise ValueError("Unexpected audio clock")
    with decoded_windows(recording, np.asarray, metadata["streams"][0]) as audio:
        if abs(milliseconds(len(audio) / SAMPLE_RATE) + offset - milliseconds(draft["duration"])) > 1:
            raise ValueError("Duration mismatch")
        with local_model(model_dir) as model:
            add_checks(draft, recognize(model, audio, offset))
    if fingerprint(recording) != digest:
        raise ValueError("Recording changed during review")
    publish(output, json.dumps(draft, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("original", type=Path)
    parser.add_argument("-m", "--model-dir", type=Path, default=Path(__file__).resolve().parents[1] / "overlap-model")
    parser.add_argument("-o", "--output", type=Path, required=True)
    try:
        check(**vars(parser.parse_args()))
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Speaker review failed: {error}\n")
