"""Private retry state. Only the task controller may publish a finished draft."""

import hashlib
import json
import os
import sys
import tempfile

import numpy as np


def pcm_digest(samples):
    return hashlib.sha256(np.ascontiguousarray(samples, dtype="<f4")).hexdigest()


class WindowResume:
    def __init__(self, path, identity, staging=None):
        self.path = path
        self.identity = identity
        self.staging = staging or path.parent
        self.digests = []
        self.reused = 0

    def restore(self, audio, rate, width):
        try:
            if self.path.is_symlink() or not self.path.is_file():
                return []
            digest, data = self.path.read_bytes().split(b"\n", 1)
            if hashlib.sha256(data).hexdigest().encode() != digest:
                return []
            saved = json.loads(data)
            if saved["identity"] != self.identity or saved["length"] != len(audio):
                return []
            windows = saved["windows"]
            start = 0
            for window, expected in zip(windows, saved["pcm"], strict=True):
                end = start + window["samples"]
                if not (start < end <= min(start + width, len(audio))
                        and window["start"] == start / rate and window["end"] == end / rate
                        and pcm_digest(audio[start:end]) == expected):
                    return []
                start = end
            self.digests = saved["pcm"]
            self.reused = len(windows)
            return windows
        except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
            return []

    def save(self, windows, samples, length):
        if self.path is None:
            return
        self.digests.append(pcm_digest(samples))
        data = json.dumps(dict(identity=self.identity, length=length, pcm=self.digests,
                               windows=windows), ensure_ascii=False).encode()
        try:
            # A killed worker leaves its temporary file in disposable task staging.
            with tempfile.NamedTemporaryFile(dir=self.staging, delete=False) as tmp:
                tmp.write(hashlib.sha256(data).hexdigest().encode() + b"\n")
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, self.path)
        except OSError:
            print("Cannot save retry progress. Continuing transcription.", file=sys.stderr)
            self.path = None
