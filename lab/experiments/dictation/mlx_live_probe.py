"""Paced prefix re-decoding on public dev audio, no microphone or future context."""

import argparse
from collections import deque
import hashlib
import json
import os
from pathlib import Path
import time
import sys

from lab.experiments.recognition.mlx_qwen_candidate import (
    IncompleteGeneration, decode_windows, transcript, LARGE_ID, Q8_ID)

RATE = 16000
FRAME = 1280


def schedule(samples, *, threshold=.002, quiet_frames=8, first_frames=6, second_frames=6,
             adaptive=False, max_seconds=10, soft_limit=False, relative_pause=False, pause_deadline=False):
    """Yield the observed audio prefix on changes, and close after the configured pause or time limit."""
    recent = deque(maxlen=50)
    start = last = quiet = previews = dip = 0
    deadline = None
    active = False
    for offset in range(0, len(samples), FRAME):
        end = min(offset + FRAME, len(samples))
        block = samples[offset:end]
        power = sum(float(x) ** 2 for x in block) / len(block)
        recent.append(power)
        cutoff = threshold ** 2
        if adaptive and len(recent) >= 12:
            # Stay sensitive to soft voices. A single loud impulse should
            # never set a high threshold for the rest of the meeting.
            typical = sorted(recent)[int(.6 * len(recent))]
            cutoff = max(cutoff, min(.006 ** 2, typical * .09))
        # Zeroes can only be omitted before any pending nonzero sample.
        # A weak onset followed by a silent frame still belongs to the final.
        if not active and start == offset and not any(block):
            start = end
            continue
        if power >= cutoff:
            active = True
            quiet = 0
        else:
            quiet += 1
        if pause_deadline:
            # A possible end of speech starts a timer. More speech cannot
            # postpone it. Continuous speech can use the longer hard cap.
            typical_high = sorted(recent)[int(.8 * len(recent))]
            dip = dip + 1 if power < max(threshold ** 2, typical_high * .01) else 0
            if dip == 2 and deadline is None:
                deadline = offset - FRAME + 16 * FRAME
        required = quiet_frames
        if soft_limit and end - start >= 2 * RATE:
            # Close on a short pause before forcing a mid-word cut.
            required = min(required, 1 if end - start >= (max_seconds - 1) * RATE else 2)
        if relative_pause and active and end-start >= 1.6 * RATE:
            # Use only observed history. A large drop can mark a pause above the room noise floor.
            peak = sorted(recent)[int(.8 * len(recent))]
            if peak > cutoff and power < peak * .025:
                required = 1
                quiet = max(1, quiet)
        final = (end == len(samples) or end - start >= max_seconds * RATE or
                 (deadline is not None and end >= deadline) or (active and quiet >= required))
        interval = (first_frames, second_frames)[previews] if previews < 2 else 6
        if final or (active and not quiet and end - max(last, start) >= interval * FRAME):
            yield start, end, final
            last = end
            previews += 1
        if final:
            active = False
            quiet = 0
            start = end
            dip = 0
            deadline = None
            previews = 0


def context_tail(previous, combined):
    """Remove only the previous phrase and ordinary sentence punctuation."""
    ignored = " ，。！？、；,.!?;\n\t"
    prefix = "".join(c for c in previous if c not in ignored)
    if sum(c.isalnum() for c in prefix) < 4:
        return None
    i = 0
    for j, char in enumerate(combined):
        if char in ignored:
            continue
        if char != prefix[i]:
            return None
        i += 1
        if i == len(prefix):
            tail = combined[j+1:].lstrip(ignored)
            return tail if any(c.isalnum() for c in tail) else None
    return None


class _PrefixDecoder:
    """Keep history and provisional rollback state within one replay."""

    def __init__(self, model, audio, evaluate, *, history, preview_rollback, language,
                 final_language, history_tokens, history_preview, use_context):
        self.model, self.audio, self.evaluate = model, audio, evaluate
        self.language, self.final_language = language, final_language
        self.history_items = deque(maxlen=history)
        self.history_tokens, self.history_preview = history_tokens, history_preview
        self.preview_rollback, self.use_context = preview_rollback, use_context
        self.history_end = self.preview_steps = self.continuations = 0
        self.prior_start, self.prior_text = None, ""
        self.exhausted = []
        if preview_rollback is not None or history:
            import mlx.core as mx
            from lab.experiments.dictation.rollback_probe import continuation, retained
            self.mx, self.continuation, self.retained = mx, continuation, retained

    def decode(self, start, end, final, identity, previous):
        model, audio, evaluate = self.model, self.audio, self.evaluate
        history_items = self.history_items
        prior_start, prior_text = self.prior_start, self.prior_text
        selected = self.language
        if final and self.final_language != "inherit":
            selected = None if self.final_language == "auto" else self.final_language
        text = None
        attempted = final and self.use_context and prior_start is not None and sum(c.isalnum() for c in prior_text) >= 4
        # Dropped leading silence must not join unrelated turns or grow the
        # context without bound. Permit only the short gaps of a single pause.
        if history_items and start - self.history_end >= RATE:
            history_items.clear()
        if (final or self.history_preview) and history_items:
            prefix = "".join(t for _, t in history_items).rstrip("。！？.,，、 ")
            if prefix:
                try:
                    combined, _ = self.continuation(model._model, audio[history_items[0][0]:end],
                                                   prefix, self.mx, max_tokens=self.history_tokens,
                                                   language=self.language)
                except IncompleteGeneration:
                    self.exhausted.append(dict(utterance_id=identity, end_sample=end, final=final))
                    combined = prefix
                tail = combined[len(prefix):].lstrip("。！？.,，、 ")
                if any(c.isalnum() for c in tail):
                    text = tail
        if attempted:
            try:
                pair = decode_windows(model, audio[prior_start:end], RATE, 20, 8192, evaluate, language=selected)
                text = context_tail(prior_text, transcript(pair))
            except IncompleteGeneration:
                pass
        accepted = text is not None
        if self.preview_rollback is not None and not final:
            prefix = ""
            if self.preview_rollback and self.preview_steps >= 2:
                prefix = self.retained(model._model._tokenizer, previous, self.preview_rollback)
            text, _ = self.continuation(model._model, audio[start:end], prefix, self.mx)
            self.continuations += int(bool(prefix))
            self.preview_steps += 1
        elif not accepted:
            windows = decode_windows(model, audio[start:end], RATE, 10, 8192, evaluate, language=selected)
            text = transcript(windows)
        return text, attempted, accepted

    def finish(self, start, end, text):
        self.preview_steps = 0
        self.prior_start, self.prior_text = start, text
        if self.history_items.maxlen:
            self.history_end = end
            if not text.strip():
                self.history_items.clear()
            else:
                self.history_items.append((start, text))


def replay(model, audio, evaluate, emit, *, model_id=Q8_ID, language=None, first_frames=6, second_frames=6,
           final_language="inherit", max_preview_lag_ms=None, adaptive=False, quiet_frames=8, max_seconds=10,
           soft_limit=False, relative_pause=False, use_context=False, preview_rollback=None,
           history=0, history_preview=False,
           history_tokens=320, pause_deadline=False):
    import numpy as np
    samples = np.asarray(audio, dtype=np.float32)
    if samples.ndim != 1 or not len(samples) or not np.isfinite(samples).all():
        raise ValueError("Invalid replay audio")
    if history_tokens not in (32, 64, 320) or (not history and history_tokens != 320):
        raise ValueError("A custom continuation budget requires history")
    if history_preview and (not history or language != "Chinese" or preview_rollback is not None):
        raise ValueError("History preview requires Chinese, history and no preview rollback")
    if history and (history not in (1, 3) or use_context or final_language not in ("Chinese", "auto")):
        raise ValueError("History requires independent Chinese or automatic finals")
    if history and model_id not in (Q8_ID, LARGE_ID):
        raise ValueError("History requires a verified 8-bit Qwen3-ASR model")
    if preview_rollback is not None and (model_id != LARGE_ID or language != "Chinese"):
        raise ValueError("Rollback experiment requires 1.7B Chinese")
    decoder = _PrefixDecoder(model, audio, evaluate, history=history, preview_rollback=preview_rollback,
                             language=language, final_language=final_language, history_tokens=history_tokens,
                             history_preview=history_preview, use_context=use_context)
    emit(dict(type="run_start", sample_rate=RATE, duration=len(audio) / RATE, paced=True,
              frame_samples=FRAME, model=model_id, language=language or "auto", first_frames=first_frames,
              second_frames=second_frames, final_language=final_language,
              max_preview_lag_ms=max_preview_lag_ms, adaptive=adaptive, quiet_frames=quiet_frames,
              max_seconds=max_seconds, soft_limit=soft_limit, relative_pause=relative_pause,
              use_context=use_context, preview_rollback=preview_rollback, history=history,
              history_preview=history_preview, history_tokens=history_tokens, pause_deadline=pause_deadline,
              pcm_f32_sha256=hashlib.sha256(samples.astype("<f4", copy=False).tobytes()).hexdigest(),
              probe_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()))
    windows = schedule(samples, first_frames=first_frames, second_frames=second_frames,
                       adaptive=adaptive, quiet_frames=quiet_frames, max_seconds=max_seconds,
                       soft_limit=soft_limit, relative_pause=relative_pause, pause_deadline=pause_deadline)
    _replay_events(decoder, windows, emit, max_preview_lag_ms)


def _replay_events(decoder, windows, emit, max_preview_lag_ms):
    audio = decoder.audio
    identity = 1
    revision = 0
    previous = ""
    skipped = []
    stale = []
    origin = time.monotonic()
    for start, end, final in windows:
        time.sleep(max(0, origin + end / RATE - time.monotonic()))
        # Only skip stale provisional work. Every endpoint still owns all PCM
        # since the previous endpoint, including skipped preview ranges.
        lag = time.monotonic() - origin - end / RATE
        if not final and max_preview_lag_ms is not None and lag * 1000 > max_preview_lag_ms:
            stale.append({"utterance_id": identity, "start_sample": start, "end_sample": end,
                          "lag_seconds": lag})
            continue
        try:
            text, attempted, accepted = decoder.decode(start, end, final, identity, previous)
        except IncompleteGeneration:
            if final:
                raise
            skipped.append({"utterance_id": identity, "start_sample": start, "end_sample": end})
            print(f"Retaining previous text after incomplete prefix {start}:{end}", file=sys.stderr)
            continue
        if not final and text == previous:
            continue
        revision += 1
        event = dict(type="provisional", utterance_id=identity, revision=revision,
                     start=start / RATE, end=end / RATE, text=text, reviewed=False,
                     reason="endpoint" if final else "streaming",
                     received_samples=end, emitted_seconds=time.monotonic() - origin)
        if final and decoder.history_items.maxlen:
            event.update(history_accepted=accepted)
        if final and decoder.use_context:
            event.update(context_attempted=attempted, context_accepted=accepted)
        emit(event)
        previous = text
        if final:
            emit(dict(event, type="final", reason="prefix_final", revision=revision + 1,
                      emitted_seconds=time.monotonic() - origin))
            decoder.finish(start, end, text)
            identity += 1
            revision = 0
            previous = ""
    time.sleep(max(0, origin + len(audio) / RATE - time.monotonic()))
    emit(dict(type="run_end", received_samples=len(audio), elapsed_seconds=time.monotonic() - origin,
              peak_review_samples=0, pending_review_samples=0, skipped_prefixes=skipped,
              stale_previews=stale, continuations=decoder.continuations, history_exhausted=decoder.exhausted))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--language", choices=("Chinese", "auto"), default="auto")
    parser.add_argument("--final-language", choices=("inherit", "Chinese", "auto"), default="inherit")
    parser.add_argument("--first-frames", type=int, choices=range(4, 13), default=6)
    parser.add_argument("--second-frames", type=int, choices=range(3, 7), default=6)
    parser.add_argument("--max-preview-lag-ms", type=int, choices=(80, 160, 240, 320))
    parser.add_argument("--pause-deadline", action="store_true")
    parser.add_argument("--soft-limit", action="store_true")
    parser.add_argument("--preview-rollback", type=int, choices=(0, 5, 10))
    contexts = parser.add_mutually_exclusive_group()
    contexts.add_argument("--use-context", action="store_true")
    contexts.add_argument("--history", type=int, choices=(1, 3), default=0)
    parser.add_argument("--history-tokens", type=int, choices=(32, 64, 320), default=320)
    parser.add_argument("--history-preview", action="store_true")
    parser.add_argument("--relative-pause", action="store_true")
    parser.add_argument("--adaptive", action="store_true")
    parser.add_argument("--quiet-frames", type=int, choices=range(3, 10), default=8)
    parser.add_argument("--max-seconds", type=float, choices=(1.28, 1.6, 1.8, 2, 3, 4, 6, 8, 10), default=10)
    args = parser.parse_args()
    if args.preview_rollback is not None and args.language != "Chinese":
        parser.error("Use --language Chinese for continuation previews")
    with (args.model_dir / "model.safetensors").open("rb") as weights:
        digest = hashlib.file_digest(weights, "sha256").hexdigest()
        model_id = next((m for m in (Q8_ID, LARGE_ID) if m.endswith("#" + digest)), None)
        if model_id is None:
            parser.error("Expected verified 8-bit model")
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import mlx.core as mx
    from mlx_audio.stt.utils import load_audio, load_model
    model = load_model(str(args.model_dir.resolve()))
    mx.eval(model.parameters())
    audio = load_audio(str(args.audio), sr=RATE)
    mx.eval(audio)
    replay(model, audio, mx.eval, lambda event: print(json.dumps(event, ensure_ascii=False), flush=True),
           model_id=model_id, language=None if args.language == "auto" else args.language,
           first_frames=args.first_frames, second_frames=args.second_frames,
           final_language=args.final_language, max_preview_lag_ms=args.max_preview_lag_ms,
           adaptive=args.adaptive, quiet_frames=args.quiet_frames, max_seconds=args.max_seconds,
           soft_limit=args.soft_limit, relative_pause=args.relative_pause, use_context=args.use_context,
           preview_rollback=args.preview_rollback, history=args.history, history_preview=args.history_preview,
           history_tokens=args.history_tokens, pause_deadline=args.pause_deadline)


if __name__ == "__main__":
    main()
