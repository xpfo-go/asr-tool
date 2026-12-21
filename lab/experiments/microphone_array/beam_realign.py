"""Align changed crops only. Verify every reused utterance against the original audio."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from lab.experiments.microphone_array.beam_adaptive import reusable
from lab.experiments.microphone_array.beam_align import checked_rows, digest
from lab.experiments.microphone_array.beam_guard import read_source
from lab.experiments.microphone_array.beam_transcript import assemble


def partition(prior, predictions, folder, *, changed_audio=False):
    _, _, rows, fingerprints = read_source(prior, predictions)
    previous = {r["path"]: r for r in rows}
    target = assemble(folder)
    exclude = ()
    if changed_audio:
        exclude = target["replaced"]
        if (not exclude or len(set(exclude)) != len(exclude)
                or any(type(i) is not int or i not in range(len(target["groups"])) for i in exclude)
                or target["parent_decode"] != fingerprints["decode"]):
            raise ValueError("Unexpected audio replacement list")
    verified = {row["path"]: row for row in reusable(prior, folder, exclude=exclude)}
    cached, fresh = {}, []
    for g in target["groups"]:
        name = g["path"]
        old = verified.get(name)
        if old is None or old["text"] != g["text"]:
            fresh.append(name)
            continue
        source = previous[old["original_path"]]
        if source["sha256"] != old["original_sha256"]:
            raise ValueError("Original waveform changed")
        cached[name] = dict(source, path=name, sha256=g["sha256"],
                            reused_from=source["path"], original_alignment=fingerprints["alignment"])
    return target, cached, fresh


def run(prior, predictions, folder, model, python, output, *, changed_audio=False):
    if output.exists():
        raise FileExistsError(output)
    log = folder/"decode.jsonl"
    fingerprint = digest(log)
    target, records, fresh = partition(prior, predictions, folder, changed_audio=changed_audio)
    decoded = {r["path"]: r for r in map(json.loads, log.read_text().splitlines())}
    if fresh:
        with tempfile.TemporaryDirectory() as tmp:
            inputs, dest = Path(tmp)/"changed", Path(tmp)/"aligned"
            inputs.mkdir()
            mini = inputs/"decode.jsonl"
            with mini.open("x") as stream:
                for i, name in enumerate(fresh):
                    path = inputs/f"{i:05d}.wav"
                    path.symlink_to((folder/name).resolve(strict=True))
                    print(json.dumps(dict(decoded[name], path=path.name), ensure_ascii=False), file=stream)
            subprocess.run([str(python), str(Path(__file__).with_name("beam_align.py")),
                            str(model), str(dest), str(inputs)], check=True)
            raw = list(map(json.loads, (dest/"changed.jsonl").read_text().splitlines()))
            groups = list(map(json.loads, mini.read_text().splitlines()))
            list(checked_rows(groups, raw, digest(mini)))
            for name, row in zip(fresh, raw, strict=True):
                records[name] = dict(row, path=name)
    if digest(log) != fingerprint or assemble(folder) != target:
        raise ValueError("Changed transcript or source")
    rows = [dict(records[g["path"]], transcript=fingerprint) for g in target["groups"]]
    list(checked_rows(target["groups"], rows, fingerprint))
    with output.open("x") as stream:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False), file=stream)
    print(folder.name, "aligned", len(fresh), "reused", len(rows)-len(fresh), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("prior", "predictions", "folder", "model", "python", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--changed-audio", action="store_true", help="Realign explicitly replaced crops")
    args = parser.parse_args()
    run(args.prior, args.predictions, args.folder, args.model, args.python, args.output,
        changed_audio=args.changed_audio)
