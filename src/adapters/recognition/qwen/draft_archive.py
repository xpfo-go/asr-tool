"""Add desktop playback paragraphs to an unchanged local ASR draft."""

import hashlib
import json
import math
import re
import subprocess
import unicodedata


def fingerprint(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def milliseconds(seconds):
    # Match positive Swift .rounded(), including exact half milliseconds.
    return math.floor(seconds * 1000 + .5)


def present_on_video_clock(draft, offset, track):
    """Convert once, after alignment, speaker analysis and review on decoded PCM."""
    decoded = draft["duration"]
    declared = float(track["duration"])
    rate = int(track["sample_rate"])
    if rate <= 0 or not -.001 <= decoded - declared <= 1024 / rate + .001:
        raise ValueError("Audio length disagrees with the media timeline")
    limit = min(milliseconds(decoded), milliseconds(declared))
    draft["source"]["audio_start_ms"] = offset
    draft["decoded_duration"] = decoded
    draft["duration"] = (offset + limit) / 1000

    def shift(interval):
        for key in ("start", "end"):
            interval[key] = min(draft["duration"], interval[key] + offset / 1000)

    for group in ("windows", "speaker_turns", "initial_speaker_turns", "language_checks"):
        for entry in draft.get(group, []):
            shift(entry)
            if "original" in entry:
                shift(entry["original"])
            if entry["start"] >= entry["end"]:
                raise ValueError("Interval outside the playable track")
    for entry in draft.get("playback", {}).get("windows", []):
        for token in entry["tokens"]:
            shift(token)
    for p in draft["paragraphs"]:
        clips = [c["clip"] for c in p.get("fact_checks", []) if "clip" in c]
        for interval in [p, *clips, *p.get("speaker_checks", [])]:
            interval["start_ms"] += offset
            interval["end_ms"] = offset + min(limit, interval["end_ms"])
            if interval["start_ms"] >= interval["end_ms"]:
                raise ValueError("Excerpt outside the playable track")


def letters(text):
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c for c in normalized if c.isalnum() or c == "'")


def playback_end(recording, duration):
    """Account for the final padded AAC frame without changing the ASR timeline."""
    end = milliseconds(duration)
    if recording.suffix.lower() not in {".m4a", ".m4b", ".mp4", ".mov", ".aac"}:
        return end
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe", "-select_streams", "a",
             "-show_entries", "stream=codec_name,sample_rate,start_time,duration", "-of", "json",
             str(recording.absolute())], check=True, capture_output=True, timeout=15)
        stream, = json.loads(result.stdout)["streams"]
        if stream["codec_name"] == "aac" and abs(float(stream["start_time"])) < .001:
            declared = float(stream["duration"])
            rate = int(stream["sample_rate"])
            if rate > 0 and 0 < declared < duration and duration - declared <= 1024 / rate + .001:
                return milliseconds(declared)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        pass
    return end


# Do not cut at decimals, domain names or punctuation inside an English word.
BOUNDARY = re.compile(r"""(?:[。！？!?]+|[.](?=\s|$)|[；;])["'”’」』）)]*\s*""")
CLAUSE = re.compile(r"(?:，|,(?=\s))\s*(?!\s|\d)")


def split_long_sentence(text, begin, end, left, right, offsets):
    """Prefer short replay intervals without cutting a token or inventing a timestamp."""
    if right - left > 15:
        candidates = []
        for match in CLAUSE.finditer(text, begin, end):
            cut = match.end()
            when = offsets.get(len(letters(text[:cut])))
            if when is None or not left + 3 <= when <= right - 3:
                continue
            if letters(text[begin:cut]) and letters(text[cut:end]):
                candidates.append((abs((left + right) / 2 - when), cut, when))
        if candidates:
            _, cut, when = min(candidates)
            yield from split_long_sentence(text, begin, cut, left, when, offsets)
            yield from split_long_sentence(text, cut, end, when, right, offsets)
            return
    yield left, right, text[begin:end]


def playback_tokens(window, entry):
    """Validate the entire text, including any final word without a seek time."""
    if not entry or entry["status"] not in ("aligned", "partial"):
        return [], ""
    suffix = letters(entry.get("untimed_suffix", ""))
    if bool(suffix) != (entry["status"] == "partial"):
        return [], ""
    previous = window["start"]
    words = []
    for token in entry["tokens"]:
        word = letters(token["text"])
        a, b = token["start"], token["end"]
        if not word or not previous <= a <= b <= window["end"]:
            return [], ""
        words.append(word)
        previous = b
    if not words or "".join(words) + suffix != letters(window["result"]["text"]):
        return [], ""
    return entry["tokens"], suffix


def pieces(window, entry):
    """Cut only between aligned tokens. Return the original window on ambiguity."""
    text = window["result"]["text"]
    if not text.strip():
        return []
    start, end = window["start"], window["end"]
    whole = [(start, end, text)]
    tokens, _ = playback_tokens(window, entry)
    if not tokens:
        return whole

    offsets = {}
    count = 0
    for token in tokens:
        offsets[count] = token["start"]
        count += len(letters(token["text"]))

    result = []
    begin = 0
    for boundary in BOUNDARY.finditer(text):
        cut = boundary.end()
        offset = len(letters(text[:cut]))
        when = offsets.get(offset)
        if (when is None or not letters(text[begin:cut]) or
                not milliseconds(start) < milliseconds(when) < milliseconds(end)):
            continue
        result.extend(split_long_sentence(text, begin, cut, start, when, offsets))
        start, begin = when, cut
    result.extend(split_long_sentence(text, begin, len(text), start, end, offsets))
    return result


def attach_archive(draft, recording, original_hash):
    """Bind links to the original media, never the resampled decoder waveform."""
    entries = draft.get("playback", {}).get("windows", [])
    limit = playback_end(recording, draft["duration"])
    paragraphs = []
    for i, window in enumerate(draft["windows"]):
        entry = entries[i] if i < len(entries) and entries[i]["window"] == i else None
        for start, end, text in pieces(window, entry):
            left, right = milliseconds(start), min(limit, milliseconds(end))
            if right <= left:
                # A nonempty sub-millisecond tail still belongs in the draft.
                if not paragraphs:
                    raise ValueError("No playable recording interval")
                paragraphs[-1]["text"] += " " + text.strip()
                continue
            paragraphs.append(dict(id=len(paragraphs), start_ms=left, end_ms=right, speaker=None,
                                   overlap=False, timing="approximate", text=text.strip()))
    if fingerprint(recording) != original_hash:
        raise ValueError("Recording changed during recognition")
    draft.update(source=dict(file_name=recording.name, sha256=original_hash), paragraphs=paragraphs)
