"""Deterministic vocabulary extraction from prior English documents, no ASR inputs."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess

from evaluation.validation.provenance import sha256

# Keep candidate selection independent of reference and recognizer vocabulary.
WORD = re.compile(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9-]{1,23}(?![A-Za-z0-9])")
PHRASE = re.compile(r"\b[A-Z][a-z]{2,}(?: +[A-Z][a-z]{2,}){1,2}\b")


def extract(text):
    spellings = Counter(WORD.findall(text))
    acronyms = [t for t in spellings if sum(c.isupper() for c in t) >= 2 and not t.endswith("-")]
    phrases = Counter(" ".join(p.split()) for p in PHRASE.findall(text))

    def ranked(items, counts, cap):
        return sorted((t for t in items if counts[t] >= 2), key=lambda t: (-counts[t], t))[:cap]

    return ranked(acronyms, spellings, 20) + ranked(phrases, phrases, 10)


def collect(pdf):
    text = subprocess.check_output(["pdftotext", "-layout", str(pdf), "-"], timeout=45).decode()
    terms = extract(text)
    if not terms:
        raise ValueError("No repeated English terms")
    return dict(document_sha256=sha256(pdf), terms=terms)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document", type=Path)
    args = parser.parse_args()
    print(json.dumps(collect(args.document), indent=2))
