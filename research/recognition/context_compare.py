"""Paired raw draft checks for independently extracted context on mono development audio."""

import argparse
from collections import Counter, defaultdict
import hashlib
from pathlib import Path
import re

from research.recognition.context_terms import collect
from evaluation.benchmarks.evaluate import row_checksum
from evaluation.metrics.metrics import english_word_counts, error_counts
from research.recognition.mlx_qwen_candidate import LARGE_ID, transcript, vocabulary
from evaluation.validation.mono_audit import inventory, read, write
from evaluation.metrics.office_facts import inputs, screen
from research.meetings.overlap_errors import check_coverage
from evaluation.validation.provenance import sha256
from evaluation.metrics.quality import index

# Document association is metadata only, never a feature of the recognizer.
DOCUMENTS = {
    "ACRX": ("NASDAQ_ACRX.pdf", "3d16e5a63bc76bbd97ae61f10abc4cabdd7c2dc4d98f74e7d71c2356a58e70d6"),
    "OGS": ("NYSE_OGS.pdf", "b09537e352b1ecc860f6995baf1cca883ee1448c02a64563410e7e6c9d9bd0e0"),
}
COMPANIES = {"4367318": "ACRX", "4384683": "OGS"}


def document_terms(folder, name):
    pdf, digest = DOCUMENTS[name]
    data = read(folder / (name + ".json"))
    if data["document_sha256"] != digest or data != collect(folder / pdf):
        raise ValueError("Document or extracted terms changed")
    terms = data["terms"]
    if len(terms) != 30 or vocabulary(", ".join(terms)) != terms:
        raise ValueError("Unexpected vocabulary")
    return terms


def term_changes(terms, reference, baseline, candidate):
    """Whole-token counts. Equal counts cannot establish the position or meaning."""
    for term in terms:
        pattern = re.compile(r"(?<![a-z0-9'-])" + r"\s+".join(map(re.escape, term.split()))
                             + r"(?![a-z0-9'-])", re.I | re.ASCII)
        n, a, b = (len(pattern.findall(t)) for t in (reference, baseline, candidate))
        yield dict(term=term, reference=n, before=a, after=b,
                   restored=max(0, min(n, b)-min(n, a)), lost=max(0, min(n, a)-min(n, b)),
                   new_excess=max(0, b-max(n, a)), absent_excess=max(0, b-a) if not n else 0)


def changes(ref, baseline, candidate):
    for a, b in zip(screen(ref, baseline), screen(ref, candidate), strict=True):
        if a["id"] != b["id"]:
            raise ValueError("Unpaired entity")
        yield dict(kind=a["kind"], id=a["id"], before=int(a["literal_match"]),
                   after=int(b["literal_match"]), gained=int(b["literal_match"] and not a["literal_match"]),
                   lost=int(a["literal_match"] and not b["literal_match"]), n=1)


def run(folder, refs, terms, language):
    manifest = read(folder / "manifest.json")
    rows = index(read(folder / "report.json"))
    prompt = ", ".join(terms)
    request = dict(candidate="qwen3-mlx-1.7b-8bit", language=language, speakers=False,
                   window_seconds=60, prompt=prompt)
    if (manifest["requested_settings"] != request or not manifest["network_denied"]
            or set(rows) != set(refs) or set(manifest["references"]) != set(refs)
            or manifest["models"]["model.safetensors"]["sha256"] != LARGE_ID.split("#")[1]):
        raise ValueError("Unexpected run settings or membership")
    settings = dict(backend="mlx", language=language, window_policy="fixed_nonoverlapping",
                    window_seconds=60, max_tokens=8192, token_budget_per_second=32,
                    min_token_budget=64, retry_min_input_seconds=4, temperature=0)
    if terms:
        settings["vocabulary_sha256"] = hashlib.sha256(prompt.encode()).hexdigest()
    result = {}
    for key, ref in refs.items():
        row = rows[key]
        output = folder / (key + ".json")
        raw = read(output)
        actual = {k: v for k, v in raw["settings"].items() if k not in ("elapsed_seconds", "model_load_seconds")}
        if (row["split"] != "dev" or ref["split"] != "dev" or row["domain"] != ref["domain"]
                or row["speaker_scoring_applicable"] or not row["network_denied"]
                or row["manifest_sha256"] != sha256(folder / "manifest.json")
                or row["row_sha256"] != row_checksum(row) or row["binary_sha256"] != manifest["binary_sha256"]
                or row["audio_sha256"] != ref["audio_sha256"]
                or row["reference_sha256"] != manifest["references"][key]
                or row["output_sha256"] != sha256(output) or row["log_sha256"] != sha256(folder / (key + ".log"))
                or raw["model"] != LARGE_ID or row["model"] != LARGE_ID or actual != settings
                or raw["settings"] != row["decoding_settings"] or raw["speakers_available"]):
            raise ValueError(f"Unverified output or different configuration for {key}")
        check_coverage(raw["windows"], round(ref["duration"] * 16000))
        text = transcript(raw["windows"])
        if text != raw["text"]:
            raise ValueError("Changed draft")
        chars = ref["domain"] == "code-switch-replay"
        score = error_counts(ref["text"], text, characters=chars)
        english = english_word_counts(ref["text"], text)
        if ((score["errors"], score["length"]) !=
                (row["character_errors" if chars else "word_errors"],
                 row["reference_characters" if chars else "reference_words"])
                or (english["errors"], english["length"]) !=
                (row["english_word_errors"], row["reference_english_words"])):
            raise ValueError("Changed raw score")
        result[key] = dict(text=text, bounds=[(w["start"], w["end"], w["samples"], w["token_budget"])
                                            for w in raw["windows"]], score=score, english=english,
                           seconds=row["elapsed_seconds"], rss=row["resources"]["peak_sampled_tree_rss_bytes"],
                           manifest=row["manifest_sha256"])
    return manifest, result


def paired(before, after, ref, terms):
    from research.recognition.money_probe import numeric_mentions

    if before["bounds"] != after["bounds"]:
        raise ValueError("Different window boundaries")
    left, right = before["text"], after["text"]
    data = dict(terms=list(term_changes(terms, ref["text"], left, right)))
    for label, result in (("before", before), ("after", after)):
        data[label] = {k: v for k, v in result.items() if k not in ("text", "bounds")}
        if "untimed_tokens" in ref:
            data[label]["dollars"] = Counter(x["status"] for x in numeric_mentions(ref, result["text"]))
    if "untimed_tokens" in ref:
        data["entities"] = list(changes(ref, left, right))
    return data


def totals(rows, fields):
    return {field: sum(r[field] for r in rows) for field in fields}


def pool(files):
    output = {}
    for label in ("before", "after"):
        rows = [p[label] for p in files.values()]
        info = dict(seconds=round(sum(r["seconds"] for r in rows), 2), max_rss=max(r["rss"] for r in rows))
        for metric in ("score", "english"):
            counts = totals([r[metric] for r in rows], ("length", "errors", "insertions", "deletions", "substitutions"))
            info[metric] = dict(**counts, rate=counts["errors"]/counts["length"] if counts["length"] else None)
        if "dollars" in rows[0]:
            info["dollars"] = sum((r["dollars"] for r in rows), Counter())
        output[label] = info
    entities = defaultdict(list)
    for p in files.values():
        for row in p.get("entities", []):
            entities[row["kind"]].append(row)
    output["entities"] = {kind: totals(rows, ("n", "before", "after", "gained", "lost"))
                          for kind, rows in entities.items()}
    output["terms"] = totals([t for p in files.values() for t in p["terms"]],
                             ("restored", "lost", "new_excess", "absent_excess"))
    output["delta_errors"] = {key: p["after"]["score"]["errors"] - p["before"]["score"]["errors"]
                              for key, p in files.items()}
    return dict(summary=output, files=files)


def same_run_settings(base, trial, refs):
    expected = dict(base, references={key: base["references"][key] for key in refs},
                    requested_settings=dict(base["requested_settings"], prompt=trial["requested_settings"]["prompt"]))
    if trial != expected:
        raise ValueError("Control and treatment differ beyond prompt or case selection")


def compare(cache, root, previous, corpus):
    language = "Chinese" if corpus == "mixed" else "auto"
    mono = corpus == "mono"
    refs = inputs(cache) if mono else inventory(cache / "cases", previous)
    historical, old = run(previous, refs, [], language)
    if mono:
        refs = {k: r for k, r in refs.items() if r["source_channels"] == 1}
        if {r["recording"] for r in refs.values()} != set(COMPANIES):
            raise ValueError("Expected both native mono calls")
    else:
        domain = "code-switch-replay" if corpus == "mixed" else "english-read-replay"
        if any(r["domain"] != domain for r in refs.values()):
            raise ValueError("Wrong replay domain")

    def folder(suffix):
        return root.with_name(root.name + "-" + suffix)

    base, control = run(folder(corpus + "-repeat"), refs, [], language)
    if (base["references"] != {k: historical["references"][k] for k in refs}
            or base["models"] != historical["models"]):
        raise ValueError("Changed historical inputs or model")
    result = dict(historical={k: dict(manifest=old[k]["manifest"], same_text=old[k]["text"] == control[k]["text"],
                                      same_bounds=old[k]["bounds"] == control[k]["bounds"],
                                      score=old[k]["score"]) for k in refs})
    terms = {name: document_terms(root, name) for name in DOCUMENTS}
    groups = {ref["recording"]: {key: ref} for key, ref in refs.items()} if mono else {corpus: refs}
    for condition in (("related", "unrelated") if mono else ("unrelated",)):
        pairs = {}
        for label, subset in groups.items():
            name = "ACRX"  # Fixed unrelated control for both replay domains.
            if mono:
                own = COMPANIES[label]
                name = own if condition == "related" else next(n for n in terms if n != own)
            manifest, candidate = run(folder(label + "-" + condition), subset, terms[name], language)
            same_run_settings(base, manifest, subset)
            for key, ref in subset.items():
                pairs[key] = dict(document=name, **paired(control[key], candidate[key], ref, terms[name]))
        result[condition] = pool(pairs)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("root", type=Path, help="Directory of frozen PDF/JSON inputs and prefix of run names")
    parser.add_argument("previous", type=Path, help="Historical no-prompt run")
    parser.add_argument("corpus", choices=("mono", "mixed", "english"))
    args = parser.parse_args()
    write(args.root / (args.corpus + "-comparison.json"), compare(args.cache, args.root, args.previous, args.corpus))
