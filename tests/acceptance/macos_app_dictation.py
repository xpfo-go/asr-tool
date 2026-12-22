"""Drive the development app with a short public recording and a private AppKit fixture."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from uuid import UUID
import wave

import psutil

from macos_web_input import ROOT


def latest_diagnostics():
    prefs = ROOT.parents[2] / "build/user-data/settings/com.asrtool.dictation.dev.plist"
    return json.loads(subprocess.check_output(
        ["plutil", "-extract", "lastInteractionDiagnostics", "json", "-o", "-", prefs]))


def _check_editor_result(output, stats, final, initial, profile, action, *, models, release):
    text = output.read_text()
    assert stats["input_attached"] == 1 and stats["panel_shown"] == 0
    if action == "takeover":
        assert final["text"] == "前缀🙂 自己改写 后缀" and final["selection"] == 5 and not final["length"]
        assert stats["input_interrupted"] and stats["input_detach_reason"] == "document_changed"
        assert not text and not stats["requests"]
        print(json.dumps(dict(profile=profile, action=action, reason=stats["input_detach_reason"])))
        return
    assert stats["input_updated"] == 1
    if profile == "x-asr":
        assert stats["x_asr"] and stats["final_streaming_final"] > 0
    else:
        assert not stats["x_asr"] and bool(stats["qwen_review"]) == (profile == "qwen")
        assert stats.get("final_local_audio_review", 0) + stats.get("final_correction_rejected", 0) > 0
    assert stats["requests"] == 0 and stats["input_write_count"] > 0
    assert text.strip() and final["text"] == initial["text"].replace("[填入]", text)
    assert final["length"] == 0 and final["selection"] == 5 + len(text.encode("utf-16-le")) // 2
    print(json.dumps(dict(profile=profile, writes=stats["input_write_count"], models=len(models),
                          observed_seconds_after_exit=round(release, 3))))


def _check_diagnostics(fixture, snapshot, output, initial, action, proc):
    time.sleep(.15)
    final = json.loads(snapshot.read_text())
    if action == "quit":
        # Let AppKit finish the quit request without forcing either app to the front.
        until = time.monotonic() + 1
        while (not final["front"] or not final["requestedQuit"]) and time.monotonic() < until:
            time.sleep(.05)
            final = json.loads(snapshot.read_text())
        assert final["requestedQuit"], "App did not receive a quit request from the fixture"
    assert final["pid"] == fixture.pid
    assert not final["inactiveWrite"], "Editor reported a text change without foreground focus"
    assert final["front"], "Test editor lost foreground focus"
    assert final["clipboardChanges"] == initial["clipboardChanges"]
    stats = json.loads(Path(str(output) + ".diagnostics.json").read_text())
    assert stats["audio_source"] == "replay" and stats["process_id"] == proc.pid
    assert UUID(stats["session_id"]).version == 4
    latest = latest_diagnostics()
    assert latest["session_id"] == stats["session_id"]
    expected = {"complete": "completed", "takeover": "interrupted", "quit": "cancelled", "crash": "failed"}
    assert stats["outcome"] == latest["outcome"] == expected[action]
    for record in (stats, latest):
        for key in ("stop_to_stable_ms", "capture_ack_to_stable_ms"):
            assert (key in record) == (action == "complete")
    return stats, final


def _monitor_replay(proc, fixture, snapshot, initial, action, work):
    root = psutil.Process(proc.pid)
    models = {}
    requested = None
    pending_id = None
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
            if action in ("quit", "crash") and requested is None:
                current = json.loads(snapshot.read_text())
                if current["text"] != initial["text"] and current["pid"] == fixture.pid:
                    assert current["front"], "Test editor lost focus before interruption"
                    pending = latest_diagnostics()
                    assert pending["process_id"] == proc.pid and pending["outcome"] == "pending"
                    assert "stop_to_stable_ms" not in pending and "input_write_count" not in pending
                    pending_id = pending["session_id"]
                    requested = time.monotonic()
                    deadline = requested + 10
                    if action == "quit":
                        if proc.poll() is not None or not root.is_running():
                            raise RuntimeError("App exited before the quit request")
                        signal = work / "request"
                        signal.write_text(str(proc.pid))
                        signal.replace(str(snapshot) + ".quit")
                    else:
                        helper, = [p for p in root.children() if models.get(p) == "helper"]
                        helper.kill()
            time.sleep(.05)
    finally:
        if proc.poll() is None:
            proc.kill()
    return models, requested, pending_id


def _wait_for_selection(fixture, snapshot):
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
    return initial


def replay(work, app, audio, profile, action):
    snapshot = work / "field.json"
    output = work / "result.txt"
    driver = work / "GroupedInputFixture"
    fixture = subprocess.Popen([driver, snapshot, "--" + action, app.resolve()])
    try:
        initial = _wait_for_selection(fixture, snapshot)
        env = dict(os.environ, ASR_OFFLINE="1", HF_HUB_OFFLINE="1", ASR_LOCAL_CORRECTION_ENGINE="off")
        cmd = [app, "--replay", audio, "--replay-target-pid", str(fixture.pid),
               "--replay-output", output]
        if profile != "default":
            cmd.append("--qwen-review" if profile == "qwen" else "--x-asr")
        if action != "complete":
            cmd.append("--replay-realtime")
        with subprocess.Popen(cmd, env=env) as proc:
            models, requested, pending_id = _monitor_replay(proc, fixture, snapshot, initial, action, work)
            exited = time.monotonic()
            if proc.returncode != (1 if action == "crash" else 0):
                raise RuntimeError(f"App exited with {proc.returncode}")
            if "helper" not in models.values() or (profile == "qwen" and "reviewer" not in models.values()):
                raise AssertionError("Expected model processes were not observed")
            while any(p.is_running() for p in models):
                if time.monotonic() - exited > 5:
                    raise AssertionError("Model process survived app shutdown")
                time.sleep(.05)
            release = time.monotonic() - exited
        stats, final = _check_diagnostics(fixture, snapshot, output, initial, action, proc)
        if action in ("quit", "crash"):
            assert pending_id == stats["session_id"]
            assert requested is not None and not output.exists()
            assert final["text"].startswith("前缀🙂 ") and final["text"].endswith(" 后缀")
            assert final["text"] != initial["text"]
            print(json.dumps(dict(profile=profile, action=action, exit_seconds=round(exited - requested, 3),
                                  observed_seconds_after_exit=round(release, 3))))
            return
        _check_editor_result(output, stats, final, initial, profile, action,
            models=models, release=release)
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
    parser.add_argument("--action", choices=("complete", "takeover", "quit", "crash"), default="complete",
                        help="After first input, edit the draft, request normal app exit, or kill its helper")
    args = parser.parse_args()
    with wave.open(str(args.audio)) as wav:
        if wav.getparams()[:3] != (1, 2, 16000) or wav.getnframes() > 16000 * 60:
            parser.error("Use at most 60 seconds of 16 kHz mono PCM16 speech")
    build = Path(subprocess.check_output([ROOT.parents[2] / "tools/dev", "path"], text=True).strip())
    with tempfile.TemporaryDirectory(prefix="asr-input-") as directory:
        folder = Path(directory)
        subprocess.run(["swiftc", ROOT / "Tests/Fixtures/GroupedInputFixture.swift",
                        "-o", folder / "GroupedInputFixture"], check=True)
        replay(folder, build / "ASR Dictation.app/Contents/MacOS/ASRDictation", args.audio.resolve(),
               args.profile, args.action)
