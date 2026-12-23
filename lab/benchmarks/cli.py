"""Reproducible, sequential development benchmarks for asr-tool."""

import argparse
from dataclasses import asdict, replace
from datetime import datetime
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tomllib

from lab.benchmarks.plan import MODELS, SUITES, Variant, expand
from lab.datasets.catalog import DATASETS, offline, workspace

ROOT = Path(__file__).resolve().parents[2]
DEV = ROOT / "tools/dev"


def local(path):
    return Path(os.getenv("ASR_BENCH_CWD", ".")) / Path(path).expanduser()


def parser():
    cmd = argparse.ArgumentParser(prog="tools/dev bench", description=__doc__)
    sub = cmd.add_subparsers(dest="action", required=True)
    models = sub.add_parser("models", help="List model capabilities and pinned resources")
    models.add_argument("--json", action="store_true")
    sub.add_parser("suites", help="List public development suites")
    live = sub.add_parser("live", help="Compare paced or throughput streaming replays")
    live.add_argument("--models", default="zipformer,x-asr")
    live.add_argument("--suite", choices=["mixed", "mandarin"], default="mixed")
    live.add_argument("--case")
    live.add_argument("--offline", action="store_true")
    live.add_argument("--unpaced", action="store_true", help="Skip real-time pacing and disable latency metrics")
    live.add_argument("--restart", action="store_true", help="Restart streaming state at each endpoint")
    live.add_argument("--review", choices=["whisper", "none"], default="whisper",
                      help="Run with the Whisper reviewer or deliver the streaming draft directly")
    live.add_argument("--sentence-endpoints", action="store_true",
                      help="Also finalize on sentence punctuation in direct continuous X-ASR")
    live.add_argument("--endpoint-ms", type=int, choices=[800, 1600], default=1600,
                      help="Trailing silence after speech for the native endpoint rule")
    report = sub.add_parser("report", help="Compare saved model run directories without inference")
    report.add_argument("directories", nargs="+", type=local)
    for name in ("run", "compare", "regression"):
        p = sub.add_parser(name, help={"run": "Run a model, file pipeline or TOML matrix",
                                       "compare": "Pair models on the same inputs",
                                       "regression": "Compare the current file pipeline to a local release"}[name])
        p.add_argument("--suite", choices=sorted(SUITES))
        p.add_argument("--repeat", type=int)
        p.add_argument("--case", help="Single development case ID within the suite")
        p.add_argument("--offline", action="store_true", help="Use cached dependencies, recordings and weights")
        p.add_argument("--dry-run", action="store_true",
            help="Print the validated plan without building or loading models")
        if name == "regression":
            p.add_argument("--baseline", required=True, help="Local version under build/releases, e.g. v3.0.0")
            p.add_argument("--pipeline", choices=["transcription", "meeting"], default="transcription")
            continue
        p.add_argument("--quality-only", action="store_true",
            help="Omit speed comparisons, tolerate brief macOS warnings")
        p.add_argument("--resume", type=local, help="Continue an interrupted model benchmark directory")
        p.add_argument("--warm-runs", type=int, help="Additional same-process decodes per recording")
        p.add_argument("--word-timestamps", action="store_true", help="Include optional word timestamps")
        p.add_argument("--adapter", nargs=3, action="append", metavar=("NAME", "EXECUTABLE", "WEIGHTS"),
                       default=[], help="Register a trusted local ASR executable for this run")
        if name == "compare":
            p.add_argument("--models", required=True, help="Comma-separated names, baseline first")
        else:
            group = p.add_mutually_exclusive_group()
            group.add_argument("--model", help="Default: qwen-1.7b-q8")
            group.add_argument("--pipeline", choices=["transcription", "meeting"])
            group.add_argument("--experiment", type=local, help="TOML experiment matrix")
        p.add_argument("--devices", help="Run Whisper or Transformers on comma-separated devices, e.g. cpu,cuda")
        p.add_argument("--window-seconds", type=int)
        p.add_argument("--language", choices=["zh", "en", "auto"])
    return cmd


def plan(args):
    adapters = {}
    for name, program, weights in getattr(args, "adapter", []):
        if name in adapters:
            raise ValueError("Duplicate adapter")
        adapters[name] = (local(program).absolute(), local(weights).absolute())
    if getattr(args, "experiment", None):
        if args.word_timestamps or any(value is not None for value in (
            args.suite, args.repeat, args.case, args.language, args.window_seconds, args.warm_runs, args.devices)):
            raise ValueError("Configure suite, repeat and parameters in the experiment file")
        spec = tomllib.loads(args.experiment.read_text())
    else:
        pipeline = getattr(args, "pipeline", None)
        default = "meeting" if pipeline == "meeting" else "office" if pipeline else "smoke"
        spec = dict(suite=args.suite or default, repeat=1 if args.repeat is None else args.repeat,
                    parameters={k: [v] for k, v in vars(args).items()
                                if k in ("window_seconds", "language") and v is not None})
        if getattr(args, "devices", None) is not None:
            spec["parameters"]["devices"] = args.devices.split(",")
        if getattr(args, "warm_runs", None) is not None:
            spec["warm_runs"] = args.warm_runs
        if getattr(args, "word_timestamps", False):
            spec["word_timestamps"] = True
        if args.case:
            spec["case"] = args.case
        if pipeline:
            spec["pipeline"] = pipeline
        elif args.action == "compare":
            spec["models"] = args.models.split(",")
            if len(spec["models"]) < 2 and not args.devices:
                raise ValueError("compare requires two or more models")
        elif args.model:
            spec["models"] = [args.model]
    variants = expand(spec, adapters)
    if args.action == "compare" and len(variants) < 2:
        raise ValueError("compare requires two or more variants")
    if getattr(args, "quality_only", False):
        if variants[0].pipeline or any(v.warm_runs for v in variants):
            raise ValueError("Quality-only runs require raw models without warm timings")
        spec["quality_only"] = True
    if getattr(args, "resume", None) and variants[0].pipeline:
        raise ValueError("Resume is only supported for raw model runs")
    if args.action == "regression":
        if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", args.baseline):
            raise ValueError("Expected a version such as v3.0.0")
        variants.insert(0, Variant(args.baseline, pipeline=args.pipeline))
    if len({v.label for v in variants}) != len(variants):
        raise ValueError("Model names conflict with expanded experiment labels")
    if adapters.keys() - {v.name for v in variants}:
        raise ValueError("Select each registered adapter using --model or --models")
    return spec, variants, adapters


def output_directory():
    root = workspace() / "reports" / datetime.now().strftime("bench-%Y%m%d-%H%M%S-%f")
    root.mkdir(mode=0o700, parents=True)
    print(root, flush=True)
    return root


def archive(directories):
    from lab.reports.comparison import read_run, compare
    groups = {}
    for i, directory in enumerate(directories):
        manifest, rows = read_run(directory)
        scoring = (manifest["scoring_packages"], manifest["scoring_sources"])
        if i == 0:
            original = scoring
        if scoring != original:
            raise ValueError("Cannot compare different scoring versions")
        weights = sum(entry["bytes"] for name, entry in manifest.get("models", {}).items()
                      if name.endswith((".bin", ".onnx", ".gguf", ".safetensors")))
        groups[f"{i + 1}-{directory.name}"] = [[
            dict(row, model_weight_bytes=row.get("model_weight_bytes", weights)) for row in rows]]
    return {"archive": compare(groups)}


def setup(variants, adapters, output):
    from lab.benchmarks.backends import FilePipeline, prepare_models, resolve
    if any(v.pipeline or (v.name in MODELS and MODELS[v.name].mlx) for v in variants):
        if sys.platform != "darwin" or platform.machine() != "arm64":
            raise ValueError("These models require Apple Silicon. Use --model whisper-turbo on other platforms")
    releases = Path(os.getenv("ASR_RELEASE_HOME") or ROOT / "build/releases").expanduser().resolve()
    for v in variants:
        if v.pipeline and v.name != "current":
            launcher = releases / v.name / "asr-file"
            if not launcher.is_file():
                raise ValueError(f"Missing baseline {launcher}")
            subprocess.run(["shasum", "-a", "256", "--check", "--quiet", "SHA256SUMS"],
                           cwd=launcher.parent, check=True)
            if subprocess.check_output([launcher, "--version"], text=True).strip() != f"asr-tool {v.name[1:]}":
                raise ValueError("Baseline version mismatch")
    binary = None
    if os.getenv("ASR_BENCH_BINARY") and any(v.name not in adapters for v in variants):
        binary = local(os.environ["ASR_BENCH_BINARY"]).resolve(strict=True)
    elif any(v.name not in adapters for v in variants):
        with (output / "build.log").open("w") as log:
            subprocess.run([sys.executable, DEV, "build"], check=True, stdout=log, stderr=subprocess.STDOUT)
        build = Path(subprocess.check_output([sys.executable, DEV, "path"], text=True).strip())
        binary = build / ("Release/asr-tool.exe" if os.name == "nt" else "asr-tool")
    runners = {}
    for variant in variants:
        if variant.pipeline:
            executable = binary if variant.name == "current" else releases / variant.name / "asr-file"
            prepare_models(executable, variant.pipeline)
            runners[variant] = FilePipeline(variant, executable)
        else:
            runners[variant] = resolve(variant, binary, adapters)
    return runners, binary


def _plan_record(spec, variants):
    """Record the plan and host before any build or inference starts."""
    import psutil

    from lab.benchmarks import evaluate
    from lab.validation.provenance import sha256

    sources = (Path(__file__), Path(evaluate.__file__), ROOT / "lab/metrics/metrics.py",
               ROOT / "lab/reports/comparison.py", ROOT / "lab/benchmarks/file_delivery.py",
               ROOT / "lab/benchmarks/backends.py")
    cpu = platform.processor()
    if sys.platform == "darwin":
        cpu = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
    return dict(
        spec=spec, cpu=cpu, memory_bytes=psutil.virtual_memory().total,
        power_connected=getattr(psutil.sensors_battery(), "power_plugged", None),
        variants=[asdict(v) for v in variants],
        platform=platform.platform(), machine=platform.machine(), python=sys.version,
        offline=offline(), scoring={key: version(key) for key in ("jiwer", "meeteval", "pyannote.metrics")},
        sources={p.name: sha256(p) for p in sources},
        profiles={v.name: MODELS[v.name].capabilities() for v in variants if v.name in MODELS},
    )


def resource_identity(binary):
    """Ask the CLI which modelctl.py it actually launched, including multi-config builds."""
    from lab.validation.provenance import sha256

    paths = json.loads(subprocess.check_output([binary, "models", "path"]))
    if paths.get("resources"):
        root = Path(paths["resources"])
    else:
        # Compatibility with releases predating the resources field in models path.
        folder = binary.resolve().parent
        root = folder / "asr-resources"
        if sys.platform == "darwin" and folder.name == "MacOS":
            root = folder.parent / "Resources/asr-resources"
        elif not root.is_dir():
            root = folder.parent / "asr-resources"
    key = root / "resource.key"
    if not key.is_file() or not key.read_bytes().strip():
        raise ValueError("Missing runtime resource.key. Rebuild or re-extract the complete CLI package.")
    # A locally edited worker can differ even when the CMake-generated key is stale.
    return {p.relative_to(root).as_posix(): sha256(p) for p in root.rglob("*")
            if p.is_file() and (p == key or p.suffix in (".py", ".sh", ".json"))}


def _prepare_runners(spec, variants, adapters, output, resume):
    from lab.validation.provenance import sha256

    if os.getenv("ASR_QWEN_HOME") and any(v.pipeline for v in variants):
        raise ValueError("Unset ASR_QWEN_HOME for reproducible file delivery")
    plan_record = _plan_record(spec, variants)
    plan_path = output / "plan.json"
    if resume:
        previous = json.loads(plan_path.read_text())
        for key in ("spec", "variants", "sources", "scoring", "profiles", "machine", "cpu", "memory_bytes",
                    "platform", "python"):
            if previous[key] != json.loads(json.dumps(plan_record[key])):
                raise ValueError(f"Cannot resume with changed {key}")
    else:
        plan_path.write_text(json.dumps(plan_record, indent=2) + "\n")
    runners, binary = setup(variants, adapters, output)
    if binary:
        from lab.benchmarks.backends import Backend
        if any(v.name in MODELS and not MODELS[v.name].mlx for v in variants):
            hardware = json.loads(subprocess.check_output([binary, "hardware"], text=True))
            identity = [{k: d.get(k) for k in ("backend", "name", "gpu_index", "ready", "total_bytes")}
                        for d in hardware["devices"]]
            if resume and previous.get("devices") != identity:
                raise ValueError("Cannot resume with different inference devices")
            plan_record.update(devices=identity, hardware=hardware)
            available = {d["backend"] for d in identity if d["ready"]}
            inventories = {}
            for variant in variants:
                if (variant.name == "whisper-turbo" and variant.device not in (None, "auto")
                        and variant.device not in available):
                    raise ValueError(f"Unavailable Whisper device: {variant.device}")
                runner = runners[variant]
                if not isinstance(runner, Backend) or variant.name not in MODELS or runner.python:
                    continue
                runtimes = None
                if runner.portable:
                    if variant.device not in inventories:
                        env = dict(runner.environment(), ASR_BENCH_INVENTORY="1")
                        plan = json.loads(subprocess.check_output([binary, "models", "plan", "portable"], env=env))
                        if not plan.get("runtimes"):
                            raise ValueError("Missing Transformers runtime inventory. Rebuild the benchmark CLI.")
                        inventories[variant.device] = plan["runtimes"]
                    runtimes = inventories[variant.device]
                runners[variant] = replace(runner, devices=tuple(identity), runtimes=runtimes)
            plan_record["runtimes"] = inventories
            if resume and previous.get("runtimes") != inventories:
                raise ValueError("Cannot resume with changed Transformers runtime or visible devices")
        plan_record["version"] = subprocess.check_output([binary, "--version"], text=True).strip()
        plan_record["runners"] = {v.label: sha256(runner.binary) for v, runner in runners.items()}
        if os.name == "nt":
            plan_record["libraries"] = {p.name: sha256(p) for p in binary.parent.glob("*.dll")}
            if resume and previous.get("libraries") != plan_record["libraries"]:
                raise ValueError("Cannot resume with changed runtime libraries")
        plan_record["resources"] = resource_identity(binary)
        if resume and previous.get("resources") != plan_record["resources"]:
            raise ValueError("Cannot resume with changed or unverified runtime resources (resource.key or scripts)")
        if resume and previous.get("runners") != plan_record["runners"]:
            raise ValueError("Cannot resume with different executables")
        if not resume:
            plan_path.write_text(json.dumps(plan_record, indent=2) + "\n")
    return runners


def execute(spec, variants, adapters, output, *, resume=False):
    from lab.benchmarks import evaluate
    from lab.reports.comparison import compare

    runners = _prepare_runners(spec, variants, adapters, output, resume)
    comparisons = {}
    for dataset in SUITES[spec["suite"]]:
        selection = DATASETS[dataset]
        # Drop parquet tables and decoded sample buffers before starting the model.
        with (output / f"{dataset}.log").open("w") as log:
            subprocess.run([sys.executable, "-B", "-m", "lab.benchmarks.evaluate", "prepare",
                            "--corpus", selection["corpus"], *([] if offline() else ["--download"])],
                           env=dict(os.environ, ASR_LAB_HOME=str(evaluate.CACHE)), cwd=ROOT, stdout=log, check=True)
        pattern = spec.get("case", selection["cases"])
        groups = {v.label: [] for v in variants}
        for i in range(spec.get("repeat", 1)):
            # Rotate the first model across repetitions to reduce order effects.
            offset = i % len(variants)
            for variant in variants[offset:] + variants[:offset]:
                target = output / f"{dataset}-{variant.label}-{i + 1}"
                print(target.name, flush=True)
                runner = runners[variant]
                rows = runner.run(pattern, target) if variant.pipeline else runner.run(
                    pattern, target, resume=resume, quality_only=spec.get("quality_only", False))
                groups[variant.label].append(rows)
        comparisons[dataset] = compare(groups)
    return comparisons


def main():
    # Benchmark only local execution, even in a shell configured for remote clients.
    os.environ.pop("ASR_SERVER", None)
    cmd = parser()
    args = cmd.parse_args()
    if args.action == "models":
        if args.json:
            print(json.dumps({name: m.capabilities() for name, m in MODELS.items()}, indent=2))
            return
        for name, model in MODELS.items():
            info = model.capabilities()
            print(name, info["runtime"], f"{info['weights_bytes']/1e9:.2f} GB",
                  f"{model.windows[0]}s zh" if model.windows else "native auto", model.timing)
        return
    if args.action == "suites":
        for name, datasets in sorted(SUITES.items()):
            print(name, ", ".join(datasets))
        return
    if getattr(args, "offline", False):
        os.environ.update(ASR_OFFLINE="1", UV_OFFLINE="1", ASR_OFFLINE_BUILD="1")
    if args.action == "live":
        from lab.benchmarks.streaming import run
        run(args, output_directory())
        return
    if args.action == "report":
        result = archive(args.directories)
        output = output_directory()
    else:
        spec, variants, adapters = plan(args)
        if args.dry_run:
            print(json.dumps(dict(datasets=SUITES[spec["suite"]], case=spec.get("case"),
                                  variants=[asdict(v) for v in variants],
                                  quality_only=spec.get("quality_only", False),
                                  repeat=spec.get("repeat", 1)), indent=2))
            return
        resume = getattr(args, "resume", None)
        output = resume.resolve(strict=True) if resume else output_directory()
        if resume and (output.parent != (workspace() / "reports").resolve() or not output.name.startswith("bench-")):
            raise ValueError("Expected a bench-* directory in the active reports folder")
        result = execute(spec, variants, adapters, output, resume=bool(resume))
    from lab.reports.comparison import save
    save(output, result)
    print((output / "comparison.md").read_text())
    print(output / "comparison.json")
    if args.action == "regression":
        from lab.reports.comparison import regressions
        failures = regressions(result)
        if failures:
            print("Quality regressions:", failures, file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, OSError, MemoryError, subprocess.SubprocessError) as error:
        sys.exit(f"Benchmark stopped: {error}")
