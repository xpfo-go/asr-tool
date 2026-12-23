#!/usr/bin/env python3
"""Offline Qwen3-ASR MLX decoder with an optional approximate playback index."""

import argparse
from contextlib import contextmanager, ExitStack
import hashlib
import os
import re
import subprocess
import tempfile
import json
import sys
import time
import threading
import wave
from pathlib import Path

from draft_archive import attach_archive, fingerprint, present_on_video_clock

MODEL_ID = (
    "mlx-community/Qwen3-ASR-0.6B-4bit"
    "@70ccd0ba0c24b0c78efc313ce81c1c78c64a3dd7"
)
Q8_HASH = "b5bfe4abc1b4c6e58b633096682ec2b6297298add1527119936107d211adf0e8"
Q4_HASH = "70c7e67e588062adce4f10796e47ad42ead51c6671eda61a0987eae38ca95ddf"
Q8_ID = "mlx-community/Qwen3-ASR-0.6B-8bit#" + Q8_HASH
LARGE_HASH = "bf304b009cc7eca79283056f787b44c952d24ac22cec787b39732bba3c23c13c"
LARGE_ID = "mlx-community/Qwen3-ASR-1.7B-8bit#" + LARGE_HASH
MODEL_IDS = {Q4_HASH: MODEL_ID, Q8_HASH: Q8_ID, LARGE_HASH: LARGE_ID}
MAX_TOKENS = 8192
SAMPLE_RATE = 16000
WINDOW_SECONDS = 20
TOKENS_PER_SECOND = 32
MIN_TOKEN_BUDGET = 64
MIN_RETRY_SECONDS = 4


resident = False
_cached = None


def runtime_for(key, load):
    global _cached
    if not resident:
        return load()
    if _cached is None or _cached[0] != key:
        _cached = None
        _cached = (key, load())
    else:
        _cached[1].load_seconds = 0.0
    return _cached[1]


class QwenRuntime:
    """One verified local MLX model per worker. File, replay and live share loading."""

    def __init__(self, directory, digest, *, live=False, bounded_cache=True):
        if digest not in MODEL_IDS or (live and digest != Q8_HASH):
            raise ValueError("Unsupported Qwen weights for this task")
        os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
        import mlx.core as mx
        from mlx_audio.stt.utils import load_model

        self.mx = mx
        if bounded_cache:
            mx.set_cache_limit(256 * 1024**2)
        started = time.monotonic()
        self.model = load_model(str(directory))
        mx.eval(self.model.parameters())
        self.load_seconds = time.monotonic() - started
        self.backend = "metal" if mx.default_device().type == mx.gpu else "cpu"

    def decode(self, samples, window_seconds, max_tokens, **options):
        if self.model is None:
            raise RuntimeError("Qwen runtime has been released")
        return decode_windows(self.model, samples, SAMPLE_RATE, window_seconds, max_tokens, self.mx.eval, **options)

    def release(self):
        self.model = None
        self.mx.clear_cache()


class IncompleteGeneration(ValueError):
    """No text from this attempt may be published."""


def validate_generation(result, max_tokens):
    if len(result.segments) != 1 or result.generation_tokens >= max_tokens:
        raise IncompleteGeneration("Cannot verify complete generation for this recording")


def quiet_end(samples, begin, limit, sample_rate, *, longest=False):
    """Pick the last 200 ms pause or the midpoint of the longest qualifying pause."""
    import numpy as np
    frame = max(1, sample_rate // 50)
    start = max(begin + (limit - begin) // 2, limit - (8 if longest else 4) * sample_rate)
    count = (limit - start) // frame
    if count < 10:
        return limit
    frames = samples[start:start + count * frame].reshape(count, frame)
    energy = np.mean(frames ** 2, axis=1)
    # Require sustained quiet relative to the local speech level.
    threshold = np.percentile(energy, 90) * .01
    if longest:
        edges = np.diff(np.pad((energy <= threshold).astype(int), 1))
        runs = [(b-a, b) for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=True)
                if b-a >= 10]
        if not runs:
            return limit
        length, end = max(runs)
        return start + int(end - length//2) * frame
    quiet = np.convolve((energy <= threshold).astype(int), np.ones(10), mode="valid")
    candidates = np.flatnonzero(quiet == 10)
    if not len(candidates):
        return limit
    return start + (int(candidates[-1]) + 5) * frame


def vocabulary(prompt):
    """Accept plain, bounded user terms. Do not accept template markers."""
    if not prompt:
        return []
    if len(prompt) > 1024 or any(ord(c) < 32 or c in "<>" for c in prompt):
        raise ValueError("Expected a short, single-line list of terms without markup")
    terms = list(dict.fromkeys(t.strip() for t in re.split("[,，]", prompt) if t.strip()))
    if not terms or len(terms) > 64 or any(len(t) > 80 for t in terms):
        raise ValueError("Expected 1–64 terms, each at most 80 characters")
    return terms


def _decode_chunk(model, audio, begin, end, sample_rate, max_tokens, *, evaluate, language, options):
    import numpy as np

    initial_end = end
    while True:
        budget = min(max_tokens, max(MIN_TOKEN_BUDGET, TOKENS_PER_SECOND * (end - begin) // sample_rate))
        chunk = audio[begin:end]
        # A forced language can elicit text from exact digital silence.
        # Keep the interval, including silent halves of split retries.
        pcm = np.asarray(chunk)
        if pcm.ndim == 1 and not pcm.any():
            text, languages, generated = "", [], 0
            break
        result = model.generate(chunk, language=language, temperature=0.0,
                                verbose=False, max_tokens=budget, **options)
        evaluate(result.text)
        try:
            validate_generation(result, budget)
            text, languages, generated = result.text, result.language, result.generation_tokens
            break
        except IncompleteGeneration:
            print(f"retry {begin}:{end} tokens={result.generation_tokens} segments={len(result.segments)}",
                  file=sys.stderr, flush=True)
            if end - begin < MIN_RETRY_SECONDS * sample_rate:
                raise
            end = (begin + end) // 2
    # MLX can omit the language tag on both speech and silent tails.
    # Keep the original text, never infer language from adjacent windows.
    if languages is None or languages == [None]:
        languages = []
    if any(tag in text for tag in ("<asr_text>", "<|im_start|>", "<|im_end|>", "\ufffd")):
        raise ValueError("Invalid MLX transcript metadata")
    if not isinstance(languages, list) or not all(isinstance(x, str) and x for x in languages):
        raise ValueError("Invalid MLX language metadata")
    return pcm, end, {
        "start": begin / sample_rate,
        "end": end / sample_rate,
        "samples": end - begin,
        "generation_tokens": generated, "token_budget": budget,
        "retried": end != initial_end,
        "result": {"text": text, "lang": sorted(set(languages))},
    }


def decode_windows(model, audio, sample_rate, window_seconds, max_tokens, evaluate, *,
                   pause_aware=False, language=None, longest_pause=False, hotwords=None, progress=None,
                   on_window=None, checkpoint=None):
    import numpy as np

    options = {"hotwords": hotwords} if hotwords else {}
    window_samples = sample_rate * window_seconds
    windows = []
    if sample_rate <= 0 or window_samples <= 0 or max_tokens <= 0:
        raise ValueError("Invalid window size")
    samples = None
    if pause_aware or longest_pause:
        samples = np.asarray(audio, dtype=np.float32)
        if samples.ndim != 1 or not np.isfinite(samples).all():
            raise ValueError("Expected finite mono audio")
    begin = 0
    if checkpoint:
        windows = checkpoint.restore(audio, sample_rate, window_samples)
        for window in windows:
            if on_window:
                on_window(window)
            begin += window["samples"]
        if progress and begin:
            progress("transcribing", begin, len(audio))
    while begin < len(audio):
        end = min(begin + window_samples, len(audio))
        if (pause_aware or longest_pause) and end < len(audio):
            end = quiet_end(samples, begin, end, sample_rate, longest=longest_pause)
        pcm, end, window = _decode_chunk(model, audio, begin, end, sample_rate, max_tokens,
                                         evaluate=evaluate, language=language, options=options)
        windows.append(window)
        if checkpoint:
            checkpoint.save(windows, pcm, len(audio))
        if on_window:
            on_window(windows[-1])
        begin = end
        if progress:
            progress("transcribing", begin, len(audio))
    return windows


def publish(path, content):
    """Link the complete file into place without replacing media or another draft."""
    stream = tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
    try:
        with stream:
            stream.write(content)
        os.link(stream.name, path)
    finally:
        os.unlink(stream.name)


def transcript(windows):
    return " ".join(w["result"]["text"] for w in windows if w["result"]["text"])


class PCMWindows:
    """Seekable mono PCM. ASR, split retries and alignment may read the same span again."""

    ndim = 1

    def __init__(self, reader, array, *, raw_frames=None):
        self.reader = reader
        self.array = array
        self.raw_frames = raw_frames
        self._lock = threading.Lock()

    def cpu_view(self):
        """Share the reader, never an MLX array, with the speaker worker."""
        import copy
        import numpy as np

        view = copy.copy(self)
        view.array = np.asarray
        return view

    def __len__(self):
        return self.reader.getnframes() if self.raw_frames is None else self.raw_frames

    def __getitem__(self, key):
        import numpy as np

        start, stop, stride = key.indices(len(self))
        if stride != 1 or stop <= start:
            raise ValueError("Expected a contiguous non-empty audio window")
        # Seeking and reading must be atomic across the two views.
        with self._lock:
            if self.raw_frames is None:
                self.reader.setpos(start)
                raw = self.reader.readframes(stop - start)
            else:
                self.reader.seek(start * 2)
                raw = self.reader.read((stop - start) * 2)
        if len(raw) != (stop - start) * 2:
            raise ValueError("Truncated PCM recording")
        # Match mlx_audio's signed int16 -> float32 conversion exactly.
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        samples /= 32768.0
        return self.array(samples)


@contextmanager
def decoded_windows(path, array, track):
    """Decode once into an unlinked, seekable file for ASR, retries and alignment."""
    # Match mlx-audio's FFmpeg downmix, sample rate and signed PCM. A failed
    # demux can still produce minutes of usable PCM, so check before yielding.
    with tempfile.TemporaryFile() as pcm:
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file,pipe",
            "-i", str(path.resolve()), "-map", "0:a:0", "-f", "s16le", "-acodec", "pcm_s16le",
            "-ar", str(SAMPLE_RATE), "-ac", "1", "pipe:1",
        ], stdout=pcm, check=True)
        frames, partial = divmod(pcm.seek(0, os.SEEK_END), 2)
        if partial or not frames:
            raise ValueError("Missing or incomplete audio samples")
        # AAC packets can include a final padded frame. Never accept a
        # shortened recording simply because the decoder returned success.
        if "duration" in track:
            padding = 1024 / int(track["sample_rate"]) if track["codec_name"] == "aac" else 0
            declared = float(track["duration"])
            if declared <= 0 or not -.001 <= frames / SAMPLE_RATE - declared <= padding + .001:
                raise ValueError("Decoded length disagrees with audio track")
            if track["codec_name"] == "aac":
                # FFmpeg may emit nonzero encoder padding after the presentation
                # end. It must not become a separate ASR window or speaker turn.
                frames = min(frames, round(declared * SAMPLE_RATE))
                if not frames:
                    raise ValueError("No playable AAC samples")
        yield PCMWindows(pcm, array, raw_frames=frames)


def check_caf_data(path):
    """Check the declared CAF data extent, even when ffprobe reports only the available prefix."""
    with path.open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        if stream.read(8)[:4] != b"caff":
            raise ValueError("Missing CAF header")
        # CAF chunks use signed big-endian lengths, with no alignment padding.
        while len(header := stream.read(12)) == 12:
            length = int.from_bytes(header[4:], "big", signed=True)
            if header[:4] == b"data":
                # A recording may explicitly leave the data size unknown.
                if length == -1:
                    length = size - stream.tell()
                # The length includes the four-byte edit count.
                if length <= 4 or length > size - stream.tell():
                    raise ValueError("Incomplete CAF data")
                return
            if length < 0 or length > size - stream.tell():
                break
            stream.seek(length, os.SEEK_CUR)
        raise ValueError("Missing CAF data")


def check_flac_duration(track, frames):
    """Native FLAC can specify a sample count, with no encoder padding to subtract."""
    if "duration" in track:
        # Allow a resampled frame and ffprobe's microsecond rounding.
        expected = float(track["duration"]) * SAMPLE_RATE
        if not (expected > 0 and frames > 0 and abs(frames - expected) <= 1 + SAMPLE_RATE / 1e6):
            raise ValueError("Decoded length disagrees with FLAC stream")


@contextmanager
def windowed_audio(path, array):
    """Check the declared PCM tail even when another decoder will resample it."""
    try:
        reader = wave.open(str(path), "rb")
    except (wave.Error, EOFError):
        reader = None
    if reader is not None:
        with reader:
            # A decoder can report success and a shorter duration on a partial
            # download. Check the data chunk's last frame, not the file size
            # or ffprobe's duration (which may already reflect the truncation).
            frames = reader.getnframes()
            if not frames:
                raise ValueError("Missing PCM samples")
            reader.setpos(frames - 1)
            try:
                tail = reader.readframes(1)
            except RuntimeError as exc:
                # wave rejects a seek past a shorter enclosing RIFF chunk.
                raise ValueError("Truncated PCM recording") from exc
            if len(tail) != reader.getnchannels() * reader.getsampwidth():
                raise ValueError("Truncated PCM recording")
            reader.rewind()
            if (reader.getnchannels(), reader.getsampwidth(), reader.getframerate(),
                    reader.getcomptype()) == (1, 2, SAMPLE_RATE, "NONE"):
                yield PCMWindows(reader, array)
                return
    yield None


def main(*, benchmark=False, progress=None, speaker_worker=None, bilingual_worker=None, fact_worker=None):
    with ExitStack() as resources:
        _run(resources, benchmark, progress, speaker_worker, bilingual_worker, fact_worker)


def _parse_request(benchmark, progress, speaker_worker, bilingual_worker):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("-m", "--model-dir", type=Path, required=True)
    parser.add_argument("--align-model", type=Path, help="Local Qwen3-ForcedAligner 8-bit for JSON playback hints")
    parser.add_argument("-f", "--format", choices=["json", "txt"], default="json")
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--no-speakers", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--window-seconds", type=int, choices=(20, 60, 120) if benchmark else (20, 60),
                        default=WINDOW_SECONDS if benchmark else 60)
    parser.add_argument("--language", choices=("auto", "Chinese", "English"), default="auto",
                        help="Optional primary language hint. Verify original wording on mixed speech.")
    pauses = parser.add_mutually_exclusive_group()
    pauses.add_argument("--pause-aware", action="store_true")
    pauses.add_argument("--longest-pause", action="store_true",
                        help="Experimental cut at the longest quiet interval in the final eight seconds.")
    parser.add_argument("--max-tokens", type=int, choices=(640, MAX_TOKENS), default=MAX_TOKENS,
                        help="Per-attempt generation limit. Exhausted attempts are discarded and split.")
    if progress and not benchmark:
        parser.add_argument("--checkpoint", type=Path, help=argparse.SUPPRESS)
        for flag in ("--check-speakers", "--missing-speakers", "--missing-facts",
                     "--missing-alignment", "--missing-overlap"):
            parser.add_argument(flag, action="store_true", help=argparse.SUPPRESS)
    if benchmark:
        parser.add_argument("--warm-runs", type=int, default=0)
        parser.add_argument("-p", "--prompt", default="", help="Comma-separated development vocabulary")
    args = parser.parse_args()
    terms = vocabulary(getattr(args, "prompt", ""))
    if benchmark and not args.no_speakers:
        parser.error("Qwen3-ASR MLX candidate has no verified speaker timestamps")
    if args.align_model and args.format != "json":
        parser.error("--align-model requires JSON output")
    if os.path.lexists(args.output):
        parser.error("The output already exists. Choose a new file.")
    if not args.audio.is_file() or not args.model_dir.is_dir():
        parser.error("Expected a local recording and a local model directory")
    args.model_dir = args.model_dir.resolve()
    try:
        digest = fingerprint(args.model_dir / "model.safetensors")
    except OSError:
        if progress:
            parser.exit(3, "Cannot read local Qwen weights\n")
        raise
    if digest not in MODEL_IDS:
        if progress:
            parser.exit(3, "Unverified Qwen3-ASR weights\n")
        parser.error("Unverified Qwen3-ASR weights")
    model_id = MODEL_IDS[digest]
    if bilingual_worker and (model_id != LARGE_ID or args.language != "auto" or speaker_worker):
        parser.exit(3, "Bilingual review requires a 1.7B auto draft without speakers\n")
    return parser, args, terms, digest


def _probe_recording(parser, args, progress):
    if __package__:
        from src.domains.transcripts.paragraph_audio import audio_start_ms, probe_command
    else:
        from paragraph_audio import audio_start_ms, probe_command
    try:
        probe = subprocess.run(probe_command(args.audio.resolve()), check=True, capture_output=True, timeout=15)
        metadata = json.loads(probe.stdout)
        if len(metadata["streams"]) > 1:
            parser.exit(5, "Multiple audio tracks. Export the desired track separately.\n")
        offset = audio_start_ms(metadata)
    except FileNotFoundError:
        parser.exit(2 if not progress else 7, "Missing ffprobe\n")
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError, OverflowError):
        parser.exit(6, "Cannot verify audio timeline. Export the audio as a WAV file.\n")
    if metadata["format"]["format_name"] == "caf":
        try:
            check_caf_data(args.audio)
        except (OSError, ValueError):
            parser.exit(8, "Cannot read the complete CAF recording. Check the original file.\n")
    return metadata, offset


def _load_input(resources, parser, args, metadata, fixed_windows, array):
    audio = None
    if (metadata is not None and "mp4" in metadata["format"]["format_name"].split(",")
            and metadata["streams"][0].get("codec_name") in ("aac", "alac")):
        try:
            decoded = resources.enter_context(decoded_windows(args.audio, array, metadata["streams"][0]))
        except FileNotFoundError:
            parser.exit(7, "Missing ffmpeg\n")
        except (OSError, subprocess.CalledProcessError, KeyError, ValueError, ZeroDivisionError):
            parser.exit(8, "Incomplete audio decode. Check the original recording and available space.\n")
        audio = decoded if fixed_windows else decoded[:]

    if audio is None:
        try:
            pcm = resources.enter_context(windowed_audio(args.audio, array))
        except (EOFError, OSError, ValueError, wave.Error):
            parser.exit(8, "Cannot read the complete PCM recording. Check the original WAV file.\n")
        if fixed_windows:
            audio = pcm
    return audio


def _validate_audio(parser, metadata, audio):
    if metadata is not None and metadata["format"]["format_name"] == "flac":
        try:
            check_flac_duration(metadata["streams"][0], len(audio))
        except (TypeError, ValueError):
            parser.exit(8, "Cannot read the complete FLAC recording. Check the original file.\n")
    if not len(audio) or audio.ndim != 1:
        parser.error("Expected non-empty mono audio")
    duration = len(audio) / SAMPLE_RATE
    if metadata is not None:
        if __package__:
            from src.domains.transcripts.paragraph_audio import truncated_gapless_mp3
        else:
            from paragraph_audio import truncated_gapless_mp3
        if truncated_gapless_mp3(metadata, duration):
            parser.exit(8, "Decoded MP3 is shorter than its gapless track. Check the original recording.\n")
    return duration


def _decode_draft(runtime, args, audio, terms, checkpoint, *, progress, bilingual_worker):
    checks = primary_text = None
    transcription_started = time.monotonic()
    if progress:
        progress("transcribing", 0, len(audio))
    if bilingual_worker:
        from bilingual import review

        def decode(samples, **options):
            return runtime.decode(samples, args.window_seconds, args.max_tokens,
                                  checkpoint=checkpoint if samples is audio else None, **options)

        windows, checks, primary_text = review(bilingual_worker, audio, decode, progress,
                                               align=bool(args.align_model))
    else:
        windows = runtime.decode(audio, args.window_seconds, args.max_tokens,
                                 pause_aware=args.pause_aware, longest_pause=args.longest_pause,
                                 language=None if args.language == "auto" else args.language, hotwords=terms,
                                 progress=progress, checkpoint=checkpoint)
    elapsed_seconds = time.monotonic() - transcription_started
    return windows, checks, primary_text, elapsed_seconds


def _draft_output(args, runtime, windows, duration, model_id, elapsed_seconds):
    return {
        "duration": duration,
        "model": model_id,
        "settings": {
            "backend": "mlx",
            "engine": "qwen-mlx",
            "requested_backend": "auto",
            "selected_backend": runtime.backend,
            "selection_reason": "mlx_default_device",
            "model_load_seconds": runtime.load_seconds,
            "elapsed_seconds": elapsed_seconds,
            "language": args.language,
            "window_policy": ("longest_nonoverlapping" if args.longest_pause else
                              "quiet_nonoverlapping" if args.pause_aware else "fixed_nonoverlapping"),
            "window_seconds": args.window_seconds,
            "max_tokens": args.max_tokens,
            "token_budget_per_second": TOKENS_PER_SECOND,
            "min_token_budget": MIN_TOKEN_BUDGET,
            "retry_min_input_seconds": MIN_RETRY_SECONDS,
            "temperature": 0,
        },
        "windows": windows,
        "text": transcript(windows),
        "speakers_available": False,
        "timing": "approximate",
    }


def _warm_replay(runtime, args, audio, terms, output):
    warm = []
    for _ in range(args.warm_runs):
        start = time.monotonic()
        replay = runtime.decode(audio, args.window_seconds, args.max_tokens,
                                pause_aware=args.pause_aware, longest_pause=args.longest_pause,
                                language=None if args.language == "auto" else args.language, hotwords=terms)
        warm.append(time.monotonic() - start)
        if transcript(replay) != output["text"]:
            raise ValueError("Text changed on warm replay")
    output["settings"].update(warm_seconds=warm, mlx_peak_bytes=runtime.mx.get_peak_memory())


def _add_playback(output, args, audio, progress, *, bilingual_worker, benchmark):
    windows = output["windows"]
    if args.align_model:
        try:
            from forced_qwen import alignment_index, load_aligner

            def alignment_progress(phase, done, count):
                offset = len(windows) if bilingual_worker else 0
                progress(phase, offset + done, offset + count)

            if progress:
                alignment_progress("reviewing", 0, len(windows))
            output["playback"] = alignment_index(load_aligner(args.align_model), audio, windows,
                                                 progress=alignment_progress if progress else None)
        except Exception as exc:
            # The initial ASR draft remains usable when the optional model fails.
            print(f"Playback index unavailable ({type(exc).__name__}): {exc}", file=sys.stderr)
            output["playback"] = {"status": "unavailable", "error": type(exc).__name__}
    if progress and not benchmark and output.get("playback", {}).get("status") != "available":
        output.setdefault("warnings", []).append("alignment_unavailable")
        output.setdefault("playback", {"status": "unavailable", "error": "MissingAligner"})


def _review_archive(output, args, audio, original_hash, progress, *, speaker_worker, speaker_result, fact_worker):
    import mlx.core as mx

    attach_archive(output, args.audio, original_hash)
    missing_overlap = getattr(args, "missing_overlap", False)
    if missing_overlap:
        output.setdefault("warnings", []).append("overlap_review_unavailable")
    if speaker_worker:
        from speaker_draft import analyze_draft
        mx.clear_cache()
        try:
            if output.get("playback", {}).get("status") != "available":
                raise ValueError("Missing word timing")
            analyze_draft(output, speaker_worker, audio, progress, pending=speaker_result,
                          enable_hints=not missing_overlap)
        except (OSError, RuntimeError, ValueError, OverflowError, TypeError, KeyError, IndexError) as exc:
            # Never discard a usable raw draft on analysis failure.
            output.setdefault("warnings", []).append("speaker_analysis_unavailable")
            print(f"Speaker analysis unavailable ({type(exc).__name__})", file=sys.stderr)
        if fingerprint(args.audio) != original_hash:
            raise ValueError("Recording changed during speaker analysis")
    if getattr(args, "missing_speakers", False):
        output.setdefault("warnings", []).append("speaker_analysis_unavailable")
    if getattr(args, "missing_facts", False):
        output.setdefault("warnings", []).append("fact_review_unavailable")
    if getattr(args, "check_speakers", False):
        try:
            if missing_overlap or not output.get("speakers_available"):
                raise ValueError("Missing speaker check prerequisites")
            from speaker_checks import review_draft
            mx.clear_cache()
            review_draft(output, audio, Path(__file__).resolve().parents[1] / "overlap-model", progress)
        except Exception as exc:
            output.setdefault("warnings", []).append("speaker_check_unavailable")
            print(f"Speaker check unavailable ({type(exc).__name__})", file=sys.stderr)
        if fingerprint(args.audio) != original_hash:
            raise ValueError("Recording changed during speaker review")
    if fact_worker:
        from fact_review import review as check_facts
        try:
            check_facts(output, fact_worker, args.audio, args.output, progress)
        except (OSError, RuntimeError, subprocess.SubprocessError, ValueError, KeyError, TypeError, IndexError) as exc:
            output.setdefault("warnings", []).append("fact_review_unavailable")
            print(f"Fact review unavailable ({type(exc).__name__})", file=sys.stderr)
        if fingerprint(args.audio) != original_hash:
            raise ValueError("Recording changed during fact review")


def _store_draft(parser, args, output, progress):
    content = output["text"] if args.format == "txt" else json.dumps(output, ensure_ascii=False, indent=2)
    try:
        publish(args.output, content + "\n")
    except OSError as error:
        if progress is None:
            raise
        parser.exit(9, f"Cannot store transcript. Check available space and write access ({error.strerror}).\n")


def _open_checkpoint(args, original_hash, model_id):
    if not getattr(args, "checkpoint", None) or args.pause_aware or args.longest_pause:
        return None
    from window_resume import WindowResume
    identity = [original_hash, model_id, args.language, args.window_seconds, args.max_tokens,
                SAMPLE_RATE, fingerprint(Path(__file__)), Path(sys.prefix).resolve().name]
    return WindowResume(args.checkpoint, identity, args.output.parent)


def _run(resources, benchmark, progress, speaker_worker, bilingual_worker, fact_worker):
    parser, args, terms, digest = _parse_request(benchmark, progress, speaker_worker, bilingual_worker)
    model_id = MODEL_IDS[digest]
    original_hash = None if benchmark else fingerprint(args.audio)
    metadata, offset = (None, 0) if benchmark else _probe_recording(parser, args, progress)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import mlx.core as mx
    from mlx_audio.stt.utils import load_audio

    fixed_windows = not (args.pause_aware or args.longest_pause)
    audio = _load_input(resources, parser, args, metadata, fixed_windows, mx.array)
    runtime = runtime_for((args.model_dir, digest),
                          lambda: QwenRuntime(args.model_dir, digest, bounded_cache=bool(progress)))
    if audio is None:
        audio = load_audio(str(args.audio), sr=SAMPLE_RATE)
    duration = _validate_audio(parser, metadata, audio)
    speaker_result = None
    if speaker_worker and args.align_model and isinstance(audio, PCMWindows):
        from speaker_draft import background_analysis
        speaker_result = resources.enter_context(background_analysis(speaker_worker, audio.cpu_view()))
    checkpoint = _open_checkpoint(args, original_hash, model_id)

    windows, checks, primary_text, elapsed_seconds = _decode_draft(
        runtime, args, audio, terms, checkpoint, progress=progress, bilingual_worker=bilingual_worker)
    output = _draft_output(args, runtime, windows, duration, model_id, elapsed_seconds)
    if checkpoint and checkpoint.reused:
        output["settings"]["resumed_windows"] = checkpoint.reused
    if benchmark:
        _warm_replay(runtime, args, audio, terms, output)
    if bilingual_worker:
        output["settings"]["language"] = "zh-en"
        output["primary_text"] = primary_text
        output["language_checks"] = checks
        if any("error" in check for check in checks):
            output["warnings"] = ["language_check_unavailable"]
    if terms:
        output["settings"]["vocabulary_sha256"] = hashlib.sha256(", ".join(terms).encode()).hexdigest()
    if not resident and (args.align_model or fact_worker):
        runtime.release()
    _add_playback(output, args, audio, progress, bilingual_worker=bilingual_worker, benchmark=benchmark)
    if progress:
        output["decoding_settings"] = output["settings"]
    if original_hash is not None:
        if args.format == "json":
            _review_archive(output, args, audio, original_hash, progress, speaker_worker=speaker_worker,
                            speaker_result=speaker_result, fact_worker=fact_worker)
            if offset:
                try:
                    present_on_video_clock(output, offset, metadata["streams"][0])
                except (KeyError, TypeError, ValueError, OverflowError):
                    parser.exit(6, "Audio does not match the video timeline. Export as WAV.\n")
        elif fingerprint(args.audio) != original_hash:
            raise ValueError("Recording changed during recognition")
    _store_draft(parser, args, output, progress)
    if not benchmark and os.environ.get("ASR_VERBOSE") != "1":
        return
    print(
        f"mlx_model_load_seconds={runtime.load_seconds:.3f} "
        f"mlx_inference_seconds={elapsed_seconds:.3f} "
        f"mlx_peak_memory_bytes={mx.get_peak_memory()}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
