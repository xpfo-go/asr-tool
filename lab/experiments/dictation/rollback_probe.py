"""Research-only MLX continuation experiment inspired by QwenLM/Qwen3-ASR."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import time

from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID, IncompleteGeneration


def retained(tokenizer, previous, rollback):
    if rollback < 1:
        raise ValueError("Expected positive rollback")
    ids = tokenizer.encode(previous, add_special_tokens=False)
    for count in range(len(ids) - rollback, 0, -1):
        prefix = tokenizer.decode(ids[:count])
        if "\ufffd" not in prefix and previous.startswith(prefix):
            return prefix
    return ""


def continuation(model, audio, prefix, mx, *, max_tokens=320, language="Chinese"):
    """Use a per-call prompt wrapper, leaving MLX model weights and methods untouched."""
    from mlx_audio.lm.generate import generate_step
    features, mask, n = model._preprocess_audio(audio)
    if language not in (None, "Chinese", "English"):
        raise ValueError("Unsupported continuation language")
    ids = model._build_prompt(n, language)
    if prefix:
        extra = model._tokenizer.encode(prefix, add_special_tokens=False)
        ids = mx.concatenate([ids, mx.array([extra], dtype=ids.dtype)], axis=1)
    encoded = model.get_audio_features(features, mask)
    embeds = model._build_inputs_embeds(ids, encoded)
    mx.eval(embeds)
    stop = model._eos_token_ids()
    generated = []
    for token, _ in generate_step(prompt=ids[0], input_embeddings=embeds[0], model=model, max_tokens=max_tokens):
        if int(token) in stop:
            break
        generated.append(int(token))
    else:
        raise IncompleteGeneration("Incomplete continuation")
    tail = model._tokenizer.decode(generated, skip_special_tokens=True)
    if "\ufffd" in tail or "<asr_text>" in tail or "<|" in tail:
        raise ValueError("Invalid generated text")
    return prefix + tail, len(generated)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--reset", type=int, choices=(10, 30), default=10)
    parser.add_argument("--warmup", type=int, choices=(2, 4), default=2)
    parser.add_argument("--refresh-final", action="store_true")
    args = parser.parse_args()
    with (args.model/"model.safetensors").open("rb") as stream:
        if not LARGE_ID.endswith("#" + hashlib.file_digest(stream, "sha256").hexdigest()):
            parser.error("Expected Qwen3-ASR 1.7B 8-bit")
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import mlx.core as mx
    from mlx_audio.stt.utils import load_audio, load_model
    model = load_model(str(args.model.resolve()))._model
    mx.eval(model.parameters())
    for path in sorted(args.folder.glob("ali-*-full-dev.wav")):
        audio = load_audio(str(path), sr=16000)
        mx.eval(audio)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        for start in range(0, len(audio), args.reset*16000):
            states = {5: ""} if args.refresh_final else {0: "", 5: "", 10: ""}
            for step in range(1, args.reset//2 + 1):
                end = min(start + step*32000, len(audio))
                cache = {}
                for k, previous in states.items():
                    prefix = retained(model._tokenizer, previous, k) if k and step > args.warmup else ""
                    if args.refresh_final and (end == len(audio) or step == args.reset//2):
                        prefix = ""
                    reused = prefix in cache
                    if not reused:
                        tick = time.monotonic()
                        text, tokens = continuation(model, audio[start:end], prefix, mx)
                        cache[prefix] = (text, tokens, time.monotonic()-tick)
                    text, tokens, elapsed = cache[prefix]
                    print(json.dumps(dict(id=path.stem, sha256=digest, model=LARGE_ID, start=start,
                                          end=end, warmup=args.warmup, reset=args.reset, rollback=k,
                                          refresh_final=args.refresh_final, text=text, prefix=prefix, reused=reused,
                                          elapsed=elapsed, tokens=tokens), ensure_ascii=False), flush=True)
                    states[k] = text
                if end == len(audio):
                    break
            mx.clear_cache()


if __name__ == "__main__":
    main()
