"""Paired standalone decoding of ASCEND validation mixed clips."""

import argparse
import hashlib
import json
from pathlib import Path
from lab.datasets.catalog import workspace
import time
import wave

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
CACHE = workspace()


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def prepare(source, audio_dir, manifest_path):
    import pyarrow.parquet as pq
    import soundfile as sf
    from lab.benchmarks.evaluate import SOURCES
    from lab.benchmarks.mixed_replay import cases
    from lab.validation.provenance import sha256

    if sha256(source) != SOURCES["ascend-validation.parquet"][1]:
        raise ValueError("ASCEND validation source checksum mismatch")
    replay_ids = {w["source_id"] for ref, _ in cases() for w in ref["words"]
                  if w["language"] == "mixed"}
    rows = {r["id"]: r for r in pq.read_table(source).to_pylist() if r["id"] in replay_ids}
    if len(rows) != len(replay_ids) or len(rows) != 47:
        raise ValueError("Unexpected ASCEND mixed validation selection")
    audio_dir.mkdir(parents=True)
    manifest = []
    for row in sorted(rows.values(), key=lambda r: (r["session_id"], r["original_speaker_id"], r["id"])):
        pcm_bytes = row["audio"]["bytes"]
        pcm, rate = sf.read(__import__("io").BytesIO(pcm_bytes), dtype="int16")
        if rate != 16000 or pcm.ndim != 1:
            raise ValueError("Expected ASCEND mono PCM16 at 16 kHz")
        path = audio_dir / f"{row['id']}.wav"
        sf.write(path, pcm, rate, subtype="PCM_16")
        manifest.append(dict(id=row["id"], session=row["session_id"],
                             speaker=row["original_speaker_id"], duration=row["duration"],
                             text=row["transcription"], wav=str(path.resolve()),
                             pcm_sha256=hashlib.sha256(pcm.astype("<i2", copy=False).tobytes()).hexdigest()))
    manifest_path.write_text(json.dumps(dict(source_sha256=sha256(source),
                                              selection="all mixed-labelled source clips in the 11 "
                                              "longest mixed-containing validation replays",
                                              clips=manifest), ensure_ascii=False, indent=2) + "\n")


def decode(manifest_path, model_dir, output):
    from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID, decode_windows, transcript
    weights = model_dir / "model.safetensors"
    if not weights.is_file() or not LARGE_ID.endswith("#" + file_sha256(weights)):
        raise ValueError("Expected pinned Qwen3-ASR 1.7B 8-bit model")
    import mlx.core as mx
    from mlx_audio.stt.utils import load_model
    model = load_model(str(model_dir.resolve()))
    mx.eval(model.parameters())
    manifest = json.loads(manifest_path.read_text())
    results = []
    for row in manifest["clips"]:
        with wave.open(row["wav"], "rb") as stream:
            if (stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) != (16000, 1, 2):
                raise ValueError("Unexpected prepared audio")
            raw = stream.readframes(stream.getnframes())
        samples = np.frombuffer(raw, dtype="<i2")
        if hashlib.sha256(samples.tobytes()).hexdigest() != row["pcm_sha256"]:
            raise ValueError("Prepared PCM checksum mismatch")
        pcm = samples.astype("float32") / 32768
        paired = []
        for language in (None, "Chinese"):
            started = time.perf_counter()
            text = transcript(decode_windows(model, pcm, 16000, 20, 8192, mx.eval,
                                             language=language))
            paired.append(dict(language=language or "auto", text=text,
                               decode_seconds=time.perf_counter() - started))
        results.append(dict(id=row["id"], modes=paired))
    report = dict(model=LARGE_ID, model_sha256=file_sha256(weights),
                  source_sha256=manifest["source_sha256"], probe_sha256=file_sha256(Path(__file__)),
                  selection=manifest["selection"], clip_count=len(results), results=results)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


def score_report(manifest, report):
    from lab.metrics.metrics import error_counts, english_word_counts
    if report["source_sha256"] != manifest["source_sha256"] or len(report["results"]) != len(manifest["clips"]):
        raise ValueError("Mismatched mixed-clip run")
    refs = {r["id"]: r for r in manifest["clips"]}
    totals = {}
    rows = []
    for result in report["results"]:
        ref = refs[result["id"]]
        for mode in result["modes"]:
            mode["character"] = error_counts(ref["text"], mode["text"], True)
            mode["english"] = english_word_counts(ref["text"], mode["text"])
            rows.append((result["id"], mode))
    for language in ("auto", "Chinese"):
        selected = [m for _, m in rows if m["language"] == language]
        ce = sum(m["character"]["errors"] for m in selected)
        cn = sum(m["character"]["length"] for m in selected)
        we = sum(m["english"]["errors"] for m in selected)
        wn = sum(m["english"]["length"] for m in selected)
        totals[language] = dict(character=dict(errors=ce, length=cn, rate=ce / cn),
                                english=dict(errors=we, length=wn, rate=we / wn),
                                worst_clip=max((m["character"]["error_rate"], ident)
                                               for ident, m in rows if m["language"] == language))
    report["scored_modes"] = totals
    return totals


def score(manifest_path, results_path):
    manifest = json.loads(manifest_path.read_text())
    report = json.loads(results_path.read_text())
    totals = score_report(manifest, report)
    results_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(totals, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--source", type=Path, default=CACHE / "sources/ascend-validation.parquet")
    prep.add_argument("--audio-dir", type=Path, required=True)
    prep.add_argument("--manifest", type=Path, required=True)
    run = sub.add_parser("decode")
    run.add_argument("--manifest", type=Path, required=True)
    run.add_argument("--model-dir", type=Path, required=True)
    run.add_argument("--output", type=Path, required=True)
    score_parser = sub.add_parser("score")
    score_parser.add_argument("--manifest", type=Path, required=True)
    score_parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.source, args.audio_dir, args.manifest)
    elif args.command == "decode":
        decode(args.manifest, args.model_dir, args.output)
    else:
        score(args.manifest, args.results)


if __name__ == "__main__":
    main()
