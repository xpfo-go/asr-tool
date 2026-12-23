"""Paired development scores from complete runs, with per-recording deltas."""

import json
import math
from pathlib import Path
from statistics import median

from lab.metrics.metrics import summarize
from lab.validation.provenance import sha256
from lab.validation.split_guard import group


def read_run(directory):
    """Verify saved model results without reloading a model or opening the audio."""
    from lab.benchmarks.evaluate import completed_rows
    path = directory / "manifest.json"
    manifest = json.loads(path.read_text())
    expected = manifest["references"]
    if not expected or any(Path(name).name != name or name in (".", "..") for name in expected):
        raise ValueError("Invalid reference inventory")
    rows = completed_rows(directory, [Path(name) for name in sorted(expected)], sha256(path))
    if len(rows) != len(expected) or any(expected[row["id"]] != row["reference_sha256"] for row in rows):
        raise ValueError("Incomplete or inconsistent benchmark")
    return manifest, rows


def index(rows):
    result = {}
    for row in rows:
        if group(row["split"]) != "dev" or row["id"] in result or "character_errors" not in row:
            raise ValueError("Expected unique development cases with ASR scores")
        result[row["id"]] = (row["reference_sha256"], row["audio_sha256"], row["duration"],
                             row.get("speaker_scoring_applicable"), row.get("reference_characters"),
                             row.get("reference_words"), row.get("reference_english_words"))
    if not result:
        raise ValueError("Empty benchmark")
    return result


def percentiles(values):
    if not values or any(v is None for v in values):
        return None
    if any(not math.isfinite(v) or v < 0 for v in values):
        raise ValueError("Invalid performance measurement")
    return {"p50": median(values), "p95": sorted(values)[math.ceil(.95 * len(values)) - 1]}


def aggregate(runs):
    rows = [row for run in runs for row in run]
    stats = summarize([dict(row, domain="all") for row in rows])["all"]
    times = [sum(r["elapsed_seconds"] for r in run) for run in runs]
    quality_only = any(row.get("resources", {}).get("quality_only") for row in rows)
    comparable = not stats["timing_inconsistent_cases"] and not quality_only and not stats["mixed_devices"]
    audio = stats["audio_seconds"] / len(runs)
    if len({r.get("model") for r in rows}) != 1 or len({r.get("binary_sha256") for r in rows}) != 1:
        raise ValueError("Model or executable changed between repetitions")
    settings = [r.get("decoding_settings") or {} for r in rows]
    controls = [r["character_errors"] for r in rows if r.get("reference_characters") == 0]

    warm = [s.get("warm_seconds", []) for s in settings]
    if len({len(seq) for seq in warm}) > 1:
        raise ValueError("Different warm replay counts within one configuration")
    warm_times = [t for seq in warm for t in seq]
    # Wall-clock samples of a multi-decode process are not single-file latency.
    decode_comparable = comparable
    comparable = comparable and not warm_times

    def mean_count(key):
        if all(key in row for row in rows):
            return sum(r[key] for r in rows) / len(runs)
        return None

    def rate(key):
        return stats.get(key, {}).get("error_rate")

    return dict(quality_only=quality_only, model=rows[0].get("model"),
                executions=stats["executions"], mixed_devices=stats["mixed_devices"],
        model_weight_bytes=rows[0].get("model_weight_bytes"),
                cases=len(runs[0]), repeat=len(runs), audio_seconds=audio,
                cer=rate("cer"), wer=rate("chronological_wer"), english_wer=rate("english_wer"),
                cpcer=rate("speaker_text_cer"), der=stats["paragraph_timeline" if "paragraph_timeline" in stats
                                                      else "attributed_timeline"]["der"],
                paragraph_cer=rate("paragraph_cer"),
                deletions=mean_count("character_deletions"), insertions=mean_count("character_insertions"),
                substitutions=mean_count("character_substitutions"), worst_cer=stats["cer"]["worst_error_rate"],
                worst_case=stats["cer"]["worst_case"], warm_runs=len(warm[0]),
                warm_seconds=percentiles(warm_times) if decode_comparable else None,
                warm_rtf=sum(warm_times) / (stats["audio_seconds"] * len(warm[0]))
                         if warm_times and decode_comparable else None,
                mlx_peak_bytes=max((s.get("mlx_peak_bytes", 0) for s in settings), default=0) or None,
                nonspeech_insertions=sum(controls) / len(runs) if controls else None,
                seconds=percentiles(times) if comparable else None,
                rtf=percentiles([t / audio for t in times]) if comparable else None,
                load_seconds=percentiles([s.get("model_load_seconds") for s in settings])
                             if decode_comparable else None,
                decode_seconds=percentiles([s.get("elapsed_seconds") for s in settings]) if decode_comparable else None,
                peak_rss_bytes=stats["peak_sampled_tree_rss_bytes"] or None,
                unchecked=sorted(set(stats["timing_unchecked_cases"])),
                inconsistent=sorted(set(stats["timing_inconsistent_cases"])))


def compare(groups):
    """Each group is an ordered list of repetitions. Require an exact pair for every input."""
    baseline = next(iter(groups))
    expected = index(groups[baseline][0])
    result = {}
    for name, runs in groups.items():
        if len(runs) != len(groups[baseline]) or any(index(rows) != expected for rows in runs):
            raise ValueError("Cannot pair different cases, references, speakers or repetition counts")
        stats = aggregate(runs)
        case_errors = {key: 0 for key in expected}
        for rows in runs:
            for row in rows:
                case_errors[row["id"]] += row["character_errors"] / len(runs)
        if name == baseline:
            initial, errors = stats, case_errors
        delta = {key: stats[key] - initial[key] for key in (
            "cer", "wer", "english_wer", "cpcer", "der", "paragraph_cer", "nonspeech_insertions"
        ) if initial[key] is not None and stats[key] is not None}
        if any((stats[key] is None) != (initial[key] is None) for key in ("cer", "wer", "english_wer", "cpcer", "der")):
            raise ValueError("Different scoring coverage")
        for key in ("seconds", "rtf"):
            if stats[key] and initial[key]:
                delta[key + "_p50"] = stats[key]["p50"] - initial[key]["p50"]
        if stats["peak_rss_bytes"] and initial["peak_rss_bytes"]:
            delta["peak_rss_bytes"] = stats["peak_rss_bytes"] - initial["peak_rss_bytes"]
        result[name] = dict(metrics=stats, delta=delta, character_errors=case_errors,
                            manifests=[run[0].get("manifest_sha256") for run in runs],
                            character_error_delta={key: case_errors[key] - errors[key] for key in expected})
    # Diagnostic only. The reference is unavailable to an actual file router.
    counts = [r["reference_characters"] for r in groups[baseline][0]]
    if len(result) > 1 and all(counts):
        best = {key: min(entry["character_errors"][key] for entry in result.values()) for key in expected}
        for entry in result.values():
            entry["reference_only"] = {
                "best_per_file_cer": sum(best.values()) / sum(counts),
                "best_with_baseline_cer": sum(min(entry["character_errors"][k], errors[k])
                                              for k in expected) / sum(counts),
            }
    return result


def regressions(comparisons):
    # Timing is diagnostic. Positive deltas in rates or nonspeech errors fail the quality gate.
    quality = {"cer", "wer", "english_wer", "cpcer", "der", "paragraph_cer", "nonspeech_insertions"}
    return [(dataset, name, key) for dataset, groups in comparisons.items()
            for name, entry in groups.items() for key, delta in entry["delta"].items()
            if key in quality and delta > 0]


def _number(value, scale=1):
    return "—" if value is None else f"{value * scale:.3f}"


def _detail_tables(groups):
    lines = []
    if any(e["metrics"]["deletions"] is not None for e in groups.values()):
        lines.extend(["|配置|漏字/轮|插字/轮|替换/轮|最差 CER (%)|录音|", "|---|---:|---:|---:|---:|---|"])
        for name, entry in groups.items():
            m = entry["metrics"]
            lines.append("|" + "|".join([name, *(_number(m[k]) for k in ("deletions", "insertions", "substitutions")),
                                         _number(m["worst_cer"], 100), m["worst_case"] or "—"]) + "|")
        lines.append("")
    if any(e["metrics"]["warm_runs"] for e in groups.values()):
        lines.extend(["|配置|每条追加次数|热解码 P50 / P95 (s)|热解码 RTF|MLX 峰值 GiB|",
                      "|---|---:|---:|---:|---:|"])
        for name, entry in groups.items():
            m = entry["metrics"]
            times = m["warm_seconds"] or {}
            lines.append("|" + "|".join([name, str(m["warm_runs"]),
                         " / ".join(_number(times.get(k)) for k in ("p50", "p95")),
                         _number(m["warm_rtf"]), _number(m["mlx_peak_bytes"], 1 / 1024**3)]) + "|")
        lines.append("")
    if any(e["metrics"]["paragraph_cer"] is not None for e in groups.values()):
        lines.extend(["|配置|段落 CER (%)|相对基线耗时变化 (s)|", "|---|---:|---:|"])
        for name, entry in groups.items():
            lines.append("|" + "|".join([name, _number(entry["metrics"]["paragraph_cer"], 100),
                                         _number(entry["delta"].get("seconds_p50"))]) + "|")
        lines.append("")
    if any(e["metrics"]["load_seconds"] or e["metrics"]["model_weight_bytes"] for e in groups.values()):
        lines.extend(["|配置|权重 GiB|单文件加载 P50 (s)|单文件解码 P50 (s)|",
                      "|---|---:|---:|---:|"])
        for name, entry in groups.items():
            m = entry["metrics"]
            lines.append("|" + "|".join([name, _number(m["model_weight_bytes"], 1 / 1024**3),
                         _number((m["load_seconds"] or {}).get("p50")),
                         _number((m["decode_seconds"] or {}).get("p50"))]) + "|")
        lines.append("")
    return lines


def save(directory, comparisons):
    lines = ["# ASR benchmark", "", "首行为各组基线。错误率用 %，ΔCER 用百分点。耗时和 RTF 按整轮统计，内存为采样峰值。", ""]
    for suite, groups in comparisons.items():
        first = next(iter(groups.values()))["metrics"]
        lines.extend([f"## {suite}", "",
            f"{first['cases']} 条，{first['audio_seconds']:.1f} 秒，重复 {first['repeat']} 轮。", "",
                      "|配置|CER|ΔCER|WER|英文 WER|cpCER|DER|无语音插字/轮|耗时 P50 / P95 (s)|RTF P50|RSS GiB|",
                      "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"])
        notes = []
        for name, entry in groups.items():
            m = entry["metrics"]
            seconds = m["seconds"] or {}
            cols = [name, _number(m["cer"], 100), _number(entry["delta"].get("cer"), 100),
                    *(_number(m[key], 100) for key in ("wer", "english_wer", "cpcer", "der")),
                    _number(m["nonspeech_insertions"]),
                    " / ".join(_number(seconds.get(k)) for k in ("p50", "p95")),
                    _number((m["rtf"] or {}).get("p50")), _number(m["peak_rss_bytes"], 1 / 1024**3)]
            lines.append("|" + "|".join(cols) + "|")
            if m["mixed_devices"]:
                notes.append(f"- {name} 混合设备或运行环境，保留质量评分，不合并耗时、RTF 或解码速度。")
            for item in m["executions"]:
                device = item.get("model_device") or item.get("selected") or "未报告"
                if not item.get("model_device") and item.get("gpu_index") is not None:
                    device = f"{device}:{item['gpu_index']}"
                details = " ".join(str(item[k]) for k in ("gpu", "name", "dtype", "torch_version") if item.get(k))
                notes.append(f"- {name} 请求 {item.get('requested') or '默认'}，"
                             f"实际 {item.get('engine') or '未报告'} {device} {details}，{item['count']} 次。")
            differences = entry["character_error_delta"]
            worse = sorted((k for k in differences if differences[k] > 0), key=differences.get, reverse=True)
            better = sum(d < 0 for d in differences.values())
            if name != next(iter(groups)):
                cases = ", ".join(f"{k} (+{differences[k]:g})" for k in worse[:5])
                notes.append(f"- {name} 字符错误减少 {better} 条，增加 {len(worse)} 条。" + cases)
            if m["quality_only"]:
                notes.append(f"- {name} 仅比较原稿质量，不报告速度。")
            if m["inconsistent"] or m["unchecked"]:
                notes.append(f"- {name} 计时未核对 {len(m['unchecked'])} 条，计时不一致 {len(m['inconsistent'])} 条。")
        if "reference_only" in next(iter(groups.values())):
            floor = next(iter(groups.values()))["reference_only"]["best_per_file_cer"]
            notes.append(f"- 假设已知参考稿，每条录音都选平均字符错误最少的配置，CER 最低为 {floor:.3%}。"
                         "这只用于估计按文件选模型的收益上限。")
        lines.extend(["", *notes, ""])
        lines.extend(_detail_tables(groups))
    (directory / "comparison.md").write_text("\n".join(lines))
    (directory / "comparison.json").write_text(json.dumps(comparisons, indent=2, allow_nan=False) + "\n")
