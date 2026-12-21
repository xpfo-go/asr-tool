"""Check a completed macOS file trial task against its unedited desktop archive.

Uses existing results only. The export limit applies to the child writing to an
anonymous file, never to the saved transcript or to a new inference job.
"""

import argparse
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import tempfile


def limit_export(limit):
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))


def verify(trial, tasks, task_id, archive, previous):
    if not (tasks / "tasks.sqlite3").is_file():
        raise ValueError("Expected an existing test task directory")
    env = dict(os.environ, ASR_TASK_DIRECTORY=str(tasks.resolve()))
    gui = trial / "ASR 文件转写.app/Contents/MacOS/ASRDictation"
    offline = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"]
    raw = archive.read_bytes()
    rows = json.loads(raw)["paragraphs"]
    if not rows:
        raise ValueError("Expected a nonempty transcript")
    digest = hashlib.sha256(raw).hexdigest()
    old = previous.read_bytes()
    assert json.loads(old)["paragraphs"][0]["id"] == 0
    old_digest = hashlib.sha256(old).hexdigest()
    if digest == old_digest:
        raise ValueError("Expected a different earlier transcript version")

    for fmt in ("json", "srt", "vtt"):
        command = [*offline, trial / "asr-file", "task", "result", task_id, "-f", fmt]
        before = subprocess.check_output(command, env=env, timeout=30)
        if fmt == "json":
            assert before == raw, "Task and desktop saved different document versions"
        else:
            assert b"-->" in before
        # Use a limit smaller than the result even for one short subtitle.
        limit = min(48, len(before) - 1)
        with tempfile.TemporaryFile() as output:
            failed = subprocess.run(command, env=env, timeout=30, preexec_fn=partial(limit_export, limit),
                                    stdout=output, stderr=subprocess.PIPE)
            assert failed.returncode == 4 and b"stdout" in failed.stderr, (fmt, failed)
            assert output.tell() <= limit
        assert subprocess.check_output(command, env=env, timeout=30) == before

    def locate(version, index):
        return subprocess.run([*offline, gui, "--meeting-replay", archive, "--locate-reference",
                               f"{version}#{index}"], capture_output=True, text=True, timeout=30)

    indices = sorted({0, len(rows) // 2, len(rows) - 1})
    for index in indices:
        row = rows[index]
        assert row["id"] == index
        found = locate(digest, index)
        expected = f"Located paragraph: {index} {row['start_ms']} {row['end_ms']}"
        assert found.returncode == 0 and expected in found.stdout.splitlines(), found
    rejected = locate(old_digest, 0)
    assert rejected.returncode == 1 and "稿件版本不符" in rejected.stderr, rejected
    assert archive.read_bytes() == raw
    print(f"{archive.name}: {len(rows)} paragraphs, {len(indices)} locations, "
          "old version rejected, 3 limited exports recovered")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("tasks", type=Path)
    parser.add_argument("task_id")
    parser.add_argument("archive", type=Path)
    parser.add_argument("previous", type=Path)
    args = parser.parse_args()
    verify(args.trial.resolve(strict=True), args.tasks, args.task_id,
           args.archive.resolve(strict=True), args.previous.resolve(strict=True))
