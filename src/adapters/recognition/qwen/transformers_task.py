"""Offline Qwen3-ASR worker using the official Transformers checkpoints."""

import argparse
from importlib.metadata import version
from contextlib import ExitStack
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "domains/transcripts"))
import qwen_mlx as pipeline
from draft_archive import attach_archive, fingerprint, present_on_video_clock


class TransformersRuntime:
    def __init__(self, args):
        import torch
        from transformers import Qwen3ASRProcessor, Qwen3ASRForConditionalGeneration

        started = time.monotonic()
        self.torch = torch
        torch.set_num_threads(max(1, min(args.threads, 8)))
        self.backend = args.device
        dtype = torch.float32
        if self.backend == "cuda":
            if not torch.cuda.is_available():
                raise RuntimeError("PyTorch cannot use CUDA. Check the driver or set ASR_QWEN_DEVICE=cpu.")
            free, index = max((torch.cuda.mem_get_info(i)[0], i) for i in range(torch.cuda.device_count()))
            if free < (6 if "1.7B" in args.model_id else 3) * 1024**3:
                raise RuntimeError("Insufficient free GPU memory")
            torch.cuda.set_device(index)
            dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
        self.processor = Qwen3ASRProcessor.from_pretrained(args.model_dir, local_files_only=True)
        model, info = Qwen3ASRForConditionalGeneration.from_pretrained(
            args.model_dir, dtype=dtype, local_files_only=True, output_loading_info=True)
        if any(info.values()):
            raise RuntimeError("Weights do not match the Qwen3-ASR architecture")
        self.model = model.eval().to(self.backend)
        if self.model.device.type != self.backend:
            raise RuntimeError(f"Expected {self.backend} model, got {self.model.device}")
        self.generations = 0
        self.load_seconds = time.monotonic() - started

    def diagnostics(self):
        info = dict(model_device=str(self.model.device), torch_version=str(self.torch.__version__),
                    transformers_version=version("transformers"), generation_calls=self.generations)
        if self.backend == "cuda":
            cuda = self.torch.cuda
            props = cuda.get_device_properties(self.model.device)
            info.update(cuda_runtime=self.torch.version.cuda, gpu=props.name, gpu_index=self.model.device.index,
                        gpu_total_bytes=props.total_memory, gpu_uuid=str(getattr(props, "uuid", "")),
                        peak_allocated_bytes=cuda.max_memory_allocated(self.model.device),
                        peak_reserved_bytes=cuda.max_memory_reserved(self.model.device))
        return info

    def generate(self, chunk, *, language, temperature, verbose, max_tokens):
        with self.torch.inference_mode():
            inputs = self.processor.apply_transcription_request(
                chunk, language=language, return_tensors="pt",
                processor_kwargs={"audio_kwargs": {"sampling_rate": pipeline.SAMPLE_RATE,
                                                   "padding": "longest", "truncation": False}})
            if inputs.input_features_mask.sum().item() < len(chunk) // 160:
                raise ValueError("Audio features were truncated")
            inputs = inputs.to(self.model.device, dtype=self.model.dtype)
            if any(value.device != self.model.device for value in inputs.values() if self.torch.is_tensor(value)):
                raise RuntimeError("Qwen input tensors and model are on different devices")
            ids = self.model.generate(**inputs, do_sample=False, max_new_tokens=max_tokens)
            if ids.device != self.model.device:
                raise RuntimeError("Qwen output tokens and model are on different devices")
            self.generations += 1
            generated = ids[0, inputs.input_ids.shape[1]:]
            raw = self.processor.decode(generated, skip_special_tokens=True)
            parsed = self.processor.parse_output(raw)
            tag = language or parsed["language"]
            return SimpleNamespace(text=parsed["transcription"], language=[tag] if tag else [],
                                   segments=[parsed], generation_tokens=len(generated))

    def decode(self, samples, window_seconds, max_tokens, **options):
        return pipeline.decode_windows(self, samples, pipeline.SAMPLE_RATE, window_seconds, max_tokens,
                                       lambda _: None, **options)


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("audio", type=Path)
    parser.add_argument("-m", dest="model_dir", type=Path, required=True)
    parser.add_argument("-o", dest="output", type=Path, required=True)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--language", choices=("zh", "en", "auto", "zh-en"), required=True)
    parser.add_argument("--device", choices=("cpu", "cuda"), required=True)
    parser.add_argument("--requested", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--threads", type=int, required=True)
    parser.set_defaults(format="json", align_model=None, window_seconds=60, max_tokens=pipeline.MAX_TOKENS,
                        pause_aware=False, longest_pause=False)
    return parser, parser.parse_args()


def run(resources, parser, args, progress):
    digest = fingerprint(args.audio)
    metadata, offset = pipeline._probe_recording(parser, args, progress)
    audio = pipeline._load_input(resources, parser, args, metadata, True, np.asarray)
    if audio is None:
        try:
            audio = resources.enter_context(pipeline.decoded_windows(args.audio, np.asarray, {}))
        except FileNotFoundError:
            parser.exit(7, "Missing ffmpeg\n")
        except (OSError, subprocess.CalledProcessError, ValueError):
            parser.exit(8, "Could not decode complete recording\n")
    duration = pipeline._validate_audio(parser, metadata, audio)
    bilingual = args.binary if args.language == "zh-en" else None
    identity = [args.model_id, args.device, args.language, fingerprint(Path(__file__))]
    args.language = {"zh": "Chinese", "en": "English"}.get(args.language, "auto")
    checkpoint = pipeline._open_checkpoint(args, digest, identity)
    runtime = pipeline.runtime_for((args.device, args.model_id), lambda: TransformersRuntime(args))
    runtime.generations = 0
    windows, checks, primary, elapsed = pipeline._decode_draft(
        runtime, args, audio, [], checkpoint, progress=progress, bilingual_worker=bilingual)
    result = pipeline._draft_output(args, runtime, windows, duration, args.model_id, elapsed)
    result["settings"].update(engine="qwen-transformers", backend="transformers", requested_backend=args.requested,
                              selection_reason=args.reason, dtype=str(runtime.model.dtype), **runtime.diagnostics())
    if checkpoint and checkpoint.reused:
        result["settings"]["resumed_windows"] = checkpoint.reused
    if bilingual:
        result["settings"]["language"] = "zh-en"
        result.update(primary_text=primary, language_checks=checks)
        if any("error" in check for check in checks):
            result["warnings"] = ["language_check_unavailable"]
    result["decoding_settings"] = result["settings"]
    attach_archive(result, args.audio, digest)
    if offset:
        present_on_video_clock(result, offset, metadata["streams"][0])
    pipeline._store_draft(parser, args, result, progress)


def main():
    parser, args = arguments()
    if os.name != "nt" and "ASR_INTERNAL_TASK_PARENT_PID" in os.environ:
        from qwen_task import watch_parent
        parent = int(os.environ["ASR_INTERNAL_TASK_PARENT_PID"])
        if os.getpgrp() != os.getpid() or os.getppid() != parent:
            return 130
        threading.Thread(target=watch_parent, args=(parent,), daemon=True).start()

    if os.environ.get("ASR_INTERNAL_RESIDENT"):
        from resident import relay
        return relay()

    def progress(phase, completed, total):
        tmp = args.output.with_name("progress.tmp")
        try:
            tmp.write_text(f"{phase} {completed} {total}\n")
            tmp.replace(tmp.with_name("progress"))
        except OSError:
            pass

    progress("preparing", 0, 1)
    with ExitStack() as resources:
        run(resources, parser, args, progress)
    return 0


if __name__ == "__main__":
    sys.exit(main())
