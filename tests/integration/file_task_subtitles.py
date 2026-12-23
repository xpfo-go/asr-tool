"""Export a completed native task without an audio file or an installed model."""

from contextlib import closing
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile


def _check_output_failures(tasks, binary, env, call, task_id, raw):
    # Limit only the reader's output. No need to exhaust the host disk.
    def limit_output():
        import resource
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (48, 48))

    for fmt in ("json", "txt", "srt", "vtt"):
        destination = tasks / ("limited." + fmt)
        # Windows has no RLIMIT_FSIZE. Pass a read-only file handle to force a write error.
        destination.touch(exist_ok=False)
        with destination.open("rb" if os.name == "nt" else "wb") as output:
            limited = subprocess.run([binary, "task", "result", task_id, "-f", fmt], env=env,
                                     stdout=output, stderr=subprocess.PIPE, timeout=10,
                                     preexec_fn=None if os.name == "nt" else limit_output)
        assert destination.stat().st_size <= 48
        assert limited.returncode == 4 and b"stdout" in limited.stderr, (fmt, limited)
        if fmt == "json":
            assert task_id.encode() in limited.stderr
    assert call("result", task_id).stdout == raw

    # Reject a lost status event, including the first attempt ID, without
    # applying a file size limit to the task database itself.
    recording = tasks / "sample.wav"
    recording.write_bytes(b"test input, must not reach the decoder")
    with open(os.devnull, "rb") as unwritable:
        for args in (("status", task_id), ("run", recording, "--no-speakers")):
            failed = subprocess.run([binary, "task", *args], env=env, stdout=unwritable,
                                    stderr=subprocess.PIPE, timeout=10)
            assert failed.returncode == 4 and b"stdout" in failed.stderr, failed
    with closing(sqlite3.connect(tasks / "tasks.sqlite3")) as db, db:
        row = db.execute("SELECT id, state, effective_settings_json FROM file_tasks WHERE source_path = ?",
                         (str(recording.resolve()),)).fetchone()
        assert row and row[1:] == ("cancelled", None) and row[0].encode() in failed.stderr, row
    assert json.loads(call("status", task_id).stdout)["state"] == "succeeded"


def _seed_subtitle_cases(tasks, call):
    task_id = "a" * 32
    legacy_utf8_id = "9" * 32
    digest = "c" * 64
    payload = {
        "source": {"sha256": digest},
        "duration": 5,
        "speakers_available": True,
        "segments": [
            {"start": .125, "end": 1.250, "speaker": "speaker_2", "overlap": False,
             "text": "方案 <B> & review"},
            {"start": 1.500, "end": 2.100, "speaker": None, "overlap": True, "text": "明天"},
        ],
        "paragraphs": [{"id": 0, "start_ms": 125, "end_ms": 2100, "speaker": None,
                        "timing": "estimated", "overlap": True, "text": "方案 <B> & review 明天"}],
    }
    raw = json.dumps(payload, ensure_ascii=False)
    assert call("status", task_id).returncode != 0
    with closing(sqlite3.connect(tasks / "tasks.sqlite3")) as db, db:
        insert = ("INSERT INTO file_tasks (id, state, source_path, source_sha256, options_json, "
                  "effective_settings_json, result_json) VALUES (?, ?, ?, ?, '{}', '{}', CAST(? AS TEXT))")
        missing = str(tasks / "unavailable.wav")
        db.execute(insert, (task_id, "succeeded", missing, digest, raw))
        db.execute(insert, ("b" * 32, "cancelled", missing, digest, None))
        blank = json.dumps(dict(payload, segments=[], paragraphs=[]))
        db.execute(insert, ("d" * 32, "succeeded", missing, digest, blank))
        invalid = json.dumps(dict(payload, segments=[dict(payload["segments"][0], end=5.001)]))
        db.execute(insert, ("e" * 32, "succeeded", missing, digest, invalid))
        legacy = json.dumps({key: value for key, value in payload.items() if key != "segments"})
        db.execute(insert, ("f" * 32, "succeeded", missing, digest, legacy))
        legacy_utf8 = json.dumps(dict(payload, decoding_reviews=[{"candidate_text": "broken"}]))
        corrupt = legacy_utf8.encode().replace(b"broken", b"broken\xe6")
        db.execute(insert, (legacy_utf8_id, "succeeded", missing, digest, corrupt))
    return task_id, legacy_utf8_id, raw


def verify(binary):
    with tempfile.TemporaryDirectory() as directory:
        tasks = Path(directory) / "tasks"
        env = dict(os.environ, ASR_TASK_DIRECTORY=str(tasks), XDG_CACHE_HOME=str(tasks / "empty"))

        def call(*args):
            return subprocess.run([binary, "task", *args], env=env, capture_output=True,
                                  text=True, encoding="utf-8", timeout=10)

        task_id, legacy_utf8_id, raw = _seed_subtitle_cases(tasks, call)

        assert call("result", task_id).stdout == raw
        _check_output_failures(tasks, binary, env, call, task_id, raw)
        text = call("result", task_id, "-f", "txt")
        assert text.returncode == 0, text.stderr
        assert "方案 <B> & review" in text.stdout and "明天" in text.stdout
        srt = call("result", task_id, "-f", "srt")
        assert srt.returncode == 0, srt.stderr
        assert srt.stdout == (
            "1\n00:00:00,125 --> 00:00:01,250\n[说话人 2] 方案 <B> & review\n\n"
            "2\n00:00:01,500 --> 00:00:02,100\n[重叠发言] 明天\n\n"
        )
        vtt = call("result", task_id, "--format", "vtt")
        assert vtt.returncode == 0, vtt.stderr
        assert vtt.stdout == (
            "WEBVTT\n\n00:00:00.125 --> 00:00:01.250\n[说话人 2] 方案 &lt;B&gt; &amp; review\n\n"
            "00:00:01.500 --> 00:00:02.100\n[重叠发言] 明天\n\n"
        )
        blank = call("result", "d" * 32, "-f", "vtt")
        assert blank.returncode == 0 and blank.stdout == "WEBVTT\n\n"
        legacy = call("result", "f" * 32, "-f", "srt")
        assert legacy.returncode == 0, legacy.stderr
        assert legacy.stdout == "1\n00:00:00,125 --> 00:00:02,100\n[重叠发言] 方案 <B> & review 明天\n\n"
        invalid_json = subprocess.run([binary, "task", "result", legacy_utf8_id], env=env,
                                      capture_output=True, timeout=10)
        assert invalid_json.returncode != 0 and not invalid_json.stdout
        assert b"retry" in invalid_json.stderr and b"UTF-8" in invalid_json.stderr
        assert call("result", legacy_utf8_id, "-f", "srt").stdout == srt.stdout
        for arguments in [("b" * 32, "-f", "srt"), ("e" * 32, "-f", "srt"),
                          (task_id, "-f", "mp4"), (task_id, "-f")]:
            failure = call("result", *arguments)
            assert failure.returncode != 0 and not failure.stdout, arguments
        assert call("result", task_id).stdout == raw
        assert json.loads(call("status", task_id).stdout)["state"] == "succeeded"


if __name__ == "__main__":
    verify(str(Path(sys.argv[1]).resolve(strict=True)))
