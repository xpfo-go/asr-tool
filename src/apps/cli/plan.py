"""Inspect the default file route or time one private, offline recording."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

from .setup import profiles_for


def plan(binary, argv):
    parser = argparse.ArgumentParser(prog="asr-tool plan")
    parser.add_argument("--quality", choices=("auto", "fast", "accurate"), default="auto")
    parser.add_argument("--benchmark", type=Path, metavar="FILE", help="time a local file with cached models")
    args = parser.parse_args(argv)
    if args.benchmark:
        os.environ["ASR_OFFLINE"] = "1"
    hardware = json.loads(subprocess.check_output([binary, "hardware"], stderr=subprocess.DEVNULL))
    report = dict(quality=args.quality, hardware=hardware)
    if sys.platform == "darwin" and platform.machine() == "arm64" and os.getenv("ASR_QWEN_RUNTIME") != "transformers":
        fast = args.quality == "fast" or (args.quality == "auto" and hardware["memory_pressure"] == "critical")
        metal = any(d["backend"] == "metal" and d["ready"] for d in hardware["devices"])
        report.update(engine="mlx", device="metal" if metal else "unconfirmed", model="live-qwen" if fast else "qwen",
                      reason="memory_pressure" if fast and args.quality == "auto" else
                      "shorter_decode" if fast else "full_size_with_alignment")
    else:
        if args.quality == "fast":
            os.environ["ASR_QWEN_SIZE"] = "0.6b"
        os.environ["ASR_INTERNAL_QUALITY"] = args.quality
        _, choice = profiles_for(binary, [], False)
        if choice:
            report.update(engine="transformers", **choice)
        else:
            report.update(engine="whisper", model="whisper", device="auto", reason="portable_qwen_unavailable")
    if args.benchmark:
        path = args.benchmark.resolve(strict=True)
        with tempfile.TemporaryDirectory() as temp:
            result = Path(temp) / "trial.json"
            start = time.monotonic()
            subprocess.run([binary, path, "--quality", args.quality, "-l", "auto", "-o", result],
                           stdout=sys.stderr, check=True)
            elapsed = time.monotonic() - start
            transcript = json.loads(result.read_bytes())
            seconds = transcript["duration"]
            settings = transcript.get("settings", {})
            report["trial"] = dict(audio_seconds=seconds, elapsed_seconds=elapsed,
                                   realtime_multiple=seconds / elapsed, model=transcript.get("model"),
                                   device=settings.get("model_device") or settings.get("selected_backend"))
    print(json.dumps(report, ensure_ascii=False, indent=2))
