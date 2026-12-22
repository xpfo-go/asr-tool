import io
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/adapters/recognition/qwen"))
try:
    from qwen_mlx import LARGE_HASH, Q8_HASH, QwenRuntime
    from qwen_live import COUNT, LIMIT, MAX_REPLY, serve
finally:
    sys.path.pop(0)


class LiveWorkerTests(unittest.TestCase):
    def test_runtime_rejects_unsupported_weights_before_loading_mlx(self):
        for digest, live in [("unverified", False), (LARGE_HASH, True)]:
            with self.assertRaises(ValueError):
                QwenRuntime(Path("unused"), digest, live=live)

    def test_runtime_prepares_and_releases_the_model(self):
        mx = Mock()
        mx.default_device.return_value.type = mx.gpu
        utils = Mock()
        modules = {"mlx": Mock(core=mx), "mlx.core": mx, "mlx_audio.stt.utils": utils}
        with patch.dict(sys.modules, modules), patch.dict("os.environ", {}):
            runtime = QwenRuntime(Path("local"), Q8_HASH, live=True)
            self.assertEqual(runtime.backend, "metal")
            mx.set_cache_limit.assert_called_once_with(256 * 1024**2)
            utils.load_model.assert_called_once_with("local")
            mx.eval.assert_called_once_with(utils.load_model.return_value.parameters())
            runtime.release()
            mx.clear_cache.assert_called_once()
            with self.assertRaises(RuntimeError):
                runtime.decode([], 20, 640)

    def test_english_handshake_does_not_change_frame_layout(self):
        for english, label in [(False, b"ready"), (True, b"ready-en")]:
            source = io.BytesIO(COUNT.pack(1) + bytes(4))
            sink = io.BytesIO()
            serve(source, sink, lambda _: "Meeting", english=english)
            self.assertEqual(sink.getvalue(), COUNT.pack(len(label)) + label + COUNT.pack(7) + b"Meeting")

    def test_live_worker_announces_actual_device_and_language(self):
        for english, label in [(True, b"ready-en:metal"), (False, b"ready:cpu")]:
            sink = io.BytesIO()
            serve(io.BytesIO(), sink, None, english=english, backend="metal" if english else "cpu")
            self.assertEqual(sink.getvalue(), COUNT.pack(len(label)) + label)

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
