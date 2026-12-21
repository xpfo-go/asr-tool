"""File-backed PCM for fixed-window Qwen without loading MLX on test hosts."""

from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import wave

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src/adapters/recognition/qwen"))
try:
    from qwen_mlx import (SAMPLE_RATE, check_caf_data, check_flac_duration,
                          decode_windows, decoded_windows, windowed_audio)
finally:
    sys.path.pop(0)


class PCMWindowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "录音 1.wav"

    def write(self, samples, channels=1, width=2, rate=SAMPLE_RATE):
        with wave.open(str(self.file), "wb") as w:
            w.setparams((channels, width, rate, 0, "NONE", "not compressed"))
            w.writeframes(samples)

    def test_speaker_reader_shares_pcm_without_calling_mlx(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading

        signed = np.arange(-32768, 32768, dtype="<i2")
        self.write(signed.tobytes())
        owner = threading.get_ident()

        def convert(samples):
            self.assertEqual(threading.get_ident(), owner)
            return samples

        def read(view, offset):
            for i in range(100):
                start = (offset + 601 * i) % 62000
                np.testing.assert_array_equal(view[start:start+3000], signed[start:start+3000] / 32768.)

        with windowed_audio(self.file, convert) as audio, ThreadPoolExecutor(max_workers=1) as pool:
            other = audio.cpu_view()
            self.assertIs(other.reader, audio.reader)
            pending = pool.submit(read, other, 18000)
            read(audio, 0)
            pending.result()

    def test_seek_for_retries_alignment_and_partial_tail(self):
        signed = np.arange(-32768, 32768, dtype="<i2")
        self.write(signed.tobytes())
        convert = Mock(side_effect=lambda samples: samples)
        with windowed_audio(self.file, convert) as audio:
            self.assertEqual(len(audio), len(signed))
            convert.assert_not_called()
            for a, b in [(0, 32000), (32000, 64000), (0, 400), (64000, 96000), (1, 129)]:
                actual = audio[a:b]
                self.assertEqual(actual.dtype, np.float32)
                np.testing.assert_array_equal(actual, signed[a:b].astype(np.float32) / 32768)
            self.assertEqual(convert.call_count, 5)
        self.assertIsNone(audio.reader.getfp())

    def test_split_and_silent_tail_keep_timeline(self):
        samples = np.ones(SAMPLE_RATE * 6 + 137, dtype="<i2")
        samples[SAMPLE_RATE * 4:] = 0
        self.write(samples.tobytes())
        model = Mock()
        model.generate.side_effect = [
            SimpleNamespace(segments=[], generation_tokens=128, text="discard"),
            SimpleNamespace(segments=[1], generation_tokens=1, language=["Chinese"], text="A"),
            SimpleNamespace(segments=[1], generation_tokens=1, language=["Chinese"], text="B"),
        ]
        with windowed_audio(self.file, np.asarray) as audio:
            result = decode_windows(model, audio, SAMPLE_RATE, 4, 128, lambda _: None)
        self.assertEqual([w["samples"] for w in result], [32000, 64000, 137])
        self.assertEqual([w["result"]["text"] for w in result], ["A", "B", ""])
        self.assertTrue(result[0]["retried"])
        self.assertEqual(result[-1]["end"], len(samples)/SAMPLE_RATE)

    def test_truncated_pcm_never_reaches_asr_or_the_fallback_decoder(self):
        for args in ({}, dict(rate=44100), dict(channels=2, rate=48000), dict(width=3),
                     dict(width=1)):
            for missing in (1, 48):
                with self.subTest(args=args, missing=missing):
                    self.write(bytes(960), **args)
                    self.file.write_bytes(self.file.read_bytes()[:-missing])
                    with self.assertRaisesRegex(ValueError, "Truncated"):
                        with windowed_audio(self.file, np.asarray):
                            self.fail("Partial PCM reached a decoder")

    def test_empty_or_inconsistent_pcm_never_reaches_asr(self):
        self.write(b"")
        with self.assertRaisesRegex(ValueError, "Missing PCM"):
            with windowed_audio(self.file, np.asarray):
                self.fail("Empty PCM reached a decoder")
        self.write(bytes(512))
        raw = self.file.read_bytes()[:-48]
        self.file.write_bytes(raw[:4] + (len(raw) - 8).to_bytes(4, "little") + raw[8:])
        with self.assertRaisesRegex(ValueError, "Truncated"):
            with windowed_audio(self.file, np.asarray):
                self.fail("Inconsistent RIFF length reached a decoder")

    def test_single_frame_and_trailing_metadata_are_allowed(self):
        self.write(b"\x00\x40")
        raw = self.file.read_bytes() + b"JUNK\x04\x00\x00\x00abcd"
        self.file.write_bytes(raw[:4] + (len(raw) - 8).to_bytes(4, "little") + raw[8:])
        with windowed_audio(self.file, np.asarray) as audio:
            self.assertEqual(len(audio), 1)
            np.testing.assert_array_equal(audio[:], [0.5])

    def test_short_read_during_transcription_is_still_rejected(self):
        self.write(bytes(512))
        with windowed_audio(self.file, np.asarray) as audio:
            with patch.object(audio.reader, "readframes", return_value=bytes(510)):
                with self.assertRaisesRegex(ValueError, "Truncated"):
                    audio[0:256]

    def test_caf_chunk_extents_and_streaming_data(self):
        def chunk(tag, length):
            return tag + length.to_bytes(8, "big", signed=True)

        # A tag name in an odd-length metadata field is not a chunk header.
        preamble = b"caff\0\1\0\0" + chunk(b"info", 5) + b"data!"
        payload = bytes(4 + 8192)
        complete = preamble + chunk(b"data", len(payload)) + payload
        for valid in (complete, complete + chunk(b"free", 0),
                      preamble + chunk(b"data", -1) + payload):
            self.file.write_bytes(valid)
            check_caf_data(self.file)
        for invalid in (complete[:-1], complete[:-4096], preamble,
                        preamble + chunk(b"data", -2) + payload,
                        preamble + chunk(b"data", 4) + bytes(4),
                        preamble + chunk(b"data", -1) + bytes(4),
                        preamble + chunk(b"info", 2**63 - 1)):
            self.file.write_bytes(invalid)
            with self.assertRaises(ValueError):
                check_caf_data(self.file)

    def test_native_flac_checks_only_declared_output_duration(self):
        check_flac_duration({}, 7000)
        check_flac_duration({"duration": "12.000000"}, 12 * SAMPLE_RATE)
        check_flac_duration({"duration": "1.000023"}, SAMPLE_RATE + 1)
        for frames in (0, 91008, 12 * SAMPLE_RATE - 2, 12 * SAMPLE_RATE + 2):
            with self.assertRaises(ValueError):
                check_flac_duration({"duration": "12.000000"}, frames)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required to create M4A")
    def test_lossless_compressed_windows_seek_and_close_even_on_cancel(self):
        signed = np.arange(-32768, 32768, dtype="<i2")
        self.write(signed.tobytes())
        media = self.file.with_suffix(".m4a")
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(self.file),
                        "-c:a", "alac", "-movflags", "+faststart", str(media)], check=True)
        track = dict(codec_name="alac", duration="4.096000")
        with self.assertRaises(KeyboardInterrupt):
            with decoded_windows(media, np.asarray, track) as audio:
                self.assertEqual(len(audio), len(signed))
                if os.name == "posix":
                    self.assertEqual(os.fstat(audio.reader.fileno()).st_nlink, 0)
                for a, b in [(100, 300), (0, 65536), (65500, 65536), (5, 6)]:
                    np.testing.assert_array_equal(audio[a:b], signed[a:b].astype(np.float32) / 32768)
                raise KeyboardInterrupt()
        self.assertTrue(audio.reader.closed)
        media.write_bytes(media.read_bytes()[:media.stat().st_size // 2])
        with self.assertRaises((ValueError, subprocess.CalledProcessError)):
            with decoded_windows(media, np.asarray, track):
                self.fail("A partial decode must not reach ASR")

    @patch("qwen_mlx.subprocess.run")
    def test_aac_padding_cannot_create_a_spoken_window(self, run):
        samples = np.full(60 * SAMPLE_RATE + 512, 7, dtype="<i2")
        run.side_effect = lambda *args, **kw: kw["stdout"].write(samples.tobytes())
        track = dict(codec_name="aac", sample_rate="16000", duration="60")
        with decoded_windows(self.file, np.asarray, track) as audio:
            model = Mock()
            model.generate.return_value = SimpleNamespace(segments=[1], generation_tokens=1,
                                                          language=["Chinese"], text="嗯。")
            windows = decode_windows(model, audio, SAMPLE_RATE, 60, 8192, lambda _: None)
            self.assertEqual([w["samples"] for w in windows], [60 * SAMPLE_RATE])
            self.assertEqual(model.generate.call_count, 1)
            self.assertEqual(windows[0]["result"]["text"], "嗯。")
            self.assertEqual(len(audio[:]), 60 * SAMPLE_RATE)

    @patch("qwen_mlx.subprocess.run")
    def test_real_short_aac_tail_is_kept_without_silence_or_energy_rules(self, run):
        samples = np.arange(60 * SAMPLE_RATE + 512, dtype="<i2")
        run.side_effect = lambda *args, **kw: kw["stdout"].write(samples.tobytes())
        track = dict(codec_name="aac", sample_rate="16000")
        for declared, extra in [("60.002", 32), ("60.032", 512), ("60.0325", 512), (None, 512)]:
            info = dict(track, duration=declared) if declared else track
            with decoded_windows(self.file, np.asarray, info) as audio:
                actual = audio[60 * SAMPLE_RATE:]
                np.testing.assert_array_equal(actual, samples[60 * SAMPLE_RATE:60 * SAMPLE_RATE+extra] / 32768)

    @patch("qwen_mlx.subprocess.run")
    def test_successful_decoder_with_short_output_is_not_a_complete_recording(self, run):
        track = dict(codec_name="aac", sample_rate="48000", duration="1")
        for size in (0, 1, 31000, 32001, 34000):
            def write_audio(command, *, stdout, check):
                self.assertTrue(check)
                self.assertIn("-xerror", command)
                stdout.write(bytes(size))
            run.side_effect = write_audio
            with self.assertRaises(ValueError):
                with decoded_windows(self.file, np.asarray, track):
                    self.fail("Invalid PCM reached ASR")
            self.assertTrue(run.call_args.kwargs["stdout"].closed)
        run.side_effect = lambda *args, **kw: kw["stdout"].write(bytes(32640))
        with decoded_windows(self.file, np.asarray, track) as audio:
            self.assertEqual(len(audio), 16000)

    def test_other_encodings_still_use_the_existing_decoder(self):
        for args in (dict(rate=44100), dict(channels=2), dict(width=3), dict(width=1)):
            self.write(bytes(96), **args)
            with windowed_audio(self.file, np.asarray) as audio:
                self.assertIsNone(audio)
        self.file.write_bytes(b"fLaC" + bytes(512))
        with windowed_audio(self.file, np.asarray) as audio:
            self.assertIsNone(audio)
