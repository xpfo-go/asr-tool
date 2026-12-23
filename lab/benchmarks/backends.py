"""Bridge the shared model cache and local ASR executables to the measured runner."""

from argparse import Namespace
from dataclasses import asdict, dataclass
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from lab.benchmarks import evaluate
from lab.benchmarks.candidates import validate_text
from lab.benchmarks.plan import LANGUAGES, MODELS, Variant
from lab.metrics.metrics import execution_identity
from lab.validation.provenance import sha256

ROOT = Path(__file__).resolve().parents[2]


def prepare_models(binary, profile):
    subprocess.run([binary, "models", "ensure", profile], check=True)
    return Path(json.loads(subprocess.check_output([binary, "models", "path"]))["view"])


@dataclass(frozen=True)
class Backend:
    variant: Variant
    binary: Path
    directory: Path
    candidate: str
    python: Path | None = None
    devices: tuple = ()
    runtimes: dict | None = None

    @property
    def portable(self):
        return self.candidate in ("qwen-0.6b", "qwen-1.7b")

    def environment(self):
        if not self.portable:
            return None
        return dict(os.environ, ASR_QWEN_SIZE=self.variant.name.split("-")[1],
                    ASR_QWEN_DEVICE=self.variant.device, ASR_QWEN_RUNTIME="transformers",
                    ASR_OFFLINE="1", HF_HUB_OFFLINE="1")

    def weight_bytes(self, files):
        # The native view may also contain unrelated streaming or speaker models.
        if self.variant.name in MODELS:
            return MODELS[self.variant.name].capabilities()["weights_bytes"]
        return sum(entry["bytes"] for name, entry in files.items()
                   if name.endswith((".bin", ".onnx", ".gguf", ".safetensors")))

    def identity(self):
        info = {"name": self.variant.name, "variant": asdict(self.variant), "bridge_sha256": sha256(Path(__file__))}
        if self.devices:
            info["devices"] = list(self.devices)
        if self.runtimes:
            info["runtimes"] = self.runtimes
        if self.python:
            info["interpreter_sha256"] = sha256(self.python)
            info["runtime"] = json.loads(subprocess.check_output([
                self.python, "-I", "-B", "-c",
                "import json,sys,importlib.metadata as m; "
                "print(json.dumps([sys.version,m.version('mlx'),m.version('mlx-audio')]))"
            ]))
        return info

    def execution(self, settings):
        """Keep observed placement separate from routing policy and live memory counters."""
        actual = settings.get("selected_backend")
        engine = settings.get("engine") or ("mlx" if self.python else self.candidate)
        result = execution_identity(settings)
        result.update(engine=engine, requested=self.variant.device or result["requested"])
        if self.portable:
            runtime = self.runtimes[actual]
            if (runtime["torch"] != settings["torch_version"] or
                    runtime["transformers"] != settings["transformers_version"]):
                raise ValueError("Transformers runtime changed during evaluation")
            if actual == "cuda":
                gpu = dict(index=settings["gpu_index"], name=settings["gpu"],
                           total_bytes=settings["gpu_total_bytes"], uuid=settings["gpu_uuid"])
                if gpu not in runtime["devices"] or runtime["cuda"] != settings["cuda_runtime"]:
                    raise ValueError("CUDA device or runtime changed during evaluation")
                return result
        if self.devices and actual:
            match = next((d for d in self.devices if d["backend"] == actual and
                          (actual == "cpu" or d["gpu_index"] == settings.get("gpu_index"))), None)
            if not match:
                raise ValueError("Inference device absent from hardware inventory")
            result.update(name=match["name"], total_bytes=match["total_bytes"])
        return result

    def command(self, command):
        if self.portable:
            return [command[0], command[1], "--qwen", "-l", self.variant.language,
                    "-o", command[command.index("-o") + 1]]
        if self.variant.device:
            return [*command, "--whisper-device", self.variant.device]
        if not self.python:
            return command
        if self.candidate == "standard":
            command += ["--language", self.variant.language]
            if self.variant.words:
                command.append("--word-timestamps")
        return [str(self.python), "-I", "-B", *command, "--warm-runs", str(self.variant.warm_runs)]

    def validate_device_log(self, settings, log):
        # The VAD has its own CPU backend. Only inspect the final ASR model load.
        selected = settings["selected_backend"]
        marker = "whisper_init_with_params_no_state: use gpu"
        _, found, load = log.rpartition(marker)
        if not found or "whisper_backend_init_gpu: failed to initialize" in load:
            raise ValueError("Whisper device initialization not verified")
        if selected == "cpu":
            if "whisper_backend_init_gpu: no GPU found" not in load or "Core ML model loaded" in load:
                raise ValueError("Expected CPU-only Whisper execution")
        else:
            backend = "CUDA" if selected == "cuda" else "Metal"
            if f"whisper_backend_init_gpu: using {backend}" not in load:
                raise ValueError("Unexpected Whisper accelerator")

    def validate(self, raw):
        if self.portable:
            settings = raw["decoding_settings"]
            selected = settings.get("selected_backend")
            if (settings != raw["settings"] or settings.get("engine") != "qwen-transformers"
                    or selected not in ("cpu", "cuda") or self.variant.device not in ("auto", selected)
                    or settings.get("requested_backend") != self.variant.device
                    or settings.get("model_device") != ("cpu" if selected == "cpu" else f"cuda:{settings.get('gpu_index')}")
                    or settings.get("language") != LANGUAGES[self.variant.language]
                    or settings.get("window_seconds") != 60 or settings.get("temperature") != 0
                    or settings.get("window_policy") != "fixed_nonoverlapping"):
                raise ValueError("Unexpected Transformers engine, device or decoding settings")
            return
        if self.candidate == "whisper":
            settings = raw["decoding_settings"]
            selected = settings.get("selected_backend")
            if (settings.get("engine") != "whisper.cpp" or selected not in ("cpu", "cuda", "metal") or
                    self.variant.device not in (None, "auto", selected)):
                raise ValueError("Unexpected Whisper engine or device")
        if self.python:
            settings = raw["decoding_settings"] if self.candidate == "standard" else raw["settings"]
            warm = settings.get("warm_seconds", [])
            if len(warm) != self.variant.warm_runs or any(not math.isfinite(t) or t <= 0 for t in warm):
                raise ValueError("Invalid warm replay count or timings")
            if self.candidate == "standard" and (
                    settings["language"] != self.variant.language or settings["window_seconds"] != self.variant.window
                    or settings["word_timestamps"] != self.variant.words or settings["transcript_mode"] != "verbatim"):
                raise ValueError("Unexpected raw decoder settings")
        if self.python and self.candidate != "standard":
            if (settings["window_seconds"] != self.variant.window or
                    settings["window_policy"] != "fixed_nonoverlapping" or settings["temperature"] != 0):
                raise ValueError("Actual window or sampling settings differ from the experiment")
        if self.candidate == "standard":
            if raw["model"] != self.variant.name or not isinstance(raw["decoding_settings"], dict):
                raise ValueError("Adapter model identity or settings mismatch")
            validate_text(raw["text"])
            if not isinstance(raw["language"], str) or not isinstance(raw["segments"], list):
                raise ValueError("Invalid adapter result")
            for segment in raw["segments"]:
                validate_text(segment["text"])
                if (not 0 <= segment["start"] < segment["end"] <= raw["duration"] + .02
                        or not math.isfinite(segment["end"]) or segment["speaker"] is not None):
                    raise ValueError("Expected timed ASR segments without speakers")

    def run(self, pattern, directory, *, resume=False, quality_only=False):
        qwen = self.candidate in evaluate.MLX_CANDIDATES
        return evaluate.run(Namespace(resume=resume, quality_only=quality_only,
            binary=self.binary, model_dir=self.directory, candidate=self.candidate, backend=self,
            report_root=directory.parent, label=directory.name, cases=pattern,
            no_speakers=True, prompt="", acceptance=False, quiet=True,
            mlx_language=LANGUAGES[self.variant.language] if qwen else "auto",
            window_seconds=self.variant.window if qwen else None,
            deny_network=sys.platform == "darwin"))


def resolve(variant, binary, adapters):
    if variant.name in adapters:
        executable, directory = adapters[variant.name]
        if not executable.is_file() or not os.access(executable, os.X_OK) or not directory.is_dir():
            raise ValueError(f"Missing adapter executable or model directory for {variant.name}")
        return Backend(variant, executable, directory, "standard")
    model = MODELS[variant.name]
    if model.family == "transformers":
        env = dict(os.environ, ASR_QWEN_SIZE=variant.name.split("-")[1],
                   ASR_QWEN_DEVICE=variant.device, ASR_QWEN_RUNTIME="transformers")
        subprocess.run([binary, "models", "download", "portable"], env=env, check=True)
    view = prepare_models(binary, model.profile)
    directory = view / model.folder
    if model.mlx:
        entry = {"qwen": "mlx_qwen_candidate.py", "cohere": "cohere_candidate.py"}[model.family]
        return Backend(variant, ROOT / "lab/experiments/recognition" / entry,
                       directory, model.candidate, directory.parent / "venv/bin/python")
    return Backend(variant, binary, directory, model.candidate)


@dataclass(frozen=True)
class FilePipeline:
    """Run the actual CLI task, including loading, alignment, storage and retrieval."""
    variant: Variant
    binary: Path

    def run(self, pattern, directory):
        from lab.benchmarks.file_delivery import measure_file_delivery
        from lab.validation.provenance import validate_case, memory_pressure_level
        meeting = self.variant.pipeline == "meeting"
        cases, refs, hashes = evaluate.checked_cases(pattern, "dev", not meeting)
        directory.mkdir()
        rows = []
        for case in cases:
            if memory_pressure_level() in (2, 4):
                raise MemoryError("macOS memory pressure elevated, stopping before file delivery")
            output = directory / case.name
            ref = case / "reference.json"
            validate_case(case, refs[case.name], hashes[case.name])
            delivery = measure_file_delivery(self.binary, case / "audio.wav", output,
                                             qwen_language="auto" if refs[case.name]["language"] == "en" else "zh",
                                             qwen_meeting=meeting)
            row = evaluate.score_delivery(ref, output)
            validate_case(case, refs[case.name], hashes[case.name])
            row.update(resources=dict(delivery["resources"], timing_consistent=delivery["timing_comparable"]),
                       elapsed_seconds=delivery["delivery_seconds"], model=delivery["model"],
                       decoding_settings=delivery["decoding_settings"], binary_sha256=delivery["binary_sha256"])
            row["row_sha256"] = evaluate.row_checksum(row)
            rows.append(row)
            (directory / "report.json").write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")
            evaluate.write_summary(directory, rows)
        return rows
