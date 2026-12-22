"""Pinned SpeechIO ZH00000 debug clips. No claim of continuous timing or speaker IDs."""

import argparse
from collections import defaultdict
import hashlib
import io
from pathlib import Path
import random
import re

import numpy as np
import pyarrow.parquet as pq
import soundfile as sf

from lab.datasets.fixtures import write_case
from lab.validation.mono_audit import sample, write
from lab.validation.provenance import sha256

REV = "bdba6aa3daeddb2996eaa31c44bbdf633a07a31f"
SOURCE = (f"https://huggingface.co/datasets/yuekai/speechio_test/resolve/{REV}/"
          "SPEECHIO_ASR_ZH00000/test-00000-of-00001.parquet")
SHA = "f2d9838b7efb49cba921a03ca358372beb8a27b26c8c30612a62923457b7f102"
SOURCES = {"Mo78NorEv-A": 308, "gIvg5f_U7PE": 303, "rFV7wdEX-Mo": 268}
SEED = 20261219


def blocks(rows, source, size=32):
    if len(rows) < 2*size or size < 1:
        raise ValueError("Need two disjoint blocks")
    rng = random.Random(f"{SEED}/{source}")
    middle = len(rows)//2
    for lo, hi in ((0, middle), (middle, len(rows))):
        start = rng.randint(lo, hi-size)
        yield rows[start:start+size]


def repeated_frames(a, b):
    """Detect an exact suffix/prefix match of at least 256 samples, including silence."""
    if min(len(a), len(b)) < 256:
        return 0
    data, prefix = a.tobytes(), b[:256].tobytes()
    pos = data.find(prefix, max(0, (len(a)-len(b))*2))
    while pos != -1:
        size = len(a)-pos//2
        if pos % 2 == 0 and np.array_equal(a[-size:], b[:size]):
            return size
        pos = data.find(prefix, pos+1)
    return 0


def read_rows(path):
    if sha256(path) != SHA:
        raise ValueError("Incorrect SpeechIO file")
    grouped = defaultdict(dict)
    digests = set()
    for batch in pq.ParquetFile(path).iter_batches(batch_size=32):
        for row in batch.to_pylist():
            name = row["segment_id"]
            match = re.fullmatch(r"([A-Za-z0-9_-]+)_([0-9]{4})-[0-9]+", name)
            if not match or Path(row["original_full_path"]).name != name + ".wav":
                raise ValueError("Unexpected clip ID")
            key, index = match[1], int(match[2])
            data = row["audio"]["bytes"]
            digest = hashlib.sha256(data).hexdigest()
            if digest in digests or index in grouped[key]:
                raise ValueError("Duplicate clip")
            digests.add(digest)
            with sf.SoundFile(io.BytesIO(data)) as audio:
                if ((audio.format, audio.channels, audio.samplerate, audio.subtype) != ("WAV", 1, 16000, "PCM_16")
                        or not audio.frames or round(row["duration"] * 16000) != audio.frames):
                    raise ValueError("Changed waveform format or duration")
                grouped[key][index] = (name, audio.read(dtype="int16"), row["text"], digest)
    if {k: len(v) for k, v in grouped.items()} != SOURCES:
        raise ValueError("Incomplete video sources")
    return {k: [data[i] for i in sorted(data)] for k, data in sorted(grouped.items())}


def replay(source, part, rows):
    pieces, units, clips = [], [], []
    frames = 0
    for name, pcm, text, digest in rows:
        if not text.strip():
            raise ValueError("Missing reference")
        if pieces:
            pieces.append(np.zeros(16000, dtype=np.int16))
            frames += 16000
        start = frames / 16000
        frames += len(pcm)
        pieces.append(pcm)
        units.append(dict(text=text, start=start, end=frames/16000, speaker=None))
        clips.append(dict(path=name+".wav", sha256=digest, replay_interval=[start, frames/16000]))
    ref = dict(id=f"speechio-zh00000-{source}-{part}-dev", recording=source, corpus="speechio",
               domain="mandarin-conference-replay", split="dev", upstream_split="test", upstream_subset="ZH00000",
               source=SOURCE, source_sha256=SHA, source_channels=1, selected_channel=0, language="zh",
               attribution="SpeechIO / SpeechColab, packaged by yuekai", speaker_ids_available=False,
               speaker_scoring_applicable=False, text_timing="utterance", synthetic_replay=True,
               replay_gap_seconds=1, duration=frames/16000, source_clips=clips, words=units, turns=[],
               text=" ".join(u["text"] for u in units))
    return ref, np.concatenate(pieces)


def prepare(cache, path):
    selection = cache / "speechio-selection.json"
    if selection.exists() or list((cache / "cases").glob("speechio-zh00000-*-dev")):
        raise FileExistsError("Preserve the existing development draw")
    grouped = read_rows(path)
    refs, overlaps, ids, selected = {}, [], [], set()
    for source, rows in grouped.items():
        for part, block in enumerate(blocks(rows, source)):
            ref, samples = replay(source, part, block)
            write_case(cache, ref, samples)
            key = ref["id"]
            refs[key] = sha256(cache / "cases" / key / "reference.json")
            ids.extend(f"{key}/{i}" for i in range(len(block)))
            selected.update(name for name, *_ in block)
        for left, right in zip(rows, rows[1:]):
            count = repeated_frames(left[1], right[1])
            if count:
                overlaps.append(dict(first=left[0], second=right[0], samples=count,
                                     both_selected=left[0] in selected and right[0] in selected))
    write(selection, dict(seed=SEED, reference_checksums=refs, random=sample(ids, SEED, 25),
                          source_sha256=SHA, overlaps=overlaps, development_sources=SOURCES,
                          total_samples=sum(len(r[1]) for group in grouped.values() for r in group),
                          selected_samples=sum(len(r[1]) for group in grouped.values()
                                               for r in group if r[0] in selected)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("parquet", type=Path)
    args = parser.parse_args()
    prepare(args.cache, args.parquet)
