"""Search contiguous transcript paragraphs without altering archived text."""

from itertools import islice
from typing import Protocol, Sequence
import unicodedata


class Paragraph(Protocol):
    id: int
    text: str
    start_ms: int
    end_ms: int
    speaker: str | None


def _mixed_boundary(left: str, right: str) -> bool:
    """Only Han and English letters may share an optional space."""
    if "a" <= left <= "z":
        left, right = right, left
    return ("a" <= right <= "z" and not left.isnumeric()
            and unicodedata.name(left, "").startswith("CJK UNIFIED IDEOGRAPH-"))


def search_text(text: str) -> str:
    """Fold typography for lookup only. Keep numbers, signs and word boundaries."""
    folded = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    words = folded.split()
    if len(words) < 2:
        return "".join(words)
    parts = [words[0]]
    for word in words[1:]:
        if not _mixed_boundary(parts[-1][-1], word[0]):
            parts.append(" ")
        parts.append(word)
    return "".join(parts)


def search_paragraphs(paragraphs: Sequence[Paragraph], start: int, needle: str):
    """Page by start ID so a phrase at the page boundary keeps both citations."""
    left = search_text(paragraphs[start].text) if paragraphs else ""
    for p in islice(paragraphs, start, None):
        following = paragraphs[p.id + 1] if p.id + 1 < len(paragraphs) else None
        right = search_text(following.text) if following else ""
        continuation = None
        if (following and p.start_ms < p.end_ms == following.start_ms < following.end_ms
                and not (p.speaker and following.speaker and p.speaker != following.speaker)
                and left and right and left[-1].isalpha() and right[0].isalpha()
                and not left[-1].isnumeric() and not right[0].isnumeric()):
            # Never fuse numeric fields or join two English words into one.
            gap = " " if left[-1].isascii() and right[0].isascii() else ""
            width = len(needle) - 1
            if width and needle in left[-width:] + gap + right[:width]:
                continuation = following
        if continuation or needle in left:
            yield p, continuation
        left = right
