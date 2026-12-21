"""Read-only development audit. Neither model agreement nor flags adjudicate labels."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256 as digest
import json
from pathlib import Path
import random
import re
import wave

import jiwer

from evaluation.metrics.metrics import normalize
from evaluation.validation.provenance import sha256, validate_case


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    with path.open("x") as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


def sample(ids, seed, n):
    if len(ids) != len(set(ids)) or n < 1:
        raise ValueError("Expected distinct IDs and a positive sample size")
    return random.Random(seed).sample(sorted(ids), min(len(ids), n))


def inventory(root, folder):
    manifest = read(folder / "manifest.json")
    refs = {}
    for key, checksum in sorted(manifest["references"].items()):
        if not re.fullmatch(r"[a-zA-Z0-9_-]+-dev", key):
            raise ValueError("Development cases only")
        case = root / key
        ref = read(case / "reference.json")
        if ref["split"] != "dev" or not ref["words"]:
            raise ValueError("Missing development units")
        validate_case(case, ref, checksum)
        refs[key] = ref
    if not refs or len({r["corpus"] for r in refs.values()}) != 1:
        raise ValueError("Use one complete development corpus at a time")
    return refs


def freeze(root, folder, seed, n):
    refs = inventory(root, folder)
    ids = [f"{key}/{i}" for key, r in refs.items() for i in range(len(r["words"]))]
    return dict(seed=seed, population=len(ids), requested=n,
                manifest=sha256(folder / "manifest.json"), random=sample(ids, seed, n))


def align(ref, hypothesis, words=False):
    """Project one whole-file optimum. Attach insertions to the next unit or last at EOF."""
    def tokens(text):
        text = normalize(text)
        return text.split() if words else list(text.replace(" ", ""))

    units = ref["words"]
    lengths = [len(tokens(u["text"])) for u in units]
    owners = [i for i, size in enumerate(lengths) for _ in range(size)]
    if not owners or [t for u in units for t in tokens(u["text"])] != tokens(ref["text"]):
        raise ValueError("Reference units must reconstruct the transcript")
    compare = jiwer.process_words if words else jiwer.process_characters
    join = " " if words else ""
    hyp = tokens(hypothesis)
    result = compare(join.join(tokens(ref["text"])), join.join(hyp))
    rows = [dict(length=n, insert=0, delete=0, substitute=0, errors=0, aligned=[]) for n in lengths]
    for op in result.alignments[0]:
        left = op.ref_end_idx - op.ref_start_idx
        right = op.hyp_end_idx - op.hyp_start_idx
        for j in range(max(left, right)):
            idx = min(op.ref_start_idx + min(j, left), len(owners) - 1)
            row = rows[owners[idx]]
            if op.type != "equal":
                row[op.type] += 1
                row["errors"] += 1
            if j < right:
                row["aligned"].append(hyp[op.hyp_start_idx + j])
    if [c for r in rows for c in r["aligned"]] != hyp:
        raise ValueError("Lost output units")
    for row in rows:
        row["aligned"] = join.join(row["aligned"])
    return rows


def verified(folder, refs):
    from evaluation.benchmarks.evaluate import row_checksum
    manifest = read(folder / "manifest.json")
    rows = read(folder / "report.json")
    if (set(manifest["references"]) != set(refs) or len(rows) != len(refs)
            or {r["id"] for r in rows} != set(refs)):
        raise ValueError("Mismatched run membership")
    outputs = {}
    for row in rows:
        key = row["id"]
        ref = refs[key]
        path = folder / (key + ".json")
        if (row["split"] != "dev" or row["network_denied"] is not True
                or row["speaker_scoring_applicable"] or row["audio_sha256"] != ref["audio_sha256"]
                or row["reference_sha256"] != manifest["references"][key]
                or sha256(folder / "manifest.json") != row["manifest_sha256"]
                or sha256(path) != row["output_sha256"]
                or ("row_sha256" in row and row_checksum(row) != row["row_sha256"])):
            raise ValueError(f"Unverified ASR run {folder.name}/{key}")
        raw = read(path)
        text = (" ".join(w["result"]["text"] for w in raw["windows"])
                if "windows" in raw else raw["text"])
        words = ref["domain"] in ("english-read-replay", "english-meeting")
        aligned = align(ref, text, words)
        if (sum(r["errors"] for r in aligned) != row["word_errors" if words else "character_errors"]
                or sum(r["length"] for r in aligned) != row["reference_words" if words else "reference_characters"]):
            raise ValueError("Original score cannot be reproduced")
        outputs[key] = aligned
    return outputs


def stratum(row):
    if not row["errors"]:
        return "match"
    if row["length"] and row["delete"] == row["length"]:
        return "omitted"
    kinds = [k for k in ("delete", "insert", "substitute") if row[k]]
    return kinds[0] if len(kinds) == 1 else "multiple"


def flags(unit, units):
    text = unit["text"]
    return [name for name, present in [
        ("latin_parenthesis", re.search(r"[(（][^()（）]*[A-Za-z][^()（）]*[)）]", text)),
        ("digits", re.search(r"\d", text)), ("unknown", "[UNK]" in text),
        ("negation", re.search(r"不|没|无|未|否|别|不能|禁止|\b(?:not|never|no)\b", text, re.I)),
        ("overlap", any(u["speaker"] != unit["speaker"] and u["start"] < unit["end"]
                        and u["end"] > unit["start"] for u in units))
    ] if present]


def select(rows, draw, per_group):
    selected = dict.fromkeys(draw["random"], "random")
    strata = defaultdict(list)
    for key, row in rows.items():
        if key not in selected and row["errors"]:
            strata[stratum(row)].append(key)
    for name, ids in sorted(strata.items()):
        selected.update(dict.fromkeys(sample(ids, f'{draw["seed"]}/{name}', per_group), name))
    return selected, {name: len(ids) for name, ids in strata.items()}


def audit(root, folder, draw, per_group, comparisons):
    if freeze(root, folder, draw["seed"], draw["requested"]) != draw:
        raise ValueError("Different frozen sample")
    refs = inventory(root, folder)
    baseline = verified(folder, refs)
    others = {}
    for other in comparisons:
        if read(other / "manifest.json")["references"] != read(folder / "manifest.json")["references"]:
            raise ValueError("Mismatched reference fingerprints")
        others[other.name] = verified(other, refs)
    rows = {}
    for key, ref in refs.items():
        for i, (unit, result) in enumerate(zip(ref["words"], baseline[key], strict=True)):
            rows[f"{key}/{i}"] = dict(**unit, **result, flags=flags(unit, ref["words"]),
                                      alternatives={n: a[key][i]["aligned"] for n, a in others.items()})
    selected, sizes = select(rows, draw, per_group)

    def total(items):
        return dict(units=len(items), **{k: sum(r[k] for r in items)
                                        for k in ("length", "errors", "delete", "insert", "substitute")})

    tags = sorted({f for r in rows.values() for f in r["flags"]})
    return dict(run=folder.name, draw=draw, totals=total(list(rows.values())), remainder=sizes,
                review_counts=Counter(selected.values()),
                random_matched=sum(not rows[k]["errors"] for k in draw["random"]),
                flags={f: total([r for r in rows.values() if f in r["flags"]]) for f in tags},
                review={k: dict(rows[k], group=g, status="pending") for k, g in selected.items()})


def excerpt(source, start, end, target):
    with wave.open(str(source), "rb") as audio:
        if audio.getparams()[:3] != (1, 2, 16000):
            raise ValueError("Expected mono PCM16 at 16 kHz")
        a, b = round(start * 16000), round(end * 16000)
        if not 0 <= a < b <= audio.getnframes() + 1:
            raise ValueError("Invalid reference interval")
        audio.setpos(a)
        data = audio.readframes(b - a)
        if len(data) != 2 * (min(b, audio.getnframes()) - a):
            raise ValueError("Truncated source")
    with target.open("xb") as f, wave.open(f, "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        out.writeframes(data)
    return sha256(target)


def export(root, folder, report, out, headsets):
    refs = inventory(root, folder)
    out.mkdir()
    (out / "blind").mkdir()
    near = {}
    if headsets:
        near = read(headsets / "hashes.json")
        (out / "near").mkdir()
    checked = set()
    for uid, item in report["review"].items():
        key, idx = uid.split("/")
        ref = refs[key]
        unit = ref["words"][int(idx)]
        label = digest(f'{report["draw"]["seed"]}/{uid}'.encode()).hexdigest()[:20] + ".wav"
        item["clip"] = label
        item["audio_sha256"] = ref["audio_sha256"]
        item["clip_sha256"] = excerpt(root / key / "audio.wav", unit["start"], unit["end"],
                                      out / "blind" / label)
        if headsets:
            if ref["corpus"] != "ali":
                raise ValueError("Only AliMeeting has headset controls")
            stem = ref["recording"].rsplit("_", 1)[0] + "_" + unit["speaker"]
            path = headsets / (stem + ".wav")
            if path not in checked:
                if sha256(path) != near[path.name]:
                    raise ValueError("Changed headset")
                checked.add(path)
            item["headset_sha256"] = near[path.name]
            item["near_sha256"] = excerpt(path, unit["start"], unit["end"], out / "near" / label)
    write(out / "review.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("run", type=Path)
    parser.add_argument("draw", type=Path)
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--random", type=int, default=25)
    parser.add_argument("--per-group", type=int, default=5)
    parser.add_argument("--compare", type=Path, action="append", default=[])
    parser.add_argument("--headsets", type=Path)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    if args.export:
        report = audit(args.cases, args.run, read(args.draw), args.per_group, args.compare)
        export(args.cases, args.run, report, args.export, args.headsets)
    else:
        write(args.draw, freeze(args.cases, args.run, args.seed, args.random))
