"""Reproducible, sequential development benchmarks for asr-tool."""

import argparse
from contextlib import redirect_stdout
from dataclasses import asdict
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
    sub.add_parser("models", help="List ready-to-configure model profiles")
    sub.add_parser("suites", help="List public development suites")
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
        p.add_argument("--dry-run", action="store_true", help="Print the validated plan without building or loading models")
        if name == "regression":
            p.add_argument("--baseline", required=True, help="Local version under build/releases, e.g. v3.0.0")
            p.add_argument("--pipeline", choices=["transcription", "meeting"], default="transcription")
            continue
        p.add_argument("--adapter", nargs=3, action="append", metavar=("NAME", "EXECUTABLE", "WEIGHTS"),
                       default=[], help="Register a trusted local ASR executable for this run")
        if name == "compare":
            p.add_argument("--models", required=True, help="Comma-separated names, baseline first")
        else:
            group = p.add_mutually_exclusive_group()
            group.add_argument("--model", help="Default: qwen-1.7b-q8")
            group.add_argument("--pipeline", choices=["transcription", "meeting"])
            group.add_argument("--experiment", type=local, help="TOML experiment matrix")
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
        if any(value is not None for value in (args.suite, args.repeat, args.case, args.language, args.window_seconds)):
            raise ValueError("Configure suite, repeat and parameters in the experiment file")
        spec = tomllib.loads(args.experiment.read_text())
    else:
        pipeline = getattr(args, "pipeline", None)
        default = "meeting" if pipeline == "meeting" else "office" if pipeline else "smoke"
        spec = dict(suite=args.suite or default, repeat=1 if args.repeat is None else args.repeat,
                    parameters={k: [v] for k, v in vars(args).items()
                                if k in ("window_seconds", "language") and v is not None})
        if args.case:
            spec["case"] = args.case
        if pipeline:
            spec["pipeline"] = pipeline
        elif args.action == "compare":
            spec["models"] = args.models.split(",")
            if len(spec["models"]) < 2:
                raise ValueError("compare requires two or more models")
        elif args.model:
            spec["models"] = [args.model]
    variants = expand(spec, adapters)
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
        groups[f"{i + 1}-{directory.name}"] = [[dict(row, model_weight_bytes=weights) for row in rows]]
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
    if any(v.name not in adapters for v in variants):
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


def execute(spec, variants, adapters, output):
    from lab.benchmarks import evaluate
    from lab.reports.comparison import compare
    from lab.validation.provenance import sha256
    if os.getenv("ASR_QWEN_HOME") and any(v.pipeline for v in variants):
        raise ValueError("Unset ASR_QWEN_HOME for reproducible file delivery")
    import psutil
    plan_record = dict(spec=spec, cpu=platform.processor(), memory_bytes=psutil.virtual_memory().total,
                       power_connected=getattr(psutil.sensors_battery(), "power_plugged", None),
                       variants=[asdict(v) for v in variants],
                       platform=platform.platform(), machine=platform.machine(), python=sys.version,
                       offline=offline(), scoring={key: version(key) for key in ("jiwer", "meeteval", "pyannote.metrics")},
                       sources={p.name: sha256(p) for p in [Path(__file__), Path(evaluate.__file__),
                                ROOT / "lab/metrics/metrics.py", ROOT / "lab/reports/comparison.py",
                                ROOT / "lab/benchmarks/file_delivery.py", ROOT / "lab/benchmarks/backends.py"]})
    if sys.platform == "darwin":
        plan_record["cpu"] = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
    (output / "plan.json").write_text(json.dumps(plan_record, indent=2) + "\n")
    runners, binary = setup(variants, adapters, output)
    if binary:
        plan_record["version"] = subprocess.check_output([binary, "--version"], text=True).strip()
        plan_record["runners"] = {v.label: sha256(runner.binary) for v, runner in runners.items()}
        (output / "plan.json").write_text(json.dumps(plan_record, indent=2) + "\n")
    comparisons = {}
    for dataset in SUITES[spec["suite"]]:
        selection = DATASETS[dataset]
        with (output / f"{dataset}.log").open("w") as log, redirect_stdout(log):
            evaluate.prepare(argparse.Namespace(corpus=selection["corpus"], download=not offline()))
        groups = {v.label: [] for v in variants}
        for i in range(spec.get("repeat", 1)):
            # Rotate the first model across repetitions to reduce order effects.
            offset = i % len(variants)
            for variant in variants[offset:] + variants[:offset]:
                target = output / f"{dataset}-{variant.label}-{i + 1}"
                print(target.name, flush=True)
                rows = runners[variant].run(spec.get("case", selection["cases"]), target)
                groups[variant.label].append(rows)
        comparisons[dataset] = compare(groups)
    return comparisons


def main():
    cmd = parser()
    args = cmd.parse_args()
    if args.action == "models":
        for name, model in MODELS.items():
            print(name, model.candidate, "60s zh" if model.mlx else "native auto")
        return
    if args.action == "suites":
        for name, datasets in sorted(SUITES.items()):
            print(name, ", ".join(datasets))
        return
    if getattr(args, "offline", False):
        os.environ.update(ASR_OFFLINE="1", UV_OFFLINE="1", ASR_OFFLINE_BUILD="1")
    if args.action == "report":
        result = archive(args.directories)
        output = output_directory()
    else:
        spec, variants, adapters = plan(args)
        if args.dry_run:
            print(json.dumps(dict(datasets=SUITES[spec["suite"]], case=spec.get("case"),
                                  variants=[asdict(v) for v in variants],
                                  repeat=spec.get("repeat", 1)), indent=2))
            return
        output = output_directory()
        result = execute(spec, variants, adapters, output)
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
