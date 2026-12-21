"""Recreate the six local development replays from a pinned CoVoST 2 shard (CC BY-NC 4.0)."""

import argparse
from hashlib import sha256 as digest
from pathlib import Path
import random
import subprocess
import tempfile

import numpy as np
import pyarrow.parquet as pq

from evaluation.datasets.fixtures import write_case
from evaluation.validation.provenance import sha256


def prepare(shard, cache):
    if sha256(shard) != "0db67ca546dbfdd8389869887c098d460a02f7e3932eb040f576d0a17dcf63b8":
        raise ValueError("Unexpected CoVoST 2 validation shard")
    rows = sorted(random.Random(20261217).sample(range(7766), 30))
    reader = pq.ParquetFile(shard)
    with tempfile.TemporaryDirectory() as work:
        mp3 = Path(work) / "clip.mp3"
        for offset in range(0, len(rows), 5):
            frames = 0
            pieces, units, clips = [], [], []
            for index in rows[offset:offset + 5]:
                group, pos = divmod(index, 100)
                row = reader.read_row_group(group, columns=["audio", "sentence"]).slice(pos, 1).to_pylist()[0]
                data = row["audio"]["bytes"]
                mp3.write_bytes(data)
                raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(mp3), "-ar", "16000",
                                               "-ac", "1", "-f", "f32le", "-"], timeout=30)
                samples = np.frombuffer(raw, dtype="<f4")
                if not samples.size or not row["sentence"].strip():
                    raise ValueError("Empty CoVoST 2 clip or reference")
                units.append(dict(start=frames / 16000, end=(frames + len(samples)) / 16000,
                                  text=row["sentence"], speaker=None))
                clips.append(dict(row=index, sha256=digest(data).hexdigest()))
                pieces.extend([samples, np.zeros(16000, dtype=np.float32)])
                frames += len(samples) + 16000
            ref = dict(id=f"covost-english-qa-{offset:02d}-dev", corpus="covost", domain="english-read-replay",
                       duration=frames / 16000, split="dev", language="en",
                       text=" ".join(w["text"] for w in units), words=units, turns=[], text_timing="utterance",
                       speaker_scoring_applicable=False, source_clips=clips)
            if (cache / "cases" / ref["id"]).exists():
                raise FileExistsError(ref["id"])
            write_case(cache, ref, np.concatenate(pieces))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shard", type=Path)
    parser.add_argument("--cache", type=Path, default=Path(__file__).resolve().parents[2] / ".cache/evaluation")
    args = parser.parse_args()
    prepare(args.shard, args.cache)
