"""Private macOS task worker. Always invoked with OS network denial."""

import os
from pathlib import Path
import signal
import sys
import threading
import time

import qwen_mlx


def cancel_task(_signal, _frame):
    # Let Python release model resources and multiprocessing semaphores.
    # The task controller still terminates the whole group on timeout.
    raise SystemExit(130)


def watch_parent(parent):
    # The controller starts this worker in its own process group.
    while os.getppid() == parent:
        time.sleep(.5)
    os.killpg(os.getpid(), signal.SIGTERM)


def main():
    parent = int(os.environ["ASR_INTERNAL_TASK_PARENT_PID"])
    if parent <= 1 or os.getppid() != parent or os.getpgrp() != os.getpid():
        sys.exit(130)
    signal.signal(signal.SIGTERM, cancel_task)
    threading.Thread(target=watch_parent, args=(parent,), daemon=True).start()

    def progress(phase, completed, total):
        try:
            tmp = staging / "progress.tmp"
            tmp.write_text(f"{phase} {completed} {total}\n")
            tmp.replace(staging / "progress")
        except OSError:
            pass  # A missing progress snapshot must not discard a draft.

    staging = Path(sys.argv[sys.argv.index("-o") + 1]).parent
    progress("preparing", 0, 1)
    import mlx.core as mx
    # Limit reusable buffers in this process only. Active tensors are unaffected.
    mx.set_cache_limit(256 * 1024**2)
    speaker_worker = bilingual_worker = None
    if sys.argv[-2] == "--bilingual-worker":
        bilingual_worker = Path(sys.argv[-1])
        del sys.argv[-2:]
    if sys.argv[-2] == "--speaker-worker":
        speaker_worker = Path(sys.argv[-1])
        del sys.argv[-2:]
    fact_worker = None
    if sys.argv[-2] == "--fact-worker":
        fact_worker = Path(sys.argv[-1])
        del sys.argv[-2:]
    aligner = Path(__file__).resolve().parents[1] / "aligner"
    if "--missing-alignment" not in sys.argv and aligner.is_dir():
        sys.argv.extend(["--align-model", str(aligner)])
    try:
        qwen_mlx.main(progress=progress, speaker_worker=speaker_worker, bilingual_worker=bilingual_worker,
                      fact_worker=fact_worker)
    except SystemExit as exc:
        # argparse's exit 2 is reserved for missing FFmpeg by the native CLI.
        if exc.code == 2:
            sys.exit(4)
        raise


if __name__ == "__main__":
    main()
