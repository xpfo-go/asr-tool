"""Rebuild and audit ASCEND validation runs. Gaps are silence, not original room audio."""

import argparse
from collections import Counter, defaultdict
import io
import json
from pathlib import Path
import re

import numpy as np
import pyarrow.parquet as pq
import jiwer
import soundfile as sf

from evaluation.benchmarks.continuous_replay import deadline_counts, verified_settings, verify_intervals
from evaluation.benchmarks.live_evaluate import CACHE, score_live
from evaluation.metrics.metrics import english_word_counts, normalize
from research.recognition.mlx_qwen_candidate import LARGE_ID, Q8_ID
from evaluation.validation.onset_audit import openings
from evaluation.validation.provenance import sha256, validate_case
from evaluation.metrics.score_prefix import revisions

RATE = 16000


def longest_run(rows):
    """One run per session and speaker. Keep adjacent monolingual clips too."""
    runs = []
    last = None
    for row in sorted(rows, key=lambda item: item["offset"]):
        start = row["offset"]
        if last is not None and start < last:
            raise ValueError("Overlapping source clips")
        if last is None or start - last > RATE:
            runs.append([])
        runs[-1].append(row)
        last = start + row["length"]
    eligible = (r for r in runs if any(x["language"] == "mixed" for x in r))
    return max(eligible, key=lambda r: r[-1]["offset"] + r[-1]["length"] - r[0]["offset"])


def timed_row(row):
    session, speaker, *_, start, duration = Path(row["path"]).stem.split("_")
    if session != f"ses{row['session_id']}" or speaker != f"spk{row['original_speaker_id']}":
        raise ValueError("Wrong ASCEND session or speaker")
    length = round(float(duration) * RATE)
    if length <= 0 or length != round(row["duration"] * RATE):
        raise ValueError("Wrong ASCEND duration")
    return dict(row, offset=round(float(start) * RATE), length=length)


def assemble(key, run):
    blocks, words = [], []
    frames = 0
    last = run[0]["offset"]
    for row in run:
        gap = row["offset"] - last
        last = row["offset"] + row["length"]
        with sf.SoundFile(io.BytesIO(row["audio"]["bytes"])) as f:
            if (f.samplerate, f.channels, f.subtype) != (RATE, 1, "PCM_16") or abs(f.frames-row["length"]) > 4:
                raise ValueError("Unexpected ASCEND clip format or duration")
            samples = f.read(dtype="int16")
        blocks.extend([np.zeros(gap, dtype=np.int16), samples])
        frames += gap
        words.append(dict(start=frames/RATE, end=(frames+len(samples))/RATE,
                          source_start=row["offset"]/RATE, source_id=row["id"],
                          frame_delta=len(samples)-row["length"], language=row["language"],
                          text=row["transcription"]))
        frames += len(samples)
    return dict(id=key, duration=frames/RATE, domain="synthetic-ascend-timed",
                text_timing="utterance", words=words, text=" ".join(w["text"] for w in words)), np.concatenate(blocks)


def cases():
    from evaluation.benchmarks.evaluate import SOURCES
    path = CACHE / "sources/ascend-validation.parquet"
    if sha256(path) != SOURCES[path.name][1]:
        raise ValueError("ASCEND source checksum mismatch")
    groups = defaultdict(list)
    for row in pq.read_table(path).to_pylist():
        groups[row["session_id"], row["original_speaker_id"]].append(timed_row(row))
    for (session, speaker), rows in sorted(groups.items()):
        yield assemble(f"timed-ses{session}-spk{speaker}", longest_run(rows))


def verify_audio(path, original):
    with sf.SoundFile(path) as f:
        if (f.samplerate, f.channels, f.subtype) != (RATE, 1, "PCM_16") or not np.array_equal(
                f.read(dtype="int16"), original):
            raise ValueError("Audio differs from pinned ASCEND clips")
    return original.astype("float32") / 32768


def history_exhaustions(records, finals):
    """Legacy runs do not report this counter. Never infer zero for those."""
    entries = records[-1].get("history_exhausted")
    if entries is None and "history_tokens" not in records[0]:
        return None
    if not isinstance(entries, list):
        raise ValueError("Missing history exhaustion log")
    by_id = {f["utterance_id"]: f for f in finals}
    seen = set()
    for item in entries:
        key = item["utterance_id"], item["end_sample"]
        owner = by_id.get(key[0])
        if (key in seen or not owner or not records[0].get("history")
                or not round(owner["start"] * RATE) < key[1] <= owner["received_samples"]
                or item["final"] is not (key[1] == owner["received_samples"])
                or (item["final"] and owner.get("history_accepted") is not False)
                or (not item["final"] and not records[0].get("history_preview"))):
            raise ValueError("Invalid history exhaustion log")
        seen.add(key)
    return entries


def split_candidates(words, finals):
    """Diagnostic only. Require an exact reference word across adjacent endpoints."""
    matches = []
    for a, b in zip(finals, finals[1:]):
        if a["end"] != b["start"]:
            continue
        left = re.search(r"([a-zA-Z]+)[.,!?。！？、， ]*$", a["text"])
        right = re.match(r"[.,!?。！？、， ]*([a-zA-Z]+)", b["text"])
        if not left or not right:
            continue
        joined = (left[1] + right[1]).lower()
        if any(w["start"] < a["end"] < w["end"] and
               joined in re.findall("[a-z]+", w["text"].lower()) for w in words):
            matches.append(dict(time=a["end"], left=left[1], right=right[1]))
    return matches


def language_error_counts(words, reference_text, hypothesis_text):
    """Attribute character edits to the reference-unit language at that position.

    Insertions are charged to the following reference character, or the last
    reference unit at end of text. This is a diagnostic, not word-level WER.
    """
    if not words or any("language" not in w for w in words):
        return None
    reference = "".join(normalize(w["text"]).replace(" ", "") for w in words)
    hypothesis = normalize(hypothesis_text).replace(" ", "")
    owners = [w["language"] for w in words
              for _ in normalize(w["text"]).replace(" ", "")]
    if reference != normalize(reference_text).replace(" ", ""):
        raise ValueError("Reference language attribution does not cover text")
    counts = {lang: dict(reference=0, deletions=0, insertions=0, substitutions=0)
              for lang in ("zh", "en", "mixed")}
    for owner in owners:
        if owner not in counts:
            raise ValueError("Unknown ASCEND language label")
        counts[owner]["reference"] += 1
    for op in jiwer.process_characters(reference, hypothesis).alignments[0]:
        if op.type == "equal":
            continue
        index = min(op.ref_start_idx, max(0, len(owners) - 1))
        if not owners:
            raise ValueError("Cannot attribute edits to an empty reference")
        target = counts[owners[index]]
        if op.type == "insert":
            target["insertions"] += op.hyp_end_idx - op.hyp_start_idx
        elif op.type == "delete":
            target["deletions"] += op.ref_end_idx - op.ref_start_idx
        else:
            target["substitutions"] += op.ref_end_idx - op.ref_start_idx
    for row in counts.values():
        errors = row["deletions"] + row["insertions"] + row["substitutions"]
        row["errors"] = errors
        row["error_rate"] = errors / row["reference"] if row["reference"] else None
    return counts


def score_run(ref, pcm, records, common):
    settings = verified_settings(records[0], pcm)
    if settings.get("paced") is not True or settings.get("model") not in (LARGE_ID, Q8_ID):
        raise ValueError("Expected paced 8-bit Qwen3-ASR replay")
    if common is not None and common != settings:
        raise ValueError("Mixed settings or probe versions")
    row = score_live(ref, records, pcm=pcm)
    finals = [e for e in records if e["type"] == "final"]
    if [e["utterance_id"] for e in finals] != list(range(1, len(finals)+1)):
        raise ValueError("Expected serial finals")
    opts = {k: settings[k] for k in ("adaptive", "max_seconds", "quiet_frames", "soft_limit", "relative_pause")}
    opts["pause_deadline"] = settings.get("pause_deadline", False)
    verify_intervals(finals, pcm, RATE, opts)
    words = ref["words"]
    hypothesis = " ".join(e["text"] for e in finals)
    row.update(settings=records[0], revisions=revisions(records), clips=words,
               history_exhausted=history_exhaustions(records, finals),
               split_candidates=split_candidates(words, finals),
               english=english_word_counts(ref["text"], hypothesis),
               by_language=language_error_counts(words, ref["text"], hypothesis),
               deadline=deadline_counts(words, finals),
               opening_counts=Counter(o["status"] for o in openings(words, records)),
               boundaries_inside_clips=sum(any(w["start"] < e["end"] < w["end"] for w in words) for e in finals))
    return row, settings


def fixed_inputs(folder):
    pins = json.loads((CACHE / "ascend-selection.json").read_text())["reference_checksums"]
    for key in sorted(k for k in pins if k.endswith("-mixed-dev")):
        case = folder / key
        ref = json.loads((case / "reference.json").read_text())
        validate_case(case, ref, pins[key])
        wav = case / "audio.wav"
        pcm, rate = sf.read(wav, dtype="float32")
        if rate != RATE or pcm.ndim != 1:
            raise ValueError("Expected mono 16 kHz")
        yield ref, wav, pcm


def timed_inputs(folder):
    for ref, original in cases():
        wav = folder / (ref["id"] + ".wav")
        yield ref, wav, verify_audio(wav, original)


def main(folder, logs, fixed=False):
    if not logs:
        folder.mkdir()
        for ref, original in cases():
            sf.write(folder / (ref["id"] + ".wav"), original, RATE, subtype="PCM_16")
            print(ref["id"], ref["duration"], len(ref["words"]))
        return
    rows, common = [], None
    for ref, wav, pcm in (fixed_inputs if fixed else timed_inputs)(folder):
        key = ref["id"]
        path = logs / (key + ".jsonl")
        events = list(map(json.loads, path.read_bytes().splitlines()))
        row, common = score_run(ref, pcm, events, common)
        row.update(audio_sha256=sha256(wav), output_sha256=sha256(path))
        rows.append(row)
    if len(rows) != 11:
        raise ValueError("Expected all 11 validation runs")
    print(json.dumps(rows, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--logs", type=Path)
    parser.add_argument("--fixed", action="store_true", help="Score the original one-second gap cases")
    args = parser.parse_args()
    if args.fixed and not args.logs:
        parser.error("--fixed requires --logs")
    main(args.folder, args.logs, args.fixed)
