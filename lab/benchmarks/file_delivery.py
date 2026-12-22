"""Measure offline macOS file-task delivery through the public CLI."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import subprocess
import sys
import time

from lab.benchmarks.candidates import native_hypothesis, validate_qwen_log
from lab.validation.provenance import memory_pressure_level, run_measured, sha256
from lab.validation.split_guard import check_splits, exposed, group, source_entry, validate_prior

from src.domains.transcripts.paragraph_audio import SAMPLE_RATE, audio_start_ms, probe_command



OFFLINE = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"]


def reject_json_constant(value):
    raise ValueError(f"Transcript contains a non-finite JSON number: {value}")


def read_input_track(audio, *, qwen):
    metadata = json.loads(subprocess.check_output([*OFFLINE, *probe_command(audio)], timeout=30))
    tracks = metadata["streams"]
    if len(tracks) != 1:
        raise ValueError("Expected one input audio track for delivery measurement")
    duration = float(tracks[0].get("duration", "nan"))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Cannot determine the input audio duration from stream metadata")
    return duration, audio_start_ms(metadata) if qwen else 0


def validate_transcript(transcript, audio_hash, input_duration, offset_ms=0):
    if transcript["source"]["sha256"] != audio_hash:
        raise ValueError("Transcript source does not match the submitted recording")
    duration = transcript["duration"]
    if type(duration) not in (int, float) or not math.isfinite(duration) or duration <= 0:
        raise ValueError("The completed task has an invalid recording duration")
    offset = transcript["source"].get("audio_start_ms", 0)
    if type(offset) is not int or offset < 0 or offset != offset_ms:
        raise ValueError("Transcript audio start does not match the recording")
    # Paragraphs use the video clock. The benchmark measures audio duration.
    if abs(duration - offset_ms / 1000 - input_duration) > (0.001 if offset_ms else 0.5):
        raise ValueError("Transcript duration does not match the input audio")
    paragraphs = transcript["paragraphs"]
    if not isinstance(paragraphs, list) or not any(paragraph["text"].strip() for paragraph in paragraphs):
        raise ValueError("The completed task contains no transcript text")
    source_end = math.floor(duration * 1000 + 0.5)
    for index, paragraph in enumerate(paragraphs):
        start, end = paragraph["start_ms"], paragraph["end_ms"]
        if type(start) is not int or type(end) is not int or not offset_ms <= start < end <= source_end:
            raise ValueError(f"Invalid paragraph interval at index {index}")
        if type(paragraph["id"]) is not int or paragraph["id"] != index:
            raise ValueError(f"Invalid paragraph ID at index {index}")


QWEN_LANGUAGES = {"zh": "Chinese", "auto": "auto"}


def qwen_delivery_hypothesis(raw, language, *, meeting=False):
    """Check the frozen file path and retain the exact delivered paragraphs for scoring."""
    settings = raw.get("decoding_settings")
    if (language not in QWEN_LANGUAGES or not isinstance(settings, dict)
            or settings != raw.get("settings") or settings.get("backend") != "mlx"
            or settings.get("language") != QWEN_LANGUAGES[language]
            or settings.get("window_policy") != "fixed_nonoverlapping"
            or settings.get("window_seconds") != 60 or settings.get("temperature") != 0
            or type(meeting) is not bool or type(raw.get("speakers_available")) is not bool
            or (not meeting and raw["speakers_available"])):
        raise ValueError("Unexpected Qwen file settings")
    if meeting:
        # Keep a failed optional analysis in the evaluation. The delivered
        # paragraphs are still usable but every missing speaker is a miss.
        labels = [p.get("speaker") for p in raw["paragraphs"] if p.get("speaker") is not None]
        assigned = bool(labels)
        warnings = raw.get("warnings", [])
        if (assigned != raw["speakers_available"]
                or any(not isinstance(s, str) or not re.fullmatch(r"speaker_[1-9][0-9]*", s) for s in labels)
                or not isinstance(warnings, list)
                or ("speaker_analysis_unavailable" in warnings) != (not assigned)
                or (assigned and not raw.get("speaker_model"))):
            raise ValueError("Inconsistent Qwen meeting attribution")
    # The native adapter checks model identity and reconstructs raw ASR text.
    hypothesis = native_hypothesis(raw, "qwen3-mlx-1.7b-8bit")
    if hypothesis["text"] != raw["text"]:
        raise ValueError("Qwen windows do not reconstruct delivered text")
    offset = raw["source"].get("audio_start_ms", 0) / 1000
    elapsed = 0
    for window in raw["windows"]:
        samples = window["samples"]
        if (type(samples) is not int or not 0 < samples <= 60 * SAMPLE_RATE
                or abs(window["start"] - (offset + elapsed / SAMPLE_RATE)) > 1e-8):
            raise ValueError("Invalid Qwen window coverage")
        elapsed += samples
        # A delayed MP4 clips its last interval to the rounded video end.
        end = min(raw["duration"], offset + elapsed / SAMPLE_RATE)
        if abs(window["end"] - end) > 1e-8:
            raise ValueError("Invalid Qwen window end")
    decoded = raw["decoded_duration"] if offset else raw["duration"]
    if (not elapsed or not math.isfinite(decoded) or abs(decoded * SAMPLE_RATE - elapsed) > 1e-5
            or abs(offset + decoded - raw["duration"]) > .001):
        raise ValueError("Qwen windows do not cover the decoded audio")
    hypothesis["paragraphs"] = raw["paragraphs"]
    return hypothesis


def decoded_fingerprint(audio):
    """Hash mono float32 PCM as in split_guard.record, including for compressed inputs."""
    command = [*OFFLINE, "ffmpeg", "-nostdin", "-v", "error", "-xerror",
               "-protocol_whitelist", "file,pipe", "-i", str(audio), "-map", "0:a:0",
               "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-"]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        digest = hashlib.file_digest(process.stdout, "sha256").hexdigest()
        if process.wait() or digest == hashlib.sha256(b"").hexdigest():
            raise ValueError("Could not fingerprint decoded recording")
    return digest


def verify_delivery_sources(directory, report, reference, reference_hash):
    """Require the exact pre-run roster and reference for independent scores."""
    stage = group(reference["split"])
    if stage == "dev" and "sources_sha256" not in report:
        return
    if stage == "dev" or not report.get("sources_sha256"):
        raise ValueError("Independent delivery requires a matching pre-run source ledger")
    raw = (directory / "sources.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != report["sources_sha256"]:
        raise ValueError("Delivery source ledger changed")
    entries = json.loads(raw)
    if not isinstance(entries, list) or not entries:
        raise ValueError("Empty delivery source ledger")
    prior, current = entries[:-1], entries[-1]
    validate_prior(prior, stage)
    if current.get("reference_sha256") != reference_hash or current.get("split") != stage:
        raise ValueError("Reference changed after delivery registration")
    pcm = current.get("pcm_sha256", "")
    if not re.fullmatch("[0-9a-f]{64}", pcm) or current != dict(
            source_entry(reference, pcm), reference_sha256=reference_hash):
        raise ValueError("Reference does not match registered sources")
    check_splits(exposed() + entries)


def _source_inventory(stage, reference, prior_sources):
    if all(value is None for value in (stage, reference, prior_sources)):
        return None
    if stage not in ("validation", "acceptance") or not reference or not prior_sources:
        raise ValueError("Supply --stage, --reference and --prior-sources together")
    prior = json.loads(prior_sources.read_bytes())
    validate_prior(prior, stage)
    reference_bytes = reference.read_bytes()
    ref = json.loads(reference_bytes)
    if ref["split"] != stage or not ref["id"]:
        raise ValueError("Reference identity or split does not match the requested stage")
    return prior, ref, hashlib.sha256(reference_bytes).hexdigest()


def _register_sources(output, audio, audio_hash, inventory):
    if inventory is None:
        output.mkdir(mode=0o700)
        return None
    prior, ref, reference_hash = inventory
    if ref["audio_sha256"] != audio_hash:
        raise ValueError("Reference audio does not match the submitted recording")
    entry = source_entry(ref, decoded_fingerprint(audio))
    entry["reference_sha256"] = reference_hash
    sources = prior + [entry]
    check_splits(exposed() + sources)
    # Retain the exposure even if the task fails or the machine restarts.
    output.mkdir(mode=0o700)
    roster = output / "sources.json"
    roster.write_text(json.dumps(sources, indent=2) + "\n")
    return roster, sha256(roster), reference_hash


def _measure_task(binary, audio, output, timeout_seconds, *, qwen_language, qwen_meeting,
                  audio_hash, input_duration, offset_ms):
    qwen = qwen_language is not None
    command = ["/usr/bin/env", f"ASR_TASK_DIRECTORY={output / 'tasks'}", str(binary), "task"]
    # macOS rejects nested sandboxes. Qwen's native controller already launches
    # the ASR worker under deny network*. Keep the outer sandbox for native ASR.
    run = command + ["run", str(audio), "--progress"]
    if qwen:
        run.extend(["--qwen-meeting" if qwen_meeting else "--qwen", "-l", qwen_language])
    else:
        run = [*OFFLINE, *run, "--whisper"]
    pressure_before = memory_pressure_level()
    log_path = output / "run.log"
    with log_path.open("w") as log:
        awake_started = time.clock_gettime(time.CLOCK_UPTIME_RAW)
        started = time.clock_gettime(time.CLOCK_MONOTONIC_RAW)
        resources = run_measured(run, log, timeout=timeout_seconds, max_rss_bytes=8 * 1024**3)
    events = [json.loads(line) for line in log_path.read_bytes().splitlines()
              if line.startswith(b'{"id":')]
    if not events or events[-1].get("state") != "succeeded":
        raise ValueError("The file task did not report a complete draft")
    task_id = events[-1].get("id", "")
    if not re.fullmatch(r"[0-9a-f]{32}", task_id) or any(event.get("id") != task_id for event in events):
        raise ValueError("The file task reported inconsistent task IDs")

    raw = subprocess.check_output([*OFFLINE, *command, "result", task_id], timeout=30)
    (output / "transcript.json").write_bytes(raw)
    transcript = json.loads(raw.decode("utf-8", errors="strict"), parse_constant=reject_json_constant)
    validate_transcript(transcript, audio_hash, input_duration, offset_ms)
    if qwen:
        validate_qwen_log(log_path.read_text(errors="replace"))
        qwen_delivery_hypothesis(transcript, qwen_language, meeting=qwen_meeting)
    awake_delivery_seconds = time.clock_gettime(time.CLOCK_UPTIME_RAW) - awake_started
    delivery_seconds = time.clock_gettime(time.CLOCK_MONOTONIC_RAW) - started
    # On macOS the monotonic raw clock includes system sleep and uptime excludes it.
    suspended_seconds = max(0.0, delivery_seconds - awake_delivery_seconds)
    timing = dict(delivery_seconds=delivery_seconds, awake_delivery_seconds=awake_delivery_seconds,
                  suspended_seconds=suspended_seconds, timing_comparable=suspended_seconds < 1,
                  resource_timeout_seconds=timeout_seconds, realtime_factor=delivery_seconds / input_duration,
                  memory_pressure_before=pressure_before)
    return task_id, transcript, timing, resources


def measure_file_delivery(binary, audio, output, *, timeout_seconds=1800, qwen_language=None,
                          qwen_meeting=False, stage=None, reference=None, prior_sources=None):
    if timeout_seconds <= 0:
        raise ValueError("Resource timeout must be positive")
    if sys.platform != "darwin":
        raise ValueError("Offline file delivery benchmark requires macOS")
    inventory = _source_inventory(stage, reference, prior_sources)
    binary = binary.resolve(strict=True)
    audio = audio.resolve(strict=True)
    output = output.resolve()
    binary_hash = sha256(binary)
    audio_hash = sha256(audio)
    qwen = qwen_language is not None
    if qwen and qwen_language not in QWEN_LANGUAGES:
        raise ValueError("Unknown Qwen file language")
    if qwen_meeting and not qwen:
        raise ValueError("--qwen-meeting requires --qwen-language")
    input_duration, offset_ms = read_input_track(audio, qwen=qwen)
    # Several trial builds can share the exact same launcher.
    manifest = binary.with_name("SHA256SUMS")
    trial_hash = sha256(manifest) if qwen and binary.name == "asr-file" and manifest.is_file() else None
    registration = _register_sources(output, audio, audio_hash, inventory)
    task_id, transcript, timing, resources = _measure_task(
        binary, audio, output, timeout_seconds, qwen_language=qwen_language, qwen_meeting=qwen_meeting,
        audio_hash=audio_hash, input_duration=input_duration, offset_ms=offset_ms)

    if sha256(binary) != binary_hash or sha256(audio) != audio_hash:
        raise ValueError("The binary or recording changed during measurement")
    if trial_hash and sha256(manifest) != trial_hash:
        raise ValueError("The trial manifest changed during measurement")
    report = {
        "task_id": task_id,
        "binary_sha256": binary_hash,
        "audio_sha256": audio_hash,
        "transcript_sha256": sha256(output / "transcript.json"),
        "model": transcript["model"],
        "decoding_settings": transcript["decoding_settings"],
        "platform": platform.platform(),
        "input_duration_seconds": input_duration,
        "duration_seconds": transcript["duration"],
        "paragraph_count": len(transcript["paragraphs"]),
        **timing,
        "memory_pressure_after": memory_pressure_level(),
        "resources": resources,
    }
    if qwen:
        report.update(qwen_language=qwen_language, audio_start_ms=offset_ms,
                      window_count=len(transcript["windows"]), network_denial_scope="asr_worker",
                      trial_manifest_sha256=trial_hash)
        if qwen_meeting:
            report.update(qwen_meeting=True, speakers_available=transcript["speakers_available"],
                          speaker_model=transcript.get("speaker_model"), warnings=transcript.get("warnings", []))
    if registration:
        roster, sources_hash, reference_hash = registration
        if sha256(roster) != sources_hash or sha256(reference) != reference_hash:
            raise ValueError("Source ledger or reference changed during delivery")
        report["sources_sha256"] = sources_hash
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--stage", choices=("validation", "acceptance"))
    parser.add_argument("--reference", type=Path, help="Register the human reference before independent delivery")
    parser.add_argument("--prior-sources", type=Path, help="Cumulative source ledger for the requested stage")
    parser.add_argument("--qwen-language", choices=QWEN_LANGUAGES,
                        help="Use the Mac Qwen file worker (worker-only network denial). Omit for native ASR.")
    parser.add_argument("--qwen-meeting", action="store_true",
                        help="Measure the experimental speaker path with --qwen-language.")
    parser.add_argument("--output", type=Path, required=True, help="New output directory")
    parser.add_argument("--timeout-seconds", type=int, default=1800,
                        help="Resource guard for long offline runs, not a quality threshold")
    args = parser.parse_args()
    try:
        report = measure_file_delivery(args.binary, args.audio, args.output, timeout_seconds=args.timeout_seconds,
                                       qwen_language=args.qwen_language, qwen_meeting=args.qwen_meeting,
                                       stage=args.stage, reference=args.reference, prior_sources=args.prior_sources)
    except (OSError, KeyError, ValueError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
