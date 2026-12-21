"""Select restored audio unless it adds a phrase from a simultaneous masked beam."""

import argparse
import json
from pathlib import Path

from lab.experiments.microphone_array.beam_align import checked_rows, digest
from lab.experiments.microphone_array.beam_transcript import assemble
from lab.experiments.microphone_array.spatial_score import compact


def grams(text, n):
    chars = compact(text)
    return {chars[i:i+n] for i in range(len(chars)-n+1)}


def conflicts(original, restored, n=4):
    """Only consult the frozen original peers. Selection is independent of iteration order."""
    if n < 2:
        raise ValueError("Expected at least two characters")
    known = [grams(g["text"], n) for g in original]
    rejected = {}
    for i, (old, new) in enumerate(zip(original, restored, strict=True)):
        if any(old[k] != new[k] for k in ("path", "direction", "spans", "separated")):
            raise ValueError("Changed audio geometry")
        if len(old["spans"]) == 1 and old != new:
            raise ValueError("Unexpected change to a continuous crop")
        novel = grams(new["text"], n) - known[i]
        if not novel:
            continue
        a, b = old["spans"][0][0], old["spans"][-1][1]
        peers = [j for j, peer in enumerate(original) if peer["direction"] != old["direction"]
                 and peer["spans"][0][0] < b and peer["spans"][-1][1] > a
                 and not known[j].isdisjoint(novel)]
        if peers:
            rejected[i] = peers
    return rejected


def read_source(folder, predictions):
    log = folder/"decode.jsonl"
    fingerprint = digest(log)
    meta = assemble(folder)
    lines = log.read_text().splitlines()
    path = predictions/(folder.name+".jsonl")
    rows = list(map(json.loads, path.read_text().splitlines()))
    list(checked_rows(meta["groups"], rows, fingerprint))
    if digest(log) != fingerprint:
        raise ValueError("Source transcript changed")
    return meta, lines, rows, dict(decode=fingerprint, alignment=digest(path))


def paired(original, restored, predictions, restored_predictions):
    sources = [read_source(original, predictions), read_source(restored, restored_predictions)]
    base, trial = (s[0] for s in sources)
    if any(base[k] != trial[k] for k in ("samples", "source", "directions", "count_provided")):
        raise ValueError("Different meeting inputs")
    return sources


def write_choice(original, restored, sources, output, chosen, selection):
    base = sources[0][0]
    output.mkdir()
    groups, aligned = [], []
    log = output/"decode.jsonl"
    with log.open("x") as stream:
        for i in range(len(base["groups"])):
            take = int(i in chosen)
            meta, lines, rows, _ = sources[take]
            group = meta["groups"][i]
            name = group["path"]
            (output/name).symlink_to(((original, restored)[take]/name).resolve(strict=True))
            groups.append({k: v for k, v in group.items() if k != "text"})
            print(lines[i], file=stream)
            aligned.append(rows[i])
    (output/"groups.json").write_text(json.dumps(dict(base, groups=groups), indent=2))
    assembled = assemble(output)
    # Rebind only rows verified against their own source transcript and audio.
    fingerprint = digest(log)
    with (output.parent/(output.name+".jsonl")).open("x") as stream:
        for row, group in zip(aligned, assembled["groups"], strict=True):
            if row["sha256"] != group["sha256"] or row["path"] != group["path"]:
                raise ValueError("Selected alignment mismatch")
            print(json.dumps(dict(row, transcript=fingerprint), ensure_ascii=False), file=stream)
    evidence = dict(selection, sources=[s[3] for s in sources], decode=fingerprint)
    (output/"selection.json").write_text(json.dumps(evidence, indent=2))


def select(original, restored, predictions, restored_predictions, output, n=4):
    sources = paired(original, restored, predictions, restored_predictions)
    base, trial = (s[0] for s in sources)
    rejected = conflicts(base["groups"], trial["groups"], n)
    chosen = {i for i, g in enumerate(base["groups"]) if i not in rejected and len(g["spans"]) > 1}
    write_choice(original, restored, sources, output, chosen, dict(n=n, rejected=rejected))
    print(output.name, len(rejected), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("original", "restored", "predictions", "restored_predictions", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--size", type=int, default=4)
    args = parser.parse_args()
    select(args.original, args.restored, args.predictions, args.restored_predictions,
           args.output, args.size)
