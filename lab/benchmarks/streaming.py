"""Compare streaming first-pass models with optional Whisper review."""

from argparse import Namespace
import json
import os
from pathlib import Path
import subprocess
import sys

from lab.benchmarks import evaluate, live_evaluate
from lab.benchmarks.backends import ROOT, prepare_models
from lab.benchmarks.plan import SUITES, expand, options
from lab.datasets.catalog import DATASETS, offline
from src.domains.models.catalog import MODELS


def summary(rows):
    def rate(key):
        length = sum(row[key]["length"] for row in rows)
        return sum(row[key]["errors"] for row in rows) / length if length else None

    def worst(key):
        values = [row[key] for row in rows]
        return max(values) if all(value is not None for value in values) else None

    def total(key):
        values = [row[key] for row in rows]
        return sum(values) if all(value is not None for value in values) else None

    changes = {r["id"]: r["final_cer"]["errors"] - r["provisional_cer"]["errors"] for r in rows}
    return dict(cases=len(rows), first_cer=rate("provisional_cer"), final_cer=rate("final_cer"),
                final_errors=sum(r["final_cer"]["errors"] for r in rows),
                reference_characters=sum(r["final_cer"]["length"] for r in rows),
                first_wer=rate("provisional_wer"), final_wer=rate("final_wer"),
                first_english_wer=rate("provisional_english"), final_english_wer=rate("final_english"),
                review_error_delta=changes, improved=sum(d < 0 for d in changes.values()),
                worsened=sum(d > 0 for d in changes.values()),
                worst_onset_p95=worst("utterance_onset_to_text_p95_seconds"),
                worst_final_p95=worst("utterance_end_to_final_p95_seconds"),
                worst_endpoint_wait_p95=worst("endpoint_wait_p95_seconds"),
                worst_post_cut_wait_p95=worst("post_cut_wait_p95_seconds"),
                late_at_cut=total("ends_late_by_cut"), late_after_cut=total("ends_late_after_cut"),
                reference_units=total("reference_units"), cuts_within_2s=total("cuts_within_2s"),
                worst_input_wait_p95=worst("input_wait_p95_seconds"),
                missed_onsets=sum(r["onsets_without_output"] for r in rows),
                missed_ends=sum(r["ends_without_text"] for r in rows),
                peak_rss_bytes=max(r["resources"]["peak_sampled_tree_rss_bytes"] for r in rows))


def markdown(result):
    def number(value, scale=1):
        return "—" if value is None else f"{scale * value:.3f}"

    lines = ["# 实时回放", "", "按原速回放，延迟为各录音 P95 的最大值。" if result["paced"]
             else "加速回放，只看识别结果。复核队列的负载与原速回放不同。",
             f"复核方式 {result['review']}，断句静音阈值 {result['endpoint_ms']} 毫秒。",
             "端点后保留识别状态。" if result["continuous"] else "端点后重置识别状态。", "",
             "|首轮模型|条数|首轮 CER %|定稿 CER %|首轮英文 WER %|定稿英文 WER %|改善 / 变差条数|首段 (s)|定稿 (s)|",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for name, m in result["models"].items():
        lines.append("|" + "|".join([name, str(m["cases"]),
                     *(number(m[k], 100) for k in ("first_cer", "final_cer", "first_english_wer", "final_english_wer")),
                     f"{m['improved']} / {m['worsened']}", number(m["worst_onset_p95"]),
                     number(m["worst_final_p95"])]) + "|")
    lines.extend(["", "按输入音频进度统计断句，包含模型前瞻，不含后续复核或计算耗时。无输出的片段保留在分母中。", "",
                  "|首轮模型|2 秒内断句 / 参考片段|最差断句等待 P95 (s)|无首轮变化|无定稿文字|",
                  "|---|---:|---:|---:|---:|"])
    for name, m in result["models"].items():
        lines.append(f"|{name}|{m['cuts_within_2s']} / {m['reference_units']}|{number(m['worst_input_wait_p95'])}"
                     f"|{m['missed_onsets']}|{m['missed_ends']}|")
    if result["paced"]:
        lines.extend(["", "|首轮模型|等待断句 P95 (s)|断句后等待 P95 (s)|断句前已超 2 秒|断句后才超 2 秒|",
                      "|---|---:|---:|---:|---:|"])
        for name, m in result["models"].items():
            lines.append("|" + "|".join([name, number(m["worst_endpoint_wait_p95"]),
                number(m["worst_post_cut_wait_p95"]),
                                         str(m["late_at_cut"]), str(m["late_after_cut"])]) + "|")
    lines.extend(["", "以下设备为回放前的硬件快照。流式模型用 CPU，设备列表仅表示 Whisper 可用的后端。", "",
                  "|首轮模型|定稿错误 / 参考字符|进程树峰值 MiB|逻辑 CPU|内存 GiB|回放前后内存压力|可用设备|",
                  "|---|---:|---:|---:|---:|---|---|"])
    for name, m in result["models"].items():
        hw = m["hardware_before"]
        memory = number(hw["memory_bytes"], 1 / 2**30)
        devices = ", ".join(f"{d['backend']} ({d['name']})" for d in hw["devices"] if d["ready"])
        pressure = f"{hw['memory_pressure']} → {m['hardware_after']['memory_pressure']}"
        lines.append(f"|{name}|{m['final_errors']} / {m['reference_characters']}|{m['peak_rss_bytes']/2**20:.1f}"
                     f"|{hw['logical_cpus']}|{memory}|{pressure}|{devices}|")
    return "\n".join(lines) + "\n"


def hardware(binary):
    return json.loads(subprocess.check_output([binary, "hardware"], text=True))


def run(args, output):
    names = options(args.models.split(","), ["zipformer", "x-asr"])
    sentences = getattr(args, "sentence_endpoints", False)
    if sentences and (list(names) != ["x-asr"] or args.review != "none" or args.restart):
        raise ValueError("Sentence endpoints require --models x-asr --review none without --restart")
    spec = dict(suite=args.suite)
    if args.case:
        spec["case"] = args.case
    expand(spec)
    dataset = DATASETS[SUITES[args.suite][0]]
    pattern = args.case or dataset["cases"]
    dev = ROOT / "tools/dev"
    configured = os.getenv("ASR_BENCH_BINARY")
    with (output / "build.log").open("w") as log:
        if configured:
            binary = Path(os.getenv("ASR_BENCH_CWD", "."), configured).resolve(strict=True)
        else:
            build = Path(subprocess.check_output([sys.executable, dev, "path"], text=True).strip())
            subprocess.run([sys.executable, dev, "build"], stdout=log, stderr=subprocess.STDOUT, check=True)
            subprocess.run(["cmake", "--build", build, "--config", "Release", "--target",
                            "live_replay_candidate", "--parallel", "4"], stdout=log, stderr=subprocess.STDOUT, check=True)
            binary = build / ("Release/asr-tool.exe" if sys.platform == "win32" else "asr-tool")
    replay = binary.with_name("live_replay_candidate" + binary.suffix)
    if not replay.is_file():
        raise ValueError("Build live_replay_candidate alongside the benchmark CLI")
    with (output / "prepare.log").open("w") as log:
        subprocess.run([sys.executable, "-B", "-m", "lab.benchmarks.evaluate", "prepare", "--corpus",
                        dataset["corpus"], *([] if offline() else ["--download"])], stdout=log, check=True)
    _, _, identities = evaluate.checked_cases(pattern, "dev", True)
    if args.review == "whisper":
        prepare_models(binary, "native")
    for name in names:
        view = prepare_models(binary, "stream" if name == "zipformer" else "x-asr")
    folders = {"zipformer": view / "native" / MODELS["stream"]["folder"], "x-asr": view / "x-asr"}
    result = dict(paced=not args.unpaced, continuous=not args.restart, review=args.review, endpoint_ms=args.endpoint_ms,
                  sentence_endpoints=sentences, references=identities, models={})
    for name in names:
        print(name, flush=True)
        before = hardware(binary)
        rows = live_evaluate.run(Namespace(label=name, report_root=output, cases=pattern, stream=name,
            binary=replay, model_dir=view / "native", stream_model_dir=folders[name],
            sentence_endpoints=sentences, review=args.review, endpoint_ms=args.endpoint_ms,
            unpaced=args.unpaced, continuous=not args.restart, prompt="", quiet=True))
        if {r["id"]: r["reference_sha256"] for r in rows} != identities:
            raise ValueError("Streaming case selection changed")
        result["models"][name] = dict(summary(rows), hardware_before=before, hardware_after=hardware(binary))
    report = json.dumps(result, indent=2, allow_nan=False)
    (output / "comparison.json").write_text(report + "\n")
    (output / "comparison.md").write_text(("附加句末断句已开启。\n\n" if sentences else "") + markdown(result))
    print(markdown(result))
    print(output / "comparison.json")
