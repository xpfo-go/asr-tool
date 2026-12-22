"""Drive the development app with a short public recording and a private AppKit fixture."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import wave

import psutil

from macos_web_input import ROOT


def replay(work, app, audio, profile):
    snapshot = work / "field.json"
    output = work / "result.txt"
    fixture = subprocess.Popen([work / "GroupedInputFixture", snapshot])
    try:
        for _ in range(100):
            if fixture.poll() is not None:
                raise RuntimeError("Fixture exited before replay")
            if snapshot.exists():
                initial = json.loads(snapshot.read_text())
                if initial["pid"] == fixture.pid and (initial["selection"], initial["length"]) == (5, 4):
                    break
            time.sleep(.05)
        else:
            raise RuntimeError("Fixture selection unavailable")
        env = dict(os.environ, ASR_OFFLINE="1", HF_HUB_OFFLINE="1", ASR_LOCAL_CORRECTION_ENGINE="off")
        cmd = [app, "--replay", audio, "--replay-target-pid", str(fixture.pid),
               "--replay-output", output]
        if profile != "default":
            cmd.append("--qwen-review" if profile == "qwen" else "--x-asr")
        with subprocess.Popen(cmd, env=env) as proc:
            root = psutil.Process(proc.pid)
            models = {}
            deadline = time.monotonic() + 75
            try:
                while proc.poll() is None:
                    if time.monotonic() >= deadline or fixture.poll() is not None:
                        raise RuntimeError("Replay timed out or lost its target")
                    try:
                        for helper in root.children():
                            if helper.name() != "asr-engine":
                                continue
                            models[helper] = "helper"
                            for worker in helper.children():
                                if worker.name().lower().startswith("python"):
                                    models[worker] = "reviewer"
                    except psutil.NoSuchProcess:
                        pass
                    time.sleep(.05)
            finally:
                if proc.poll() is None:
                    proc.kill()
            exited = time.monotonic()
            if proc.returncode:
                raise RuntimeError(f"App exited with {proc.returncode}")
            if "helper" not in models.values() or (profile == "qwen" and "reviewer" not in models.values()):
                raise AssertionError("Expected model processes were not observed")
            while any(p.is_running() for p in models):
                if time.monotonic() - exited > 5:
                    raise AssertionError("Model process survived app shutdown")
                time.sleep(.05)
            release = time.monotonic() - exited
        time.sleep(.15)
        final = json.loads(snapshot.read_text())
        stats = json.loads(Path(str(output) + ".diagnostics.json").read_text())
        text = output.read_text()
        assert stats["audio_source"] == "replay" and stats["process_id"] == proc.pid
        assert stats["input_attached"] == stats["input_updated"] == 1 and stats["panel_shown"] == 0
        if profile == "x-asr":
            assert stats["x_asr"] and stats["final_streaming_final"] > 0
        else:
            assert not stats["x_asr"] and bool(stats["qwen_review"]) == (profile == "qwen")
            assert stats.get("final_local_audio_review", 0) + stats.get("final_correction_rejected", 0) > 0
        assert stats["requests"] == 0 and stats["input_write_count"] > 0
        assert final["pid"] == fixture.pid and final["front"]
        assert final["clipboardChanges"] == initial["clipboardChanges"]
        assert text.strip() and final["text"] == initial["text"].replace("[填入]", text)
        assert final["length"] == 0 and final["selection"] == 5 + len(text.encode("utf-16-le")) // 2
        print(json.dumps(dict(profile=profile, writes=stats["input_write_count"], models=len(models),
                              observed_seconds_after_exit=round(release, 3))))
    finally:
        Path(str(snapshot) + ".close").touch()
        try:
            fixture.wait(timeout=3)
        except subprocess.TimeoutExpired:
            fixture.terminate()
            fixture.wait(timeout=3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--profile", choices=("default", "qwen", "x-asr"), default="default")
    args = parser.parse_args()
    with wave.open(str(args.audio)) as wav:
        if wav.getparams()[:3] != (1, 2, 16000) or wav.getnframes() > 16000 * 60:
            parser.error("Use at most 60 seconds of 16 kHz mono PCM16 speech")
    build = Path(subprocess.check_output([ROOT.parents[2] / "tools/dev", "path"], text=True).strip())
    with tempfile.TemporaryDirectory(prefix="asr-input-") as directory:
        folder = Path(directory)
        subprocess.run(["swiftc", ROOT / "Tests/Fixtures/GroupedInputFixture.swift",
                        "-o", folder / "GroupedInputFixture"], check=True)
        replay(folder, build / "ASR Dictation.app/Contents/MacOS/ASRDictation", args.audio.resolve(), args.profile)
