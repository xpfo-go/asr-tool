"""Prepare one use case and describe the same resources that transcription uses."""

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys


def chinese():
    language = next((os.environ[k] for k in ("ASR_UI_LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG")
                     if os.environ.get(k)), "en")
    return language.lower().startswith("zh")


def label(en, zh):
    return zh if chinese() else en


def show(report):
    hw = report.get("hardware", {})
    devices = [dev["name"] for dev in hw.get("devices", []) if dev["ready"]]
    if devices:
        summary = list(dict.fromkeys(devices))
        if hw.get("memory_bytes"):
            summary.append(f"{hw['memory_bytes'] / 2**30:.1f} GiB")
        print(" · ".join(summary))
    print(label("Profile", "用途"), " / ".join(report["profiles"]), report.get("device", ""))
    print("✓ Python", report["python"])
    for name, found in report["tools"].items():
        print("✓" if found else "×", name)
    for model, info in report["weights"].items():
        print("✓" if info["ready"] else "○", model, f"({info['total_bytes'] / 1e9:.2f} GB)")
    if report["mlx"] != "not_required":
        print("✓" if report["mlx"] == "ready" else "○", "MLX", report["mlx"])
    for volume in report["volumes"]:
        print(" / ".join(volume["caches"]))
        print(f"  {volume['free_bytes'] / 1e9:.2f} GB", label("free", "可用"))
    print(label("Weights to download", "待下载权重"), f"{report['missing_bytes'] / 1e9:.2f} GB")
    print(label("Ready", "已就绪") if report["ready"] else label("Setup required", "需要准备"))
    if report.get("runtime_ready") is False:
        print(label("Transformers runtime missing", "缺少 Transformers 运行环境"))
    for action in report["actions"]:
        print("→", action)


def blocked(report):
    return (bool(report["blockers"]) or not report["tools"]["ffmpeg"] or not report["tools"]["ffprobe"]
            or report["space_shortfall"] or report["mlx"] in ("unsupported", "broken")
            or (report["offline"] and report["needs_download"]))


def confirm_download(report):
    if report["ready"]:
        print(label("Models and runtime already available.", "模型和运行环境已就绪。"))
        return False
    if blocked(report) or not report["needs_download"]:
        show(report)
        return False
    names = ", ".join(info["source"].rsplit("/", 1)[-1] if "://" not in info["source"] else key
                      for key, info in report["weights"].items() if not info["ready"])
    if not names:
        names = label("Models cached", "模型已缓存")
    size = report["missing_bytes"] / 1e9
    print(label(f"{names} · {size:.2f} GB of model files to download",
                f"{names} · 还需下载 {size:.2f} GB 模型文件"))
    if report["mlx"] == "missing" or report.get("runtime_ready") is False:
        print(label("The Python runtime needs a separate download.", "还需要下载 Python 运行环境，大小另计。"))
    try:
        answer = input(label("Download now? [y/N] ", "现在下载吗？[y/N] "))
    except EOFError:
        answer = ""
    return answer.strip().lower() in {"y", "yes", "是"}


def profiles_for(binary, requested, apple):
    if requested and requested != ["transcribe"]:
        if requested == ["meeting"] and not apple:
            return ["native-meeting"], None
        return requested, None
    if apple:
        return ["transcription"], None
    plan = subprocess.run([binary, "models", "plan", "portable"], capture_output=True)
    if plan.returncode == 0:
        choice = json.loads(plan.stdout)
        if choice["runtime_ready"] or shutil.which("uv"):
            return [choice["model"]], choice
    return ["native-meeting"], None


def main(binary, argv, inspect, required):
    parser = argparse.ArgumentParser(prog="asr-tool " + argv[0])
    parser.add_argument("profiles", nargs="*", metavar="PROFILE",
                        help="transcribe (default), meeting, dictation, native or a model profile")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--json", action="store_true")
    modes.add_argument("--human", action="store_true")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="inspect without installing")
    parser.add_argument("--quality", choices=("auto", "fast", "accurate"), default="auto")
    if argv[0] == "setup":
        parser.add_argument("--ask", action="store_true", help="ask before downloading missing models")
    else:
        parser.set_defaults(ask=False)
    args = parser.parse_intermixed_args(argv[1:])
    if args.ask and (args.json or args.dry_run):
        parser.error("--ask requires setup without --json or --dry-run")
    setup = argv[0] == "setup"
    if args.offline:
        os.environ["ASR_OFFLINE"] = "1"
    apple = sys.platform == "darwin" and platform.machine() == "arm64"
    human = args.human or (not args.json and (setup or sys.stdout.isatty()))
    hardware = json.loads(subprocess.check_output([binary, "hardware"], stderr=subprocess.DEVNULL))
    if not args.profiles or args.profiles == ["transcribe"]:
        apple = apple and os.environ.get("ASR_QWEN_RUNTIME") != "transformers"
        if apple and (args.quality == "fast" or
                      (args.quality == "auto" and hardware.get("memory_pressure") == "critical")):
            args.profiles = ["live-qwen"]
        elif args.quality == "fast":
            os.environ["ASR_QWEN_SIZE"] = "0.6b"
    os.environ["ASR_INTERNAL_QUALITY"] = args.quality
    profiles, choice = profiles_for(binary, args.profiles, apple)
    try:
        keys = required(profiles)
    except ValueError as exc:
        if human:
            parser.error(str(exc))
        print(json.dumps(dict(ready=False, error="unknown_profile", message=str(exc))))
        return 2

    def check():
        report = inspect(profiles, keys, doctor=True)
        report.update(hardware=hardware, python=platform.python_version())
        if choice:
            report.update(device=choice["device"], runtime_ready=choice["runtime_ready"])
            if not choice["runtime_ready"]:
                report["needs_download"] = True
                report["actions"].append("asr-tool setup")
                report["ready"] = False
        return report

    report = check()
    if args.ask and not confirm_download(report):
        if not report["ready"]:
            print(label("Run asr-tool setup later or transcribe a file to fetch missing models.",
                        "以后可以运行 asr-tool setup，也可以等到转写时再下载。"))
        return 0
    if setup and not args.dry_run:
        if human and not args.ask:
            show(report)
            sys.stdout.flush()
        if blocked(report):
            if not human:
                print(json.dumps(report, ensure_ascii=False))
            return 3
        command = ["download", "portable"] if choice else ["ensure", *profiles]
        result = subprocess.run([binary, "models", *command], stdout=sys.stderr)
        if result.returncode:
            if not human:
                print(json.dumps(dict(report, ready=False, error="preparation_failed"), ensure_ascii=False))
            return 3
        if choice:
            profiles, choice = profiles_for(binary, args.profiles, apple)
            keys = required(profiles)
        report = check()
        if human and report["ready"]:
            print(label("Setup complete.", "准备完成。"))
            return 0
    if human:
        show(report)
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ready"] or args.dry_run else 3
