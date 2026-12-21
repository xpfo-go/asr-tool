import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/adapters/recognition/qwen"))
try:
    from qwen_live import COUNT, LIMIT, MAX_REPLY, serve
finally:
    sys.path.pop(0)


class LiveWorkerTests(unittest.TestCase):
    def test_english_handshake_does_not_change_frame_layout(self):
        for english, label in [(False, b"ready"), (True, b"ready-en")]:
            source = io.BytesIO(COUNT.pack(1) + bytes(4))
            sink = io.BytesIO()
            serve(source, sink, lambda _: "Meeting", english=english)
            self.assertEqual(sink.getvalue(), COUNT.pack(len(label)) + label + COUNT.pack(7) + b"Meeting")

    def test_decode_failure_is_local_to_one_endpoint(self):
        responses = iter([None, "a" * (1 + MAX_REPLY), "x\0y", " 确认 OK "])

        def decode(pcm):
            self.assertEqual(pcm, bytes(4))
            result = next(responses)
            if result is None:
                raise RuntimeError()
            return result

        source = io.BytesIO((COUNT.pack(1) + bytes(4)) * 4)
        sink = io.BytesIO()
        serve(source, sink, decode)
        expected = "确认 OK".encode()
        self.assertEqual(sink.getvalue(), COUNT.pack(5) + b"ready" + bytes(12)
                         + COUNT.pack(len(expected)) + expected)

    def test_invalid_frames_are_fatal_before_decoding(self):
        for data in (b"x", COUNT.pack(0), COUNT.pack(LIMIT + 1), COUNT.pack(1) + bytes(3)):
            sink = io.BytesIO()
            with self.assertRaises(ValueError):
                serve(io.BytesIO(data), sink, lambda _: self.fail("invalid audio reached decoder"))
            self.assertEqual(sink.getvalue(), COUNT.pack(5) + b"ready")
