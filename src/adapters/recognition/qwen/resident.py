"""Reuse one Qwen runtime inside a serial batch or a dedicated upload server."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time


def duration(value):
    match = re.fullmatch(r"([0-9]{1,5})(s|m|h)?", value)
    if not match:
        raise ValueError("Use a duration such as 30s or 10m.")
    seconds = int(match[1]) * {"s": 1, "m": 60, "h": 3600, None: 1}[match[2]]
    if seconds > 86400:
        raise ValueError("Keep-alive cannot exceed 24 hours.")
    return seconds


def publish(path, text):
    draft = path.with_suffix(".tmp")
    draft.write_text(text, encoding="utf8")
    draft.replace(path)


def relay():
    """Keep the native controller in charge of cancellation, progress and publication."""
    directory = os.environ.get("ASR_INTERNAL_RESIDENT")
    if not directory:
        return None
    root = Path(directory)
    publish(root / "request", json.dumps(sys.argv))
    while not (root / "status").is_file():
        if not root.exists() or time.time() - (root / "alive").stat().st_mtime > 30:
            raise RuntimeError("Model service stopped")
        time.sleep(.04)
    return int((root / "status").read_text())


class Session:
    """Only the owning process can select and launch a worker. No network listener."""

    def __init__(self, seconds):
        self.seconds = seconds
        self.child = self.key = self.timer = None
        self.lock = threading.Lock()

    @property
    def ready(self):
        child = self.child
        return child is not None and child.poll() is None and self.timer is not None

    def prewarm(self, binary, quality):
        import wave
        if os.getenv("ASR_QWEN_HOME") or os.getenv("ASR_QWEN_LIVE_HOME"):
            raise ValueError("Prewarming requires managed Qwen models.")
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "warmup.wav"
            with wave.open(str(sample), "wb") as stream:
                stream.setparams((1, 2, 16000, 0, "NONE", ""))
                stream.writeframes(bytes(32000))
            env = dict(os.environ, ASR_TASK_DIRECTORY=str(Path(tmp) / "tasks"))
            with self.job(env) as scoped:
                subprocess.run([binary, "task", "run", sample, "--qwen", "--quality", quality],
                               env=scoped, stdout=subprocess.DEVNULL, check=True)
        if not self.ready:
            raise RuntimeError("No Qwen model was warmed")

    def close(self):
        with self.lock:
            self._stop()

    def _stop(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        if self.child:
            if self.child.poll() is None:
                if os.name == "nt":
                    self.child.kill()
                else:
                    try:
                        os.killpg(self.child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            self.child.wait()
            self.child.stdin.close()
            self.child = self.key = None

    def _start(self, argv, env):
        from modelctl import ROOT, resource_view, mlx_runtime_path
        view = resource_view()
        backend = Path(argv[0]).name
        directory = Path(argv[argv.index("-m") + 1])
        command = []
        if backend == "qwen_task.py":
            if sys.platform != "darwin" or directory not in (view / "qwen/model", view / "qwen-live/model"):
                raise ValueError("Expected a managed MLX model")
            command = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"]
            python = mlx_runtime_path() / "bin/python"
            scripts = directory.parent / "asr"
        elif backend == "transformers_task.py":
            from portable_qwen import interpreter, runtime_path
            device = argv[argv.index("--device") + 1]
            if device not in ("cpu", "cuda") or directory not in (view / "qwen-0.6b", view / "qwen-1.7b"):
                raise ValueError("Expected a managed Transformers model")
            python = interpreter(runtime_path(device))
            scripts = ROOT / "adapters/recognition/qwen"
        else:
            raise ValueError("Unknown worker")
        key = (backend, python, directory, device if backend == "transformers_task.py" else "metal")
        if self.child and self.key == key and self.child.poll() is None:
            return
        self._stop()
        launcher = scripts / "resident.py"
        child_env = dict(env, ASR_NATIVE_HOME=str(view / "native"), HF_HUB_OFFLINE="1",
                         TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
        for name in ("ASR_INTERNAL_RESIDENT", "ASR_INTERNAL_WARM", "ASR_INTERNAL_TASK_PARENT_PID", "ASR_TASK_DIRECTORY",
                     "ASR_HTTP_TOKEN", "ASR_TOKEN", "ASR_EXTRA_TOKENS"):
            child_env.pop(name, None)
        self.child = subprocess.Popen([*command, python, "-X", "utf8", "-E", "-s", "-B", launcher, backend],
                                      stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, env=child_env,
                                      start_new_session=os.name != "nt")
        self.key = key
        if env.get("ASR_VERBOSE") == "1":
            print("Started resident model process", self.child.pid, file=sys.stderr)

    def _serve(self, root, env, stop):
        last = time.monotonic()

        def heartbeat():
            nonlocal last
            if time.monotonic() - last >= 2:
                (root / "alive").touch()
                last = time.monotonic()

        request = root / "request"
        try:
            while not stop.wait(.05):
                if request.is_file():
                    break
                heartbeat()
            else:
                return
            argv = json.loads(request.read_bytes())
            with self.lock:
                if self.timer:
                    self.timer.cancel()
                    self.timer = None
                self._start(argv, env)
                self.child.stdin.write((json.dumps([str(root), argv]) + "\n").encode())
                self.child.stdin.flush()
                while not (root / "status").exists():
                    stopping = stop.wait(.05)
                    if (root / "status").exists():
                        break
                    if stopping or self.child.poll() is not None:
                        self._stop()
                        publish(root / "status", "4")
                        return
                    heartbeat()
                if (root / "status").read_text() != "0":
                    self._stop()
                    return
                self._schedule_expiry(self.seconds)
        except (OSError, ValueError, IndexError):
            self.close()
            publish(root / "status", "3")

    def _schedule_expiry(self, delay):
        self.deadline = time.monotonic() + delay
        self.timer = threading.Timer(delay, self._expire)
        self.timer.daemon = True
        self.timer.start()

    def _expire(self):
        with self.lock:
            if self.timer is threading.current_thread():
                self._stop()

    @contextmanager
    def job(self, env):
        if not self.seconds or env.get("ASR_QWEN_HOME") or env.get("ASR_QWEN_LIVE_HOME"):
            yield env
            return
        with tempfile.TemporaryDirectory(prefix="asr-resident-") as name:
            root = Path(name)
            (root / "alive").touch()
            stop = threading.Event()
            thread = threading.Thread(target=self._serve, args=(root, env, stop), daemon=True)
            scoped = dict(env, ASR_INTERNAL_RESIDENT=name)
            with self.lock:
                if self.ready and self.key and self.key[0] == "transformers_task.py":
                    # Pin the resident worker through admission and launch.
                    self.timer.cancel()
                    self.timer = None
                    scoped["ASR_INTERNAL_WARM"] = self.key[3] + ":" + self.key[2].name
            thread.start()
            try:
                yield scoped
            finally:
                stop.set()
                thread.join()
                with self.lock:
                    if self.child and not self.timer:
                        self._schedule_expiry(max(0, self.deadline - time.monotonic()))


def serve(backend):
    if backend == "qwen_task.py":
        from qwen_task import recognize
    else:
        from transformers_task import main as recognize
    # Drop all per-recording state between requests. Retain only the model instance.
    import qwen_mlx
    qwen_mlx.resident = True
    if os.name != "nt":
        from qwen_task import watch_parent
        threading.Thread(target=watch_parent, args=(os.getppid(),), daemon=True).start()
    for line in sys.stdin.buffer:
        directory, argv = json.loads(line)
        sys.argv = argv
        try:
            status = recognize() or 0
        except SystemExit as error:
            status = error.code if isinstance(error.code, int) else 4
        except Exception:
            status = 4
        sys.argv = [backend]
        publish(Path(directory) / "status", str(status))
        del argv, directory, line
        if status:
            return


if __name__ == "__main__":
    serve(sys.argv[1])
