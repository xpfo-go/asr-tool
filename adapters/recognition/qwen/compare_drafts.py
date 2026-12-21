"""Add listening cues from another saved transcript without running ASR."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys

from draft_archive import milliseconds
from fact_review import compare, playback_hints


def validate(draft):
    digest = draft["source"]["sha256"]
    if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("Invalid recording fingerprint")
    offset = draft["source"].get("audio_start_ms", 0)
    if type(offset) is not int or offset < 0:
        raise ValueError("Invalid audio clock")
    duration = draft["duration"]
    if type(duration) not in (int, float) or not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid duration")
    paragraphs = draft["paragraphs"]
    if not isinstance(paragraphs, list) or not paragraphs:
        raise ValueError("No paragraphs to compare")
    limit = milliseconds(duration)
    for i, p in enumerate(paragraphs):
        start, end = p["start_ms"], p["end_ms"]
        if (type(p["id"]) is not int or p["id"] != i or type(start) is not int or type(end) is not int
                or not offset <= start <= end <= limit or not isinstance(p["text"], str) or not p["text"].strip()):
            raise ValueError("Invalid paragraph")
    return digest, offset


def add_checks(draft, other, other_id):
    if validate(draft) != validate(other) or abs(draft["duration"] - other["duration"]) > .1:
        raise ValueError("Different original recordings")
    try:
        hints = playback_hints(draft)
    except (AttributeError, KeyError, ValueError, TypeError, OverflowError, IndexError):
        hints = {}
    paragraphs = draft["paragraphs"]
    # Keep earlier cues and their fact_index stable, even when a second
    # comparison finds the same disagreement with a different playback span.
    added = 0
    for owner, check in compare(paragraphs, other["paragraphs"], hints=hints,
                                start_ms=draft["source"].get("audio_start_ms", 0),
                                limit_ms=milliseconds(draft["duration"])):
        checks = paragraphs[owner].setdefault("fact_checks", [])
        if any(all(c[key] == check[key] for key in ("kinds", "primary", "alternate")) for c in checks):
            continue
        checks.append(dict(check, compared_document_id=other_id))
        added += 1
    review = draft.setdefault("fact_review", {"model": "saved_transcript"})
    review["count"] = sum(len(p.get("fact_checks", [])) for p in paragraphs)
    review["compared_document_id"] = other_id
    review["added"] = added
    return draft


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("primary", type=Path)
    parser.add_argument("alternate", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        primary = args.primary.read_bytes()
        alternate = args.alternate.read_bytes()
        if primary == alternate:
            raise ValueError("Choose a different draft")
        draft = add_checks(json.loads(primary), json.loads(alternate), hashlib.sha256(alternate).hexdigest())
        data = json.dumps(draft, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
        with args.output.open("xb") as f:
            f.write(data)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, AttributeError, RecursionError):
        sys.exit("Cannot compare drafts. Check the recording, transcript formats and unused output path.")


if __name__ == "__main__":
    main()
