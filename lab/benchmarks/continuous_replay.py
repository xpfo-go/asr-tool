"""Reproducible, unspliced AliMeeting development excerpts for paced ASR."""

import argparse
import hashlib
import json
from pathlib import Path
import wave

import jiwer
import soundfile as sf

from lab.benchmarks.live_evaluate import CACHE, score_live
from lab.experiments.dictation.live_display import stable_character_delays
from lab.metrics.metrics import error_counts, normalize
from lab.experiments.meetings.overlap_errors import diagnose
from lab.validation.provenance import sha256, validate_case
from lab.metrics.score_prefix import revisions

KEYS = ("ali-R8001_M8004_MS801-full-dev", "ali-R8007_M8010_MS803-full-dev",
        "ali-R8009_M8018_MS809-full-dev")


OTHER_KEYS = ("ali-R8007_M8011_MS806-full-dev", "ali-R8009_M8019_MS810-full-dev",
              "ali-R8009_M8020_MS810-full-dev")


def excerpt_end(words):
    """Stop in the first annotated gap over 100 ms after the first minute."""
    end = 0
    for word in sorted(words, key=lambda w: w["start"]):
        if end >= 60 and word["start"] > end + .1:
            return round((end + word["start"]) * 8000)
        end = max(end, word["end"])
    raise ValueError("No complete excerpt")


def reference_for(key):
    case = CACHE / "cases" / key
    ref = json.loads((case / "reference.json").read_text())
    pinned = json.loads((CACHE / "ali-manual-selection.json").read_text())["reference_checksums"]
    validate_case(case, ref, pinned[key])
    if ref["split"] != "dev" or key not in KEYS + OTHER_KEYS:
        raise ValueError("Expected fixed development recording")
    n = excerpt_end(ref["words"])
    units = [w for w in ref["words"] if w["end"] <= n / 16000]
    with wave.open(str(case / "audio.wav"), "rb") as stream:
        if (stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) != (16000, 1, 2):
            raise ValueError("Expected mono PCM16")
        pcm = stream.readframes(n)
        if len(pcm) != 2 * n:
            raise ValueError("Truncated recording")
    return dict(id=key, domain=ref["domain"], duration=n / 16000, words=units,
                turns=[t for t in ref["turns"] if t["start"] < n / 16000],
                text_timing="utterance", text=" ".join(w["text"] for w in units),
                source_sha256=ref["audio_sha256"], reference_sha256=pinned[key]), pcm


def prepare(folder, keys=KEYS):
    folder.mkdir()
    for key in keys:
        ref, pcm = reference_for(key)
        with wave.open(str(folder / (key + ".wav")), "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            stream.writeframes(pcm)
        print(key, ref["duration"], len(ref["words"]))


def deadline_counts(words, finals, *, stable_times=None):
    """Align the whole transcript once. Ignore insertions here, keep them in CER."""
    source = []
    target = []
    owners = []
    deliveries = []
    for unit in words:
        piece = normalize(unit["text"]).replace(" ", "")
        source.append(piece)
        owners.extend([unit] * len(piece))
    for event in finals:
        piece = normalize(event["text"]).replace(" ", "")
        target.append(piece)
        deliveries.extend([event] * len(piece))
    aligned = jiwer.process_characters("".join(source), "".join(target))
    if stable_times is not None and len(stable_times) != len(deliveries):
        raise ValueError("Stable times do not cover the final text")
    timely = matching = stable = 0
    for op in aligned.alignments[0]:
        if op.type != "equal":
            continue
        for offset in range(op.ref_end_idx - op.ref_start_idx):
            unit = owners[op.ref_start_idx + offset]
            event = deliveries[op.hyp_start_idx + offset]
            if unit["start"] >= event["end"] or unit["end"] <= event["start"]:
                continue
            matching += 1
            timely += int(event["emitted_seconds"] <= unit["end"] + 2)
            if stable_times is not None:
                stable += int(stable_times[op.hyp_start_idx + offset] <= unit["end"] + 2)
    result = dict(reference=len(owners), matching_in_range=matching, matching_within_2s=timely)
    if stable_times is not None:
        result["retrospectively_stable_within_2s"] = stable
    return result


def verified_settings(start, pcm, *, legacy=False):
    settings = dict(adaptive=False, quiet_frames=8, max_seconds=10)
    settings.update(start)
    settings.pop("duration", None)
    if legacy and "pcm_f32_sha256" not in start and "probe_sha256" not in start:
        return settings
    digest = hashlib.sha256(pcm.astype("<f4", copy=False).tobytes()).hexdigest()
    if settings.pop("pcm_f32_sha256", None) != digest:
        raise ValueError("Missing or mismatched replay PCM digest")
    probe = settings.get("probe_sha256", "")
    if len(probe) != 64 or any(c not in "0123456789abcdef" for c in probe):
        raise ValueError("Missing or invalid probe digest")
    return settings


def verified_input(folder, key):
    ref, original = reference_for(key)
    wav = folder / (key + ".wav")
    with wave.open(str(wav), "rb") as stream:
        if stream.readframes(stream.getnframes()) != original:
            raise ValueError("Audio differs from pinned source")
    pcm, rate = sf.read(wav, dtype="float32")
    if rate != 16000 or pcm.ndim != 1:
        raise ValueError("Wrong audio format")
    return ref, wav, pcm, rate


def verify_intervals(clips, pcm, rate, opts):
    from lab.experiments.dictation.mlx_live_probe import schedule
    expected = [(a / rate, b / rate) for a, b, final in schedule(pcm, **opts) if final]
    if expected != [(c["start"], c["end"]) for c in clips]:
        raise ValueError("Wrong endpoint coverage")


def score_screen(folder, path, keys=KEYS):
    from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID
    rows = []
    data = [json.loads(line) for line in path.read_text().splitlines()]
    seen = set()
    for key in keys:
        ref, wav, pcm, rate = verified_input(folder, key)
        for record in data:
            if record["id"] != key:
                continue
            if record["audio_sha256"] != sha256(wav) or record["model"] != LARGE_ID:
                raise ValueError("Wrong audio or model")
            opts = {k: record[k] for k in ("max_seconds", "quiet_frames", "adaptive")}
            opts["soft_limit"] = record.get("soft_limit", False)
            opts["relative_pause"] = record.get("relative_pause", False)
            identity = (key, tuple(opts.values()))
            if identity in seen:
                raise ValueError("Duplicate schedule")
            seen.add(identity)
            clips = record["clips"]
            verify_intervals(clips, pcm, rate, opts)
            counts = deadline_counts(ref["words"], [dict(c, emitted_seconds=c["end"]) for c in clips])
            cer = error_counts(ref["text"], " ".join(c["text"] for c in clips), True)
            rows.append(dict(id=key, **opts, cer=cer, zero_compute_matches=counts["matching_within_2s"]))
    if not rows or len(rows) != len(data) or len(seen) != len(keys) * len({s for _, s in seen}):
        raise ValueError("Incomplete screen")
    return rows


def score(folder, logs, *, legacy=False, keys=KEYS):
    rows = []
    for key in keys:
        ref, wav, pcm, rate = verified_input(folder, key)
        path = logs / (key + ".jsonl")
        raw = path.read_bytes()
        records = [json.loads(line) for line in raw.splitlines()]
        if not records:
            raise ValueError("Empty replay")
        settings = verified_settings(records[0], pcm, legacy=legacy)
        if rows and settings != common:
            raise ValueError("Mixed replay settings or probe versions")
        common = settings
        row = score_live(ref, records, pcm=pcm)
        finals = sorted((e for e in records if e["type"] == "final"), key=lambda e: e["utterance_id"])
        if [e for e in records if e["type"] == "final"] != finals:
            raise ValueError("Expected serial finals for stable character timing")
        opts = {k: settings[k] for k in ("adaptive", "max_seconds", "quiet_frames")}
        opts["soft_limit"] = settings.get("soft_limit", False)
        opts["relative_pause"] = settings.get("relative_pause", False)
        opts["pause_deadline"] = settings.get("pause_deadline", False)
        verify_intervals(finals, pcm, rate, opts)
        losses = diagnose(ref, " ".join(e["text"] for e in finals))
        if losses["errors"] != row["final_cer"]["errors"]:
            raise ValueError("Overlap diagnosis disagrees with full score")
        counts = deadline_counts(ref["words"], finals, stable_times=stable_character_delays(records))
        if counts["reference"] != row["final_cer"]["length"]:
            raise ValueError("Inconsistent character scoring")
        row.update(pcm_bound="pcm_f32_sha256" in records[0], deadline=counts, settings=records[0],
                   revisions=revisions(records), audio_sha256=sha256(wav), overlap=losses["groups"],
                   source_sha256=ref["source_sha256"], reference_sha256=ref["reference_sha256"],
                   output_sha256=hashlib.sha256(raw).hexdigest(), stale=len(records[-1]["stale_previews"]),
                   incomplete=len(records[-1]["skipped_prefixes"]), units=len(ref["words"]))
        rows.append(row)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--logs", type=Path)
    group.add_argument("--screen", type=Path)
    parser.add_argument("--legacy", action="store_true", help="Allow historical logs without PCM fingerprints")
    parser.add_argument("--other", action="store_true")
    args = parser.parse_args()
    keys = OTHER_KEYS if args.other else KEYS
    if args.screen:
        print(json.dumps(score_screen(args.folder, args.screen, keys), indent=2))
    elif args.logs:
        print(json.dumps(score(args.folder, args.logs, legacy=args.legacy, keys=keys), indent=2))
    else:
        prepare(args.folder, keys)
