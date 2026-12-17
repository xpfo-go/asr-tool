"""Measure offline macOS file-task delivery through the public CLI."""

import argparse
import json
import math
from pathlib import Path
import platform
import re
import subprocess
import sys
import time

from provenance import memory_pressure_level, run_measured, sha256


OFFLINE = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"]


def reject_json_constant(value):
    raise ValueError(f"Transcript contains a non-finite JSON number: {value}")


def read_input_duration(audio):
    metadata = json.loads(subprocess.check_output([
        *OFFLINE, "ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
        "-select_streams", "a", "-show_entries", "stream=duration", "-of", "json", str(audio),
    ], timeout=30))
    tracks = metadata["streams"]
    if len(tracks) != 1:
        raise ValueError("Expected one input audio track for delivery measurement")
    duration = float(tracks[0].get("duration", "nan"))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Cannot determine the input audio duration from stream metadata")
    return duration


def validate_transcript(transcript, audio_hash, input_duration):
    if transcript["source"]["sha256"] != audio_hash:
        raise ValueError("Transcript source does not match the submitted recording")
    duration = transcript["duration"]
    if type(duration) not in (int, float) or not math.isfinite(duration) or duration <= 0:
        raise ValueError("The completed task has an invalid recording duration")
    # Container timing can differ slightly from the decoded PCM due to codec padding.
    if abs(duration - input_duration) > 0.5:
        raise ValueError("Transcript duration does not match the input audio")
    paragraphs = transcript["paragraphs"]
    if not isinstance(paragraphs, list) or not any(paragraph["text"].strip() for paragraph in paragraphs):
        raise ValueError("The completed task contains no transcript text")
    source_end = math.floor(duration * 1000 + 0.5)
    for index, paragraph in enumerate(paragraphs):
        start, end = paragraph["start_ms"], paragraph["end_ms"]
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= source_end:
            raise ValueError(f"Invalid paragraph interval at index {index}")
        if type(paragraph["id"]) is not int or paragraph["id"] != index:
            raise ValueError(f"Invalid paragraph ID at index {index}")


def measure_file_delivery(binary, audio, output):
    if sys.platform != "darwin":
        raise ValueError("Offline file delivery benchmark requires macOS")
    binary = binary.resolve(strict=True)
    audio = audio.resolve(strict=True)
    output = output.resolve()
    binary_hash = sha256(binary)
    audio_hash = sha256(audio)
    input_duration = read_input_duration(audio)
    output.mkdir()

    command = [*OFFLINE,
               "/usr/bin/env", f"ASR_TASK_DIRECTORY={output / 'tasks'}", str(binary), "task"]
    pressure_before = memory_pressure_level()
    log_path = output / "run.log"
    with log_path.open("w") as log:
        awake_started = time.clock_gettime(time.CLOCK_UPTIME_RAW)
        started = time.clock_gettime(time.CLOCK_MONOTONIC_RAW)
        resources = run_measured(command + ["run", str(audio), "--progress"], log,
                                 timeout=1800, max_rss_bytes=8 * 1024**3)
    events = [json.loads(line) for line in log_path.read_bytes().splitlines()
              if line.startswith(b'{"id":')]
    if not events or events[-1].get("state") != "succeeded":
        raise ValueError("The file task did not report a complete draft")
    task_id = events[-1].get("id", "")
    if not re.fullmatch(r"[0-9a-f]{32}", task_id) or any(event.get("id") != task_id for event in events):
        raise ValueError("The file task reported inconsistent task IDs")

    raw = subprocess.check_output(command + ["result", task_id], timeout=30)
    (output / "transcript.json").write_bytes(raw)
    transcript = json.loads(raw.decode("utf-8", errors="strict"), parse_constant=reject_json_constant)
    validate_transcript(transcript, audio_hash, input_duration)
    awake_delivery_seconds = time.clock_gettime(time.CLOCK_UPTIME_RAW) - awake_started
    delivery_seconds = time.clock_gettime(time.CLOCK_MONOTONIC_RAW) - started
    # On macOS the monotonic raw clock includes system sleep and uptime excludes it.
    suspended_seconds = max(0.0, delivery_seconds - awake_delivery_seconds)

    if sha256(binary) != binary_hash or sha256(audio) != audio_hash:
        raise ValueError("The binary or recording changed during measurement")
    limit = {3600: 360, 7200: 900}.get(round(input_duration))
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
        "delivery_seconds": delivery_seconds,
        "awake_delivery_seconds": awake_delivery_seconds,
        "suspended_seconds": suspended_seconds,
        "delivery_limit_seconds": limit,
        "within_delivery_limit": delivery_seconds <= limit if limit and suspended_seconds < 1 else None,
        "realtime_factor": delivery_seconds / input_duration,
        "memory_pressure_before": pressure_before,
        "memory_pressure_after": memory_pressure_level(),
        "resources": resources,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New output directory")
    args = parser.parse_args()
    print(json.dumps(measure_file_delivery(args.binary, args.audio, args.output), indent=2))


if __name__ == "__main__":
    main()
