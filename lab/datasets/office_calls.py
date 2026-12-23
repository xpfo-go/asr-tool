"""Pinned Earnings-21 development calls, without Eval-10 or fabricated timestamps."""

import argparse
import ast
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
from lab.datasets.catalog import workspace
import subprocess
import tempfile

from lab.validation.provenance import sha256

REV = "c05ab6fd8b4b627d123c922a22a39e993dd37635"
BASE = "https://github.com/revdotcom/speech-datasets/tree/" + REV + "/earnings21"
# Shortest non-Eval-10 call in each of the three sectors with shortest such calls.
CALLS = {
    "4386541": (1097.1, 16000, 2, "07b30c7449b96c8d1955caff79ccd35a5d2db8ce",
                "9498879cbb3e3824e046cef54ef4bf2900a66763", "2068e3a11f67fe64b9dbd3dc8e18c274f27b4e04"),
    "4384683": (1476.776, 24000, 1, "a992698eb2556b0318a4578280208605a5ae2b70",
                "9340309e4cca879358d744fefa89b5e0ee89d105", "b337cc3c511118ef7c069d1e1a30c6e0f4847872"),
    "4367318": (1720.832, 24000, 1, "becc9db963a1c8950acd0c296deba684d8fd0180",
                "a0b5a9023ee4c68181713ec9dbb8273352b402e1", "338a9404a75486f00abe7ff44a02cdf6ca76a52a")
}


def source(folder, name, oid, fetch):
    path = folder / name
    if fetch and not path.exists():
        partial = folder / (name + ".part")
        url = "https://api.github.com/repos/revdotcom/speech-datasets/git/blobs/" + oid
        subprocess.run(["curl", "-fsSL", "--max-time", "600", "-H",
                        "Accept: application/vnd.github.raw+json", url, "-o", str(partial)], check=True)
        verify_blob(partial, oid)
        partial.rename(path)
    verify_blob(path, oid)
    return path


def verify_blob(path, oid):
    # Git blob IDs include the unfiltered byte count and a NUL separator.
    digest = hashlib.sha1(f"blob {path.stat().st_size}\0".encode("ascii"))
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != oid:
        raise ValueError(f"Different upstream blob for {path.name}")


def parse(nlp, sidecar):
    tags = json.loads(sidecar.read_text())
    with nlp.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="|", quoting=csv.QUOTE_NONE))
    spans = defaultdict(list)
    for i, row in enumerate(rows):
        if (len(row["token"].split()) != 1 or not row["speaker"].isdigit()
                or row["ts"] or row["endTs"] or None in row):
            raise ValueError("Unexpected Earnings-21 token schema or timing")
        ids = ast.literal_eval(row["wer_tags"])
        if not isinstance(ids, list) or not all(isinstance(k, str) for k in ids):
            raise ValueError("Invalid entity index")
        for k in ids:
            spans[k].append(i)
    if not rows or not spans or set(tags) != set(spans):
        raise ValueError("Missing tokens or unmatched entity sidecar")
    entities = []
    for key, positions in spans.items():
        first, last = positions[0], positions[-1]
        if positions != list(range(first, last + 1)):
            raise ValueError("Discontinuous entity")
        entities.append(dict(id=key, kind=tags[key]["entity_type"], begin=first, end=last+1))
    return [r["token"] for r in rows], [r["speaker"] for r in rows], entities


def prepare(cache, folder, key, fetch):
    from lab.datasets.fixtures import write_case
    import numpy as np
    duration, rate, channels, mp3, tokens, tags = CALLS[key]
    media = source(folder, key+".mp3", mp3, fetch)
    nlp = source(folder, key+".nlp", tokens, fetch)
    sidecar = source(folder, key+".wer_tag.json", tags, fetch)
    words, speakers, entities = parse(nlp, sidecar)
    streams = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
        "stream=channels,sample_rate", "-of", "json", str(media)]))["streams"]
    if len(streams) != 1 or (streams[0]["channels"], int(streams[0]["sample_rate"])) != (channels, rate):
        raise ValueError("Input layout changed")
    cmd = ["ffmpeg", "-v", "error", "-xerror", "-i", str(media)]
    if channels == 2:
        cmd.extend(["-af", "pan=mono|c0=0.5*c0+0.5*c1"])
    raw = subprocess.check_output(cmd + ["-ar", "16000", "-f", "f32le", "-"], timeout=90)
    audio = np.frombuffer(raw, dtype="<f4")
    if abs(len(audio)/16000 - duration) > .2 or not np.isfinite(audio).all():
        raise ValueError("Incomplete call")
    kind = "mono" if channels == 1 else "downmix"
    uid = f"earnings21-{kind}-{key}-dev"
    ref = dict(id=uid, corpus="earnings21", recording=key, domain="english-call-"+kind,
               split="dev", language="en", duration=len(audio)/16000, source=BASE,
               source_audio_sha256=sha256(media), annotations_sha256=sha256(nlp),
               entity_sha256=sha256(sidecar), source_channels=channels, source_sample_rate=rate,
               synthetic_replay=False, source_interval=[0, len(audio)/16000],
               license="CC-BY-SA-4.0 for transcripts and alignment text only",
               attribution="Rev.com, Earnings-21, Del Rio et al. (2021)",
               text=" ".join(words), text_timing=None, turns=[], speaker_scoring_applicable=False,
               untimed_tokens=words, file_local_speakers=speakers, entities=entities)
    if (cache / "cases" / uid).exists():
        raise FileExistsError(uid)
    write_case(cache, ref, audio)
    return uid, sha256(cache / "cases" / uid / "reference.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--cache", type=Path, default=workspace())
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    args.folder.mkdir(exist_ok=True)
    dest = args.cache / "earnings21-selection.json"
    if dest.exists():
        parser.error("Refusing to replace a frozen selection")
    (args.cache / "cases").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.cache) as tmp:
        staging = Path(tmp)
        checks = dict(prepare(staging, args.folder, k, args.download) for k in CALLS)
        if any((args.cache / "cases" / key).exists() for key in checks):
            parser.error("Refusing to overwrite existing calls")
        for key in checks:
            (staging / "cases" / key).rename(args.cache / "cases" / key)
        with dest.open("x") as f:
            json.dump(dict(revision=REV, reference_checksums=checks), f, indent=2)
