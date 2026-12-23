"""Check model lifetime, including interruption and failure, without any weights."""
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from adapters.recognition.qwen.resident import Session, duration, publish, relay

WORKER = """
import json, sys, time
from pathlib import Path
for line in sys.stdin.buffer:
    folder, argv = json.loads(line)
    root = Path(folder)
    if argv[-1] == 'crash':
        sys.exit(4)
    if argv[-1] == 'hold':
        (root / 'busy').touch()
        time.sleep(60)
    (root / 'result').write_text('0')
    (root / 'result').replace(root / 'status')
"""


class Worker(Session):
    def _start(self, argv, env):
        if not self.child:
            self.child = subprocess.Popen([sys.executable, "-c", WORKER], stdin=subprocess.PIPE,
                                          start_new_session=os.name != "nt")


def until(condition):
    deadline = time.monotonic() + 5
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("worker timed out")
        time.sleep(.02)


class Lifetime(unittest.TestCase):
    def setUp(self):
        self.session = Worker(20)
        self.addCleanup(self.session.close)

    def request(self, action):
        with self.session.job({}) as scoped, patch.dict(os.environ, scoped), patch.object(sys, "argv", [action]):
            return relay()

    def test_reuse_exit_and_recovery(self):
        self.assertEqual(self.request("first"), 0)
        first = self.session.child
        self.assertTrue(self.session.ready)
        self.assertEqual(self.request("next"), 0)
        self.assertIs(first, self.session.child)
        self.assertEqual(self.request("crash"), 4)
        self.assertFalse(self.session.ready)
        self.assertEqual(self.request("after"), 0)
        self.assertIsNot(first, self.session.child)

    def test_cancel_active_job(self):
        with self.session.job({}) as scoped:
            folder = Path(scoped["ASR_INTERNAL_RESIDENT"])
            publish(folder / "request", '["hold"]')
            until((folder / "busy").exists)
            child = self.session.child
        self.assertIsNotNone(child.poll())
        self.assertIsNone(self.session.child)
        self.assertFalse(folder.exists())

    def test_idle_expiry(self):
        self.session.seconds = .25
        self.assertEqual(self.request("short"), 0)
        until(lambda: self.session.child is None)

    def test_duration_and_opt_out(self):
        self.assertEqual(duration("24h"), 86400)
        self.assertEqual(duration("10m"), 600)
        for bad in ("25h", "-1", "1min", "4.5s"):
            with self.assertRaises(ValueError):
                duration(bad)
        for env in ({"ASR_QWEN_HOME": "custom"}, {"ASR_QWEN_LIVE_HOME": "custom"}):
            with self.session.job(env) as scoped:
                self.assertEqual(scoped, env)
        with Session(0).job({}) as scoped:
            self.assertEqual(scoped, {})


if __name__ == "__main__":
    unittest.main()
