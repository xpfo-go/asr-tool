"""Compare three offline decoders on exactly the same AliMeeting development PCM."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import time

from lab.experiments.meetings.boundary_probe import RATE, digest, read_pcm
from lab.benchmarks.candidates import validate_firered_aed_log, validate_text
from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID, Q8_ID, validate_generation

MODELS = {"fr": "sherpa-onnx-fire-red-asr2-zh_en-int8-2026-02-26", "small": Q8_ID, "large": LARGE_ID}
FIRERED_FILES = {
    "encoder.int8.onnx": "54048d66b6e8f3c80ea7ce95efe794587b0fd81d7271651d0decd3803852ae82",
    "decoder.int8.onnx": "b840ce7196ae4a14d05ae84bbf56082b6b61ccec5610fda907dddbcea37354ff",
    "tokens.txt": "1bc613de2112d257e61a349c3e72d1b1a9cf19c33d3ca954197ad2171e5ea07b",
}


def intervals(samples, split=()):
    """Use at most ten seconds per window. Bisect failed windows for all models."""
    count = (samples + RATE*10 - 1) // (RATE*10)
    if samples <= 0 or any(not 0 <= i < count for i in split):
        raise ValueError("Invalid sample count or split index")
    for i in range(count):
        a, b = i*samples//count, (i+1)*samples//count
        if i in split:
            mid = (a+b)//2
            if mid == a:
                raise ValueError("Cannot split a single sample")
            yield a, mid
            a = mid
        yield a, b


def settings(mode):
    return dict(max_token_per_second=8) if mode == "fr" else dict(language="Chinese", max_tokens=320)


def decoder(mode, folder):
    if mode == "fr":
        import sherpa_onnx as sh
        if sh.__version__ != "1.13.8" or any(digest(folder/k) != v for k, v in FIRERED_FILES.items()):
            raise ValueError("Unverified FireRed installation")
        model = sh.OfflineRecognizer.from_fire_red_asr(
            encoder=str(folder/"encoder.int8.onnx"), decoder=str(folder/"decoder.int8.onnx"),
            tokens=str(folder/"tokens.txt"), num_threads=4, debug=True)

        def run(pcm):
            stream = model.create_stream()
            stream.set_option("max_token_per_second", "8")
            stream.accept_waveform(RATE, pcm)
            model.decode_stream(stream)
            return dict(text=stream.result.text, tokens=stream.result.tokens)
    else:
        if not MODELS[mode].endswith("#" + digest(folder/"model.safetensors")):
            raise ValueError("Unverified 8-bit weights")
        os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
        import mlx.core as mx
        from mlx_audio.stt.utils import load_model
        model = load_model(str(folder.resolve()))
        mx.eval(model.parameters())

        def run(pcm):
            r = model.generate(mx.array(pcm), temperature=0., verbose=False, **settings(mode))
            validate_generation(r, 320)
            return dict(text=r.text, generation_tokens=r.generation_tokens)
    return run


def check(raw, key, mode, pcm, split, log):
    if raw["id"] != key or raw["model"] != MODELS[mode] or raw["settings"] != settings(mode):
        raise ValueError("Wrong input, decoder or settings")
    if mode == "fr":
        validate_firered_aed_log(log, raw)
    for w, (a, b) in zip(raw["windows"], intervals(len(pcm), split), strict=True):
        if (w["start"], w["end"], w["samples"]) != (a/RATE, b/RATE, b-a):
            raise ValueError("Window coverage mismatch")
        if hashlib.sha256(pcm[a:b].tobytes()).hexdigest() != w["pcm"]:
            raise ValueError("Wrong PCM")
        if mode != "fr" and not 0 <= w["result"]["generation_tokens"] < 320:
            raise ValueError("Unverified completion")
        validate_text(w["result"]["text"])


def score(audio, output, splits, log):
    from lab.benchmarks.continuous_replay import KEYS, OTHER_KEYS, verified_input
    from lab.metrics.metrics import error_counts
    from lab.experiments.meetings.overlap_errors import diagnose
    from lab.experiments.meetings.segment_oracle import compare
    for key in KEYS + OTHER_KEYS:
        ref, _, pcm, _ = verified_input(audio, key)
        streams = {}
        row = dict(id=key)
        for mode in MODELS:
            path = output / f"{key}-{mode}.json"
            raw = json.loads(path.read_text())
            check(raw, key, mode, pcm, splits.get(key, ()), log)
            streams[mode] = [w["result"]["text"] for w in raw["windows"]]
            text = " ".join(streams[mode])
            row[mode] = dict(**error_counts(ref["text"], text, True), output_sha256=digest(path),
                             overlap=diagnose(ref, text)["groups"], windows=len(streams[mode]),
                             seconds=sum(w["decode_seconds"] for w in raw["windows"]))
        row["qwen_pair"] = compare(ref["text"], streams["small"], streams["large"])
        yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=(*MODELS, "score"))
    parser.add_argument("audio", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--fr-log", type=Path, action="append")
    parser.add_argument("--split", nargs=2, metavar=("STEM", "ZERO_BASED_INDEX"), action="append", default=[])
    args = parser.parse_args()
    splits = {}
    for key, index in args.split:
        splits.setdefault(key, set()).add(int(index))
    paths = sorted(args.audio.glob("ali-*-full-dev.wav"))
    if not paths or set(splits) - {p.stem for p in paths}:
        parser.error("Missing development inputs")
    if args.mode == "score":
        if not args.fr_log:
            parser.error("Provide FireRed debug output in --fr-log")
        log = "\n".join(p.read_text() for p in args.fr_log)
        print(json.dumps(list(score(args.audio, args.output, splits, log)), indent=2))
        return
    if not args.model_dir:
        parser.error("Provide --model-dir")
    run = decoder(args.mode, args.model_dir)
    args.output.mkdir(exist_ok=True)
    for path in paths:
        pcm = read_pcm(path)
        windows = []
        for a, b in intervals(len(pcm), splits.get(path.stem, ())):
            x = pcm[a:b]
            start = time.perf_counter()
            result = run(x)
            elapsed = time.perf_counter()-start
            windows.append(dict(start=a/RATE, end=b/RATE, samples=b-a, result=result,
                                pcm=hashlib.sha256(x.tobytes()).hexdigest(), decode_seconds=elapsed))
        with (args.output / f"{path.stem}-{args.mode}.json").open("x") as f:
            json.dump(dict(id=path.stem, model=MODELS[args.mode], settings=settings(args.mode),
                           windows=windows), f, ensure_ascii=False)


if __name__ == "__main__":
    main()
