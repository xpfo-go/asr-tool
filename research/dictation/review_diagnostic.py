"""Score two independent human review files separately from the untouched ASR report."""

import argparse
from collections import Counter
from pathlib import Path

from evaluation.metrics.metrics import error_counts
from evaluation.validation.mono_audit import freeze, inventory, read, verified, write
from evaluation.validation.provenance import sha256

CAUSES = {"reference", "not_spoken", "number_format", "oral_variant", "order",
          "asr", "correct", "unclear"}


def consensus(items, reviews, checksum):
    if len(reviews) != 2 or len({r["reviewer"].strip().casefold() for r in reviews}) != 2:
        raise ValueError("Require two distinct reviewers")
    for review in reviews:
        if (not review["reviewer"].strip() or review["review_sha256"] != checksum
                or not set(review["decisions"]).issubset(items)):
            raise ValueError("Wrong review batch")
    edits, counts = {}, {"random": Counter(), "stratified": Counter()}
    for uid, item in items.items():
        decisions = [r["decisions"].get(uid) for r in reviews]
        group = counts["random" if item["group"] == "random" else "stratified"]
        choices = []
        for decision in decisions:
            if decision is None:
                continue
            cause, text = decision["cause"], decision["text"]
            if (cause not in CAUSES or not isinstance(text, str) or not decision["evidence"].strip()
                    or decision["clip_sha256"] != item["clip_sha256"]):
                raise ValueError("Invalid review decision or wrong audio")
            if cause in {"correct", "asr", "order", "unclear"} and text != item["text"]:
                raise ValueError("Cannot rewrite this category")
            if not text.strip() and cause != "not_spoken":
                raise ValueError("Empty reviewed text")
            choices.append((cause, text))
        if len(choices) != 2 or choices[0] != choices[1] or choices[0][0] == "unclear":
            group["pending"] += 1
            continue
        cause, text = choices[0]
        group[cause] += 1
        if text != item["text"]:
            edits[uid] = text
    return edits, counts


def diagnose(cases, run, batch, reviews):
    report = read(batch)
    draw = report["draw"]
    if freeze(cases, run, draw["seed"], draw["requested"]) != draw:
        raise ValueError("Source manifest or draw changed")
    refs = inventory(cases, run)
    aligned = verified(run, refs)
    items = report["review"]
    if set(draw["random"]) != {k for k, r in items.items() if r["group"] == "random"}:
        raise ValueError("Random roster changed")
    for uid, item in items.items():
        key, index = uid.split("/")
        unit = refs[key]["words"][int(index)]
        if (uid != f"{key}/{int(index)}" or int(index) < 0 or any(item[k] != unit[k] for k in unit)
                or item["audio_sha256"] != refs[key]["audio_sha256"]
                or Path(item["clip"]).name != item["clip"]
                or sha256(batch.parent / "blind" / item["clip"]) != item["clip_sha256"]):
            raise ValueError("Wrong reference or audio clip")
    edits, counts = consensus(items, [read(p) for p in reviews], sha256(batch))
    original, diagnostic = Counter(), Counter()
    for key, ref in refs.items():
        characters = ref["domain"] not in ("english-read-replay", "english-meeting")
        unit_texts = [edits.get(f"{key}/{i}", u["text"]) for i, u in enumerate(ref["words"])]
        hypothesis = (" " if not characters else "").join(r["aligned"] for r in aligned[key])
        for stats, text in ((original, ref["text"]), (diagnostic, " ".join(unit_texts))):
            score = error_counts(text, hypothesis, characters)
            stats.update({k: v for k, v in score.items() if k != "error_rate"})
    for stats in (original, diagnostic):
        stats["error_rate"] = stats["errors"] / stats["length"] if stats["length"] else None
    if any(original[k] != report["totals"][k] for k in ("errors", "length")):
        raise ValueError("Original score changed")
    return dict(version=1, manifest=draw["manifest"], batch_sha256=sha256(batch),
                reviews=[sha256(p) for p in reviews], counts=counts, diagnostic_edits=edits,
                original=original, diagnostic_only=diagnostic)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cases", "run", "batch", "first", "second", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, diagnose(args.cases, args.run, args.batch, [args.first, args.second]))
