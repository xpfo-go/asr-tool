"""Secondary review of numeric dollar spans. Never replaces original WER or tag scores."""

import argparse
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
import re

from evaluation.validation.mono_audit import write
from evaluation.metrics.office_facts import anchors, inputs, literal, load_run

MULTIPLIER = {"thousand": 1000, "million": 10**6, "billion": 10**9, "trillion": 10**12}
NUMBER = re.compile(r"(\$)?([0-9]{1,12}(?:\.[0-9]{1,8})?)")


def dollars(words):
    """Strict forms only. No guessing an implicit currency, a range or a spoken number."""
    if not words or len(words) > 3:
        return None
    match = NUMBER.fullmatch(words[0])
    if not match:
        return None
    value = Decimal(match[2])
    if words[1:] in (["cent"], ["cents"]):
        return None if match[1] or "." in match[2] else value / 100
    rest = words[1:]
    if rest and rest[0] in MULTIPLIER:
        value *= MULTIPLIER[rest[0]]
        rest = rest[1:]
    if (match[1] and not rest) or (not match[1] and rest in (["dollar"], ["dollars"])):
        return value
    return None


def numeric_mentions(reference, text):
    ref = [literal(s) for s in reference["untimed_tokens"]]
    hyp = [literal(s) for s in text.split()]
    links = anchors(ref, hyp)
    for i, word in enumerate(ref):
        if not word.startswith("$") or not NUMBER.fullmatch(word):
            continue
        end = i + 1
        if end < len(ref) and ref[end] in MULTIPLIER:
            end += 1
        target = ref[i:end]
        expected = dollars(target)
        left, right = links.get(i-1), links.get(end)
        status = "unresolved"
        actual = []
        # Require the immediate context on both sides. A different number nearby
        # cannot repair a deleted mention. Retain skipped items in the denominator.
        if left is not None and right is not None and right > left:
            actual = hyp[left+1:right]
            observed = dollars(actual)
            if expected is not None and observed is not None:
                if expected == observed:
                    status = "literal" if actual == target else "equal_value"
                else:
                    status = "different_value"
            elif not actual:
                status = "empty_span"
        yield dict(index=i, source=" ".join(target), output=" ".join(actual), status=status,
                   reference_context=" ".join(ref[max(0, i-4):end+4]))


def summary(cache, run):
    refs = inputs(cache)
    calls, groups = {}, defaultdict(Counter)
    for key, text, _ in load_run(cache, run, refs):
        rows = list(numeric_mentions(refs[key], text))
        counts = Counter(r["status"] for r in rows)
        calls[key] = dict(counts=counts, rows=rows)
        groups[refs[key]["domain"]].update(counts)
    return dict(calls=calls, by_domain=groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "run", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.out, summary(args.cache, args.run))
