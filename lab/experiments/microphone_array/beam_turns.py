"""An additional reading order for aligned four-direction array drafts."""

import math
import re
from collections import defaultdict

from lab.experiments.microphone_array.spatial_score import compact


def boundaries(segment, entry, gap_ms):
    """Return original text offsets with absolute seek hints. Keep whole failed groups."""
    text = segment["text"]
    start, end = segment["start"], segment["end"]
    if not 0 <= start < end:
        raise ValueError("Invalid source interval")
    if entry["status"] in ("window_only", "empty"):
        return [(0, start)]
    tokens = entry["tokens"]
    if entry["status"] != "aligned" or not tokens:
        raise ValueError("Missing alignment")
    previous = start
    normalized = []
    pauses = {}
    length = 0
    for token in tokens:
        a, b = token["start"], token["end"]
        chars = compact(token["text"])
        if not chars or not previous <= a <= b <= end or a >= end:
            raise ValueError("Invalid token timing")
        if length and a-previous >= gap_ms/1000-1e-6:
            pauses[length] = a
        normalized.append(chars)
        length += len(chars)
        previous = b
    if "".join(normalized) != compact(text):
        raise ValueError("Alignment text mismatch")
    cuts = [(0, tokens[0]["start"])]
    offset = 0
    for match in re.finditer(r"[。！？，；]+[”’」』）]*", text):
        j = len(compact(text[:match.end()]))
        if j in pauses and min(j-offset, length-j) >= 2:
            cuts.append((match.end(), pauses[j]))
            offset = j
    return cuts


def reading_order(draft, gap_ms=960):
    """Build a separate view. Keep each original segment and playback index addressable."""
    if not math.isfinite(gap_ms) or gap_ms <= 0:
        raise ValueError("Expected a positive minimum pause")
    if draft["estimated_directions"] != 4:
        raise ValueError("Expected four directions")
    if draft.get("playback", {}).get("status") != "available":
        raise ValueError("Expected a playback index")
    parts = []
    streams = defaultdict(str)
    segments = draft["segments"]
    for i, (s, entry) in enumerate(zip(segments, draft["playback"]["segments"], strict=True)):
        if entry["segment"] != i:
            raise ValueError("Playback order changed")
        streams[s["direction"]] += s["text"]
        cuts = boundaries(s, entry, gap_ms)
        for j, (offset, start) in enumerate(cuts):
            stop = cuts[j+1][0] if j+1 < len(cuts) else len(s["text"])
            parts.append(dict(segment=i, direction=s["direction"], start=start, begin=offset,
                              stop=stop, text=s["text"][offset:stop], timing=entry["status"]))
    parts.sort(key=lambda p: (p["start"], p["segment"]))
    output = []
    for part in parts:
        if output and output[-1]["segment"] == part["segment"]:
            output[-1]["text"] += part["text"]
            output[-1]["stop"] = part["stop"]
        else:
            output.append(part)
    rebuilt = defaultdict(str)
    for part in output:
        rebuilt[part["direction"]] += part["text"]
    if streams != rebuilt:
        raise ValueError("A direction changed word order")
    return dict(status="available", pause_ms=gap_ms, approximate=True, pieces=output,
                text="\n".join(f'方向 {p["direction"]}　{p["text"]}' for p in output))
