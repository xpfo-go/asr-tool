"""Read, search, replay and reuse local tasks with empty model and network caches."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import wave


def check(binary, work):
    jobs = work / "jobs"
    env = dict(os.environ, ASR_TASK_DIRECTORY=str(jobs), HF_HOME=str(work / "hub"),
               XDG_CACHE_HOME=str(work / "empty"), ASR_OFFLINE="1", ASR_SERVER="", UV_OFFLINE="1")

    def call(*args, ok=True):
        result = subprocess.run([binary, *args], env=env, cwd=work, capture_output=True, timeout=20)
        assert (result.returncode == 0) == ok, (args, result.stderr)
        return result.stdout

    assert not call("history", "--json")
    call("export", "last", ok=False)
    recording = work / "one sample.wav"
    with wave.open(str(recording), "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", ""))
        stream.writeframes(bytes(32000))
    digest = hashlib.sha256(recording.read_bytes()).hexdigest()
    task_id = "abc123" + "0" * 26
    data = dict(duration=1, source=dict(sha256=digest), speakers_available=False,
                segments=[dict(start=0, end=1, text="Project review", speaker=None, overlap=False)],
                paragraphs=[dict(id=i, start_ms=i * 500, end_ms=i * 500 + 500, text=word, overlap=False)
                            for i, word in enumerate(("Project", "review"))])
    with closing(sqlite3.connect(jobs / "tasks.sqlite3")) as db, db:
        for i in range(23):
            db.execute("""INSERT INTO file_tasks (id, state, source_path, source_sha256, options_json,
                          effective_settings_json, result_json) VALUES (?, 'succeeded', ?, ?, ?, '{}', ?)""",
                       ("abc123" + str(i).zfill(26), str(recording), digest,
                        '{"speakers":false}' if i == 0 else '{"speakers":true}', json.dumps(data)))

    assert len(call("task", "list").splitlines()) == 20
    assert len(call("history", "--limit", "30").splitlines()) == 23
    call("export", "abc123", ok=False)
    assert b"Project review" in call("export", task_id, "--srt")
    assert b"WEBVTT" in call("export", "last", "--vtt")
    hit = json.loads(call("search", "PROJECT review", "--task", task_id, "--json"))
    assert hit["paragraph_ids"] == [0, 1] and hit["task_id"] == task_id
    assert hit["start_ms"] == 0 and hit["end_ms"] == 1000
    options = ["--whisper", "--no-speakers"]
    assert json.loads(call("task", "match", recording, *options))["id"] == task_id
    assert not call("task", "match", recording, *options, "-l", "en")
    assert not call("task", "match", recording, *options, "-p", "different")
    for source in ("*.wav", ".", recording):
        call("batch", source, *options, "--formats", "srt,json")
    assert (work / "one sample.srt").read_bytes() == call("export", task_id, "--srt")
    original = work / "one sample.json"
    original.write_text("manual edit")
    call("batch", recording, *options, "--formats", "json", ok=False)
    assert original.read_text() == "manual edit"
    call("replay", "last", "--at", "1:60", "-o", "bad.wav", ok=False)
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        for i, opts in enumerate((["--at", "00:00.500"], ["--paragraph", "1"])):
            name = f"clip{i}.wav"
            call("replay", "last", *opts, "-o", name)
            with wave.open(str(work / name)) as clip:
                assert clip.getnframes() == 8000
    recording.write_bytes(b"changed")
    assert not call("task", "match", recording, *options)
    call("replay", "last", "--paragraph", "0", "-o", "bad.wav", ok=False)
    assert not (work / "bad.wav").exists()
    assert len(call("history", "--limit", "30").splitlines()) == 23
    assert not (work / "hub").exists()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        check(Path(sys.argv[1]).resolve(), Path(temp).resolve())
