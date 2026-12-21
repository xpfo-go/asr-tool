# 混说、跨窗与整场回听

[返回总览](../04-benchmark.md) · 从仓库根目录执行，先按总览设置 Python 路径。

## ASCEND 原时间间隔回放

使用 CAiRE ASCEND（CC BY-SA 4.0）固定 validation Parquet。按人、会话和文件名中的起点排序，间隔大于 1 秒断开。每组取包含混说的最长一串，等长取最早，不删除相邻中文和英文。原录音缺失的间隙补零。文件名的时长与实际音频相差至多 4 个采样点，保留原始 PCM，偏差写入 `frame_delta`。共 11 组、188 段。另一种固定 1 秒间隔的回放只含混说，样本不同，两者不能直接算相对收益。

在项目根目录执行以下 Bash 命令。沿用前节 1.7B 模型和已准备的数据。每组独立启动进程。评分时重读校验过的 Parquet，逐样本核对 WAV、事件中 PCM 摘要、组内脚本摘要与设置，重算全部切点。报告按总字符和英文词数加权，另看逐组最差值。开头沿用上节的全文对齐口径，起点为公开片段边界，未校正声学起音。片段内部切点只表示潜在风险，不能直接计为断词。

```bash
set -e
d="$PWD/.cache/evaluation"
py="$d/eval-venv312/bin/python"
folder="$d/ascend-timed"
if [ ! -d "$folder" ]; then
  "$py" lab/benchmarks/mixed_replay.py "$folder"
fi
for mode in auto10 hist128 adaptive10 guard128 guard64 guard2s deadline4 deadline4-auto2 deadline4-nohistory deadline16 deadline3 deadline4-finalauto; do
  opts=(--first-frames 6 --second-frames 4 --max-seconds 10)
  final_language=Chinese
  case "$mode" in
    adaptive10) opts+=(--adaptive --quiet-frames 4) ;;
    deadline4) opts=(--first-frames 4 --second-frames 3 --adaptive --quiet-frames 4 --max-seconds 4 --language Chinese --history 3 --history-preview --history-tokens 32 --pause-deadline) ;;
    deadline4-auto2) opts=(--first-frames 4 --second-frames 3 --adaptive --quiet-frames 4 --max-seconds 4 --history 3 --history-tokens 32 --pause-deadline) ;;
    deadline4-nohistory) opts=(--first-frames 4 --second-frames 3 --adaptive --quiet-frames 4 --max-seconds 4 --pause-deadline) ;;
    deadline16) opts=(--first-frames 4 --second-frames 3 --adaptive --quiet-frames 4 --max-seconds 1.6 --history 3 --history-preview --history-tokens 32 --pause-deadline) ;;
    deadline3) opts=(--first-frames 4 --second-frames 3 --adaptive --quiet-frames 4 --max-seconds 3 --history 3 --history-preview --history-tokens 32 --pause-deadline) ;;
    deadline4-finalauto) opts=(--first-frames 4 --second-frames 3 --adaptive --quiet-frames 4 --max-seconds 4 --language Chinese --history 3 --history-preview --history-tokens 32 --pause-deadline); final_language=auto ;;
    hist128|guard128|guard64|guard2s)
      seconds=1.28
      tokens=32
      case "$mode" in
        hist128) tokens=320 ;;
        guard64) tokens=64 ;;
        guard2s) seconds=2 ;;
      esac
      opts=(--first-frames 4 --second-frames 3 --adaptive --quiet-frames 4
            --max-seconds "$seconds" --language Chinese --history 3 --history-preview
            --history-tokens "$tokens") ;;
  esac
  logs="$d/timed-$mode"
  mkdir "$logs"
  for wav in "$folder"/*.wav; do
    /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
      "$d/mlx-audio-venv/bin/python" lab/experiments/dictation/mlx_live_probe.py "$wav" \
      --model-dir "$d/qwen3-asr-mlx-17/q8" --final-language "$final_language" --max-preview-lag-ms 160 \
      "${opts[@]}" > "$logs/$(basename "$wav" .wav).jsonl"
  done
  "$py" lab/benchmarks/mixed_replay.py "$folder" --logs "$logs" > "$logs/verified.json"
done
```

2026-12-19 的 1.8 秒中间条件没有加入正式 CLI 选项。为避免改动该基线探针，本次用忽略目录 `.cache/evaluation/run_deadline18.py` 直接调用相同 `replay` 函数，固定 1.8 秒上限；其他参数与匹配对照 `guard2s` 一致，即中文提示、三段历史预览、32-token 回退、四帧静音、160 毫秒预览滞后上限、自适应端点和能量下降截止。连续 AliMeeting 录音由 `continuous_replay.py` 的固定 `KEYS + OTHER_KEYS` 生成，按同一验证器用 `continuous_replay.score` 计分。日志与摘要保存在 `.cache/evaluation/continuous-deadline18-logs/`。正式复现后续如要保留该参数，应先将它纳入评测 CLI 和测试。

随后通过同样的包装器仅将上限改为 1.7 秒，其他设置不变，逐条输出到 `.cache/evaluation/continuous-deadline17-logs/` 并用相同连续会议评分器验证。它是单遍开发筛查，不是稳定性结论。

另一个 2 秒条件复用 `mlx_live_probe.py` 正式命令参数，关闭临时历史预览时省略 `--history-preview`，其余延迟、端点、语言及历史设置保持不变。禁网回放日志在 `.cache/evaluation/continuous-nopreview2-logs/`。

```bash
d="$PWD/.cache/evaluation"
folder="$d/continuous-deadline18-audio"
logs="$d/continuous-nopreview2-logs"
mkdir -p "$logs"
for wav in "$folder"/*.wav; do
  /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
    "$d/mlx-audio-venv/bin/python" lab/experiments/dictation/mlx_live_probe.py "$wav" \
    --model-dir "$d/qwen3-asr-mlx-17/q8" --language Chinese --final-language Chinese \
    --max-preview-lag-ms 160 --first-frames 4 --second-frames 3 --adaptive --quiet-frames 4 \
    --max-seconds 2 --history 3 --history-tokens 32 --pause-deadline \
    > "$logs/$(basename "$wav" .wav).jsonl"
done
"$d/eval-venv312/bin/python" lab/benchmarks/continuous_replay.py "$folder" --logs "$logs" > "$logs/natural-verified.json"
"$d/eval-venv312/bin/python" lab/benchmarks/continuous_replay.py "$folder" --logs "$logs" --other > "$logs/other-verified.json"
```

1.7- and 1.6-second no-history-preview caps were screened only on R8007 M8010 through `.cache/evaluation/run_deadline17_nopreview.py` and `run_deadline16_nopreview.py`, respectively. Remaining settings matched the 2-second no-preview CLI run. Their JSONL files were verified with `continuous_replay.score` using only `KEYS[1]`. These single-recording screens do not establish full-meeting acceptance.

历史预览耗时通过 `.cache/evaluation/profile_live_stages.py` 在 R8007 四人场临时包裹 `rollback_probe.continuation` 和 `decode_windows`，计时日志保存在 `.cache/evaluation/profile-stages-R8007_M8010-1.7s-*.json`。缩短因果截止的对照由 `.cache/evaluation/run_pause12.py` 重用相同 `schedule` 实现，并仅把暂停帧数由 16 改为 12；`run_start` 中显式记录 `pause_deadline_frames` 和包装器摘要。计分时同样替换验证器内的 `schedule`，确认实际区间与被测策略一致。日志和计分在 `.cache/evaluation/continuous-pause12-logs/`。这两项都是开发诊断脚本，尚未纳入正式可配置评测入口。

历史续写耗尽时放弃该次输出，独立识别当前音频。仅从 `run_end.history_exhausted` 读取耗尽记录，旧版本未记录时报告空值。断词诊断要求时间相连的两次定稿，前段最后一串英文字母和后段第一串英文字母合起来正好是横跨该切点的标注片段内的单词。仅用于回顾，不能发现含替换、漏字或多次切分的断词。

`pause_deadline` 只使用已经观察到的音量下降，下降出现后设置一个固定截止点，后续声音不会把截止点推迟。它不会回看未来音频，也不会改变默认参数。研究记录中 \`deadline4\` 使用 4 秒硬上限、三段历史和 32 token 回退保护。

语言分层汇总保存在每组报告的 `by_language`。它用整体 CER 对齐，删除与替换计入参考字符所属标签，插入归入相邻的后续参考字符标签，末尾插入归入最后一类。这是按 ASCEND 片段标签归类的诊断数，不是词级语言识别评价。

固定间隔组使用 auto10 参数，输入为 `$d/cases/ascend-*-mixed-dev/audio.wav`，以父目录名作为 JSONL 文件名主体。用 `"$py" lab/benchmarks/mixed_replay.py "$d/cases" --fixed --logs "$logs"` 核对 11 份日志。

#### 混说源片段提示探针

复用 `eval-venv312` 准备和评分数据，模型推理使用独立的 `mlx-audio-venv`。`sandbox-exec` 禁止推理联网。输出目录须使用新名称。

```bash
root="$PWD"
d="$root/.cache/evaluation"
py="$d/eval-venv312/bin/python"
mlx="$d/mlx-audio-venv/bin/python"
source="$d/sources/ascend-validation.parquet"
audio="$d/mixed-clip-audio-v3"
manifest="$d/mixed-clip-manifest-v3.json"
run="$d/mixed-clip-run-v4.json"
model="$d/qwen3-asr-mlx-17/q8"
"$py" lab/experiments/recognition/mixed_clip_probe.py prepare --source "$source" --audio-dir "$audio" --manifest "$manifest"
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  "$mlx" lab/experiments/recognition/mixed_clip_probe.py decode --manifest "$manifest" --model-dir "$model" --output "$run"
"$py" lab/experiments/recognition/mixed_clip_probe.py score --manifest "$manifest" --results "$run"
```

此探针选择 11 组最长混说实时重建中的 47 个 mixed 标签始发言，对每段分别用 auto 和 Chinese 提示解码。它没有连续上下文，不能替代实时重建评分。

可选的切点初筛使用 [Silero v6.2 官方模型](https://github.com/snakers4/silero-vad/blob/v6.2/src/silero_vad/data/silero_vad.onnx)和 ONNX Runtime 1.28.0 CPU。评测环境可另装该依赖，使用 `"$py" lab/experiments/recognition/pause_screen.py /path/to/silero_vad.onnx`。模型摘要在脚本中固定。每 512 个采样点判定一次，连续保留内部状态，遇到停顿按实际观察时间闭段。最长时间向下取整到整帧。未运行解码，统计所有片段最后相交的切点与标注结束的差值，不代表实际定稿延迟。

## 同音频分窗与跨窗复核

以下 Bash 命令在项目根目录执行，输入为已经准备好的公开 AliMeeting 开发样本。六段连续开头共 457.93 秒。两个整场基线来自 `quality-far-large-640`，使用自动语言、60 秒上限及 640 token。它们与开头样本有交集，分别计分。各次复跑使用新的临时目录。只使用已有的本地模型。

```bash
set -e
d="$PWD/.cache/evaluation"
py="$d/eval-venv312/bin/python"
mlx="$d/mlx-audio-venv/bin/python"
run=$(mktemp -d "$d/compare.XXXXXXXX")
audio="$run/audio"
drafts="$run/drafts"
full="$d/quality-far-large-640"
large="$d/qwen3-asr-mlx-17/q8"
small="$d/qwen3-asr-mlx-quant-20261218/q8"
offline=(/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)')
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
"$py" -c 'import sys; from pathlib import Path; from lab.benchmarks.continuous_replay import prepare,KEYS,OTHER_KEYS; prepare(Path(sys.argv[1]), KEYS+OTHER_KEYS)' "$audio"
common=("$audio" "$drafts" --split ali-R8007_M8010_MS803-full-dev 5)
"${offline[@]}" "$d/starling-venv312/bin/python" lab/benchmarks/balanced_replay.py fr "${common[@]}" \
  --model-dir "$d/firered-aed-int8-models" 2>"$run/fr.log"
"${offline[@]}" "$mlx" lab/benchmarks/balanced_replay.py small "${common[@]}" --model-dir "$small"
"${offline[@]}" "$mlx" lab/benchmarks/balanced_replay.py large "${common[@]}" --model-dir "$large"
"$py" lab/benchmarks/balanced_replay.py score "${common[@]}" --fr-log "$run/fr.log" > "$run/checked.json"
```

每条录音取能保证单窗不超过 10 秒的最少窗数，在样本序号上均分。原始试验 49 窗，M8010 第六窗 FireRed 用尽 71 个 token。上述命令按从零计数的索引 5 对该窗二分，三模型统一跑最终的 50 窗。首次试验仅重算变动的窗，保留其余 48 窗并核对每窗 PCM 摘要。FireRed 评分需要原始调试日志里的解码容量，拒绝达到 token 上限的结果。MLX 两组以中文为主语言。分窗、模型、PCM、字符错误和逐窗选择的理想下界见 `checked.json`。解码时间仅累计成功调用。

跨窗复核只使用相邻两窗与切点前后各 4 秒的重解码。原文两侧各取最多 10 个计分字符，从切点向外找在原文局部和复核文本中都唯一的连续 3 字。两侧顺序一致、待替换和新内容各不超过 12 字时才提出修改。相邻修改的匹配区重叠时同时放弃。只在标准化文本上诊断，保留原始稿和复核输出。先生成全部结果，再载入参考稿评分。

```bash
pairs=()
for draft in "$drafts"/ali-*-large.json; do
  key=$(basename "$draft" -large.json)
  pairs+=(--pair "$audio/$key.wav" "$draft")
done
for draft in "$full"/ali-*-full-dev.json; do
  key=$(basename "$draft" .json)
  pairs+=(--pair "$d/cases/$key/audio.wav" "$draft")
done
"${offline[@]}" "$mlx" lab/experiments/meetings/boundary_probe.py "$large" "$run/reviews" "${pairs[@]}"
"$py" - "$run/reviews" "$audio" "$drafts" "$full" > "$run/edits.json" <<'PY'
import json, sys
from pathlib import Path
from lab.experiments.meetings.boundary_probe import score_dev
print(json.dumps(score_dev(*map(Path, sys.argv[1:])), ensure_ascii=False, indent=2))
PY
```

## 小模型历史预览与分段选择

沿用上节变量。原速对照使用单个预热进程串行回放，每条录音重置历史。随机种子 60162026，先打乱六条录音，再打乱三次先开和三次先关的次序。实际顺序在 `.cache/evaluation/qwen06-preview-pair-20261219/order.json`。以下按同样顺序逐条启动 CLI，模型加载时间在回放计时之外，冷启动和主机负载仍可能影响时延。1.6 秒恰好为 20 帧，另支持的 1.8 秒按 80 毫秒帧在 1.84 秒触发。

```bash
mkdir "$run/on" "$run/off" "$run/large"
for id in M8010 M8020 M8004 M8018 M8019 M8011; do
  wavs=("$audio"/ali-*_${id}_*-full-dev.wav)
  wav=${wavs[0]}
  case "$id" in
    M8010|M8020|M8004) order=(off on) ;;
    *) order=(on off) ;;
  esac
  for mode in "${order[@]}" large; do
    model="$small"
    flags=()
    if [ "$mode" = on ]; then flags=(--history-preview); fi
    if [ "$mode" = large ]; then model="$large"; fi
    "${offline[@]}" "$mlx" lab/experiments/dictation/mlx_live_probe.py "$wav" --model-dir "$model" \
      --language Chinese --final-language Chinese --first-frames 4 --second-frames 3 \
      --max-preview-lag-ms 160 --adaptive --quiet-frames 4 --max-seconds 1.6 \
      --history 3 --history-tokens 32 --pause-deadline "${flags[@]}" \
      > "$run/$mode/$(basename "$wav" .wav).jsonl"
  done
done
for mode in off on large; do
  "$py" lab/validation/onset_audit.py "$audio" "$run/$mode" > "$run/$mode-first.json"
  "$py" lab/validation/onset_audit.py "$audio" "$run/$mode" --other > "$run/$mode-other.json"
done
"$py" lab/experiments/meetings/segment_oracle.py "$audio" "$run/off" "$run/large" > "$run/oracle.json"
```

原研究的 1.7B 对照复用先前 `cap-pair-16v18-20261219/cap16` 的日志，未与 0.6B 同轮随机。每个模型在每个切点只有一个既有定稿，后续历史也固定。动态规划为每个候选分别延伸编辑距离，走完整段后按参考位置取最小值。只允许整段二选一。参考稿参与的最低错误数仅用于判断继续研究分段选择的价值。按字数选较长版本的两种对照分别在等长时优先小模型和大模型，均不读参考稿。首秒稳定开头沿用[实时短分段与历史原音](02-meetings.md#实时短分段与历史原音)的口径。

## 跨窗复核的朗读和混说对照

沿用同音频对照的变量及已有的 60 秒固定窗原稿。原稿目录分别为 `quality-large-mandarin-v2` 与 `quality-large-zh`。保留没有内部切点的录音。评分核对开发组清单、参考稿和原音摘要、原稿摘要及原始错误数。输出中 `candidate` 接受所有满足定位条件的建议，`nonshortening` 额外拒绝缩短计分文本的修改。逐条单独应用后的错误数变化为 `isolated_error_delta`，总效果重新对齐全文计算。

```bash
pairs=()
for folder in quality-large-mandarin-v2 quality-large-zh; do
  for draft in "$d/$folder/"*-dev.json; do
    key=$(basename "$draft" .json)
    pairs+=(--pair "$d/cases/$key/audio.wav" "$draft")
  done
done
"${offline[@]}" "$mlx" lab/experiments/meetings/boundary_probe.py "$large" "$run/other-reviews" "${pairs[@]}"
"$py" - "$run/other-reviews" "$d" > "$run/other-edits.json" <<'PY'
import json, sys
from pathlib import Path
from lab.experiments.meetings.boundary_probe import score_report
reviews, root = map(Path, sys.argv[1:])
print(json.dumps({corpus: score_report(reviews, root / folder, corpus)
                  for corpus, folder in [("fleurs-mandarin", "quality-large-mandarin-v2"),
                                         ("ascend", "quality-large-zh")]}, ensure_ascii=False, indent=2))
PY
```

## 重叠开头的近讲对照与自动发言检测

本机与 CI 评测任务使用 Python 3.12。按[八通道整场转写与时间线](02-meetings.md#八通道整场转写与时间线)准备六场开发录音、`energy` 和 `energy-more` 方向分数及 `.levels.npz`。保留[小模型历史预览与分段选择](#小模型历史预览与分段选择)的 0.6B 关闭历史预览日志及源 WAV。下例路径对应本次测量，重跑时将 `audio` 和 `logs` 指向相应的输入和关闭组。所有数据均为公开开发录音。AliMeeting / Alibaba Speech Lab，CC BY-SA 4.0。

```bash
set -e
d="$PWD/.cache/evaluation"
py="$d/eval-venv312/bin/python"
mlx="$d/mlx-audio-venv/bin/python"
audio="$d/cap-pair-16v18-20261219/audio"
logs="$d/qwen06-preview-pair-20261219/off"
out=$(mktemp -d "$d/beam-check.XXXXXXXX")
offline=(/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)')
small="$d/qwen3-asr-mlx-quant-20261218/q8"
large="$d/qwen3-asr-mlx-17/q8"
probe="$out/probe"
headsets="$out/headsets"
opts=("$headsets" --folder "$probe" --audio "$audio" --logs "$logs")
"$py" lab/experiments/dictation/headset_control.py extract "$headsets"
"$py" lab/experiments/dictation/headset_control.py prepare "${opts[@]}"
for mode in small large; do
  model="$large"
  if [ "$mode" = small ]; then model="$small"; fi
  "${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$probe" "$model" > "$probe/$mode.jsonl"
  "$py" lab/experiments/dictation/headset_control.py "$mode" "${opts[@]}" > "$probe/$mode.json"
done
```

选择在另一人已开口时开始、全文对齐的开头缺失或改变、且前两字在相交定稿中找不到的标注句。单字句只查一个字。核对原归档摘要后，只提取开发场次内对应说话人的近讲 WAV、TextGrid。逐条核对远近标注起止与文字。每句两侧各留 160 毫秒，截到连续开头边界。远场第 1 路、目标方向分路和近讲均独立解码。用摘录之后的独讲块确定方向与标注说话人的一一对应。使用人工切点和目标方向的对照只回答分路能否恢复内容。近讲录音不参与下面的训练、自动检测和推理。

```bash
export OMP_NUM_THREADS=2
for variant in base calibrated room; do
  target="$out/$variant"
  opts=()
  modes=(learned)
  case "$variant" in
    base) modes=(adaptive learned) ;;
    calibrated) opts=(--calibrated) ;;
    room) opts=(--calibrated --by-room) ;;
  esac
  "$py" lab/experiments/microphone_array/beam_detector.py "$d" "$target" --verify "${opts[@]}" > "$target.jsonl"
  "$py" lab/experiments/dictation/detector_replay.py prepare "$d" "$target" "${modes[@]}"
  for mode in "${modes[@]}"; do
    for dir in "$target"/R*-"$mode"; do
      "${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$dir" "$large" > "$dir/decode.jsonl"
    done
  done
  "$py" lab/experiments/dictation/detector_replay.py score "$d" "$target" "${modes[@]}" \
    --audio "$audio" --logs "$logs" > "$target/focus.jsonl"
done

key=R8007_M8010_MS803
dir="$out/room/$key-learned-full"
"$py" lab/experiments/dictation/detector_replay.py prepare "$d" "$out/room" learned --whole "$key"
"${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$dir" "$large" > "$dir/decode.jsonl"
"$py" lab/experiments/microphone_array/beam_transcript.py "$dir" --score "$d" "$key" > "$dir/report.json"
"$py" lab/validation/stream_audit.py "$d" "$dir" "$key" --grouped > "$dir/audit.json"
```

`base` 与 `calibrated` 交换前后三场训练和测试。`room` 对每组 R 编号使用其他编号的所有开发录音训练。用训练集标注的独讲块把方向对应到人，每 64 毫秒取中点构造各方向是否有人发言的标签。测试时只从整场音频计算输入特征，不指定对应方向。逐区间计算零容差含重叠的 DER，并与 pyannote 核对。模型使用整场音频统计和居中窗口，仅供离线研究。

在六段连续开头上，所有组用相同的 1.7B 中文提示和分路合并逻辑。42 句的回顾检查在生成之后才进行。仅在按时间交集完成的一一映射中，取同一方向、有文字且活动时间与目标句相交的组。覆盖率取这些活动区间覆盖标注句的比例，再按句平均。开头和整句命中均为字面子串检查，不能验证语义、时间精度或重复话语来源。

## 整会的语音边界与原稿顺序

沿用上节变量及 M8010 整场输出。将 Silero v6.2 官方 ONNX 放在 `$d/literature/silraw.onnx`，评测 Python 另需 ONNX Runtime 1.28.0 CPU。模型文件在读取前核对摘要。生成双人整场原稿，分别比较先裁音频和只调整归属时间。

```bash
set -e
room="$out/room"
vad="$out/vad"
trim="$out/trim"
"${offline[@]}" "$py" lab/experiments/microphone_array/beam_vad.py "$d" "$vad" --model "$d/literature/silraw.onnx"
"$py" lab/experiments/microphone_array/beam_vad.py "$d" "$vad" --screen "$room" --output "$trim" > "$trim.jsonl"
"$py" lab/experiments/dictation/detector_replay.py prepare "$d" "$trim" learned
for dir in "$trim"/R*-learned; do
  "${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$dir" "$large" > "$dir/decode.jsonl"
done
"$py" lab/experiments/dictation/detector_replay.py score "$d" "$trim" learned \
  --audio "$audio" --logs "$logs" > "$trim/focus.jsonl"

key=R8009_M8019_MS810
for target in "$room" "$trim"; do
  dir="$target/$key-learned-full"
  "$py" lab/experiments/dictation/detector_replay.py prepare "$d" "$target" learned --whole "$key"
  "${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$dir" "$large" > "$dir/decode.jsonl"
  "$py" lab/experiments/microphone_array/beam_transcript.py "$dir" --score "$d" "$key" > "$dir/report.json"
  "$py" lab/validation/stream_audit.py "$d" "$dir" "$key" --grouped > "$dir/audit.json"
done
for key in R8007_M8010_MS803 R8009_M8019_MS810; do
  dir="$room/$key-learned-full"
  "$py" lab/experiments/microphone_array/beam_timing.py "$d" "$dir" "$key" > "$dir/order.json"
  "$py" lab/experiments/microphone_array/beam_retime.py "$d" "$room" "$trim" "$key" > "$trim/$key-retimed.json"
  "$py" lab/experiments/microphone_array/beam_retime.py "$d" "$room" "$trim" "$key" --protect-spans > "$trim/$key-protected.json"
done
key=R8007_M8010_MS803
"$py" lab/experiments/microphone_array/beam_review.py "$d" "$room/$key-learned-full" "$key" 房租 堵车 五十个左右 停车位
```

`beam_vad.py` 将首路每两个 32 毫秒语音概率取均值。原自适应规则任一方向检出发言，或居中 5 帧内最高概率达到 0.35，就保留当前帧预测。仅录音末尾不足 64 毫秒的残帧沿用最后一个完整方向帧。全程的发言检测统计与按组解码后的成稿单独报告。复现时各轮使用新目录。

`beam_retime.py` 保留下发识别的波形和所有文字，仅收窄归属区间。默认在整组失去时间支持时恢复该组。`--protect-spans` 在组内逐段保护完全失去支持的区间。另按新起点重排计分，检查顺序变化。`beam_timing.py` 按参考稿顺序读取同人、文字相同且时间相交的匹配字所在的输出组序号。匹配数减去最长非递减子序列长度，就是这些固定匹配中无法同时按稿件顺序保留的最少字数。重复字可能另有对齐方式，该统计仅用于定位语序问题。

## 更多整会与回听起点检查

沿用上节的 `room`、`trim` 和模型变量。M8004 和 M8020 保持相同的分组与权重。全部整会用声学时间交集固定人和方向的映射，随后按人对齐原稿。标注句归一化后至少 6 字，且前 4 字连续对齐到同一输出组，才有可比较的组内位置。未找到的标注句保留在分母中，不计入时差分位数。匹配时不按时间误差筛选。

```bash
set -e
for key in R8001_M8004_MS801 R8009_M8020_MS810; do
  dir="$room/$key-learned-full"
  "$py" lab/experiments/dictation/detector_replay.py prepare "$d" "$room" learned --whole "$key"
  "${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$dir" "$large" > "$dir/decode.jsonl"
  "$py" lab/experiments/microphone_array/beam_transcript.py "$dir" --score "$d" "$key" > "$dir/report.json"
  "$py" lab/validation/stream_audit.py "$d" "$dir" "$key" --grouped > "$dir/audit.json"
  "$py" lab/experiments/microphone_array/beam_timing.py "$d" "$dir" "$key" > "$dir/order.json"
  "$py" lab/experiments/microphone_array/beam_retime.py "$d" "$room" "$trim" "$key" --protect-spans > "$trim/$key-protected.json"
done
for key in R8001_M8004_MS801 R8007_M8010_MS803 R8009_M8019_MS810 R8009_M8020_MS810; do
  dir="$room/$key-learned-full"
  "$py" lab/experiments/microphone_array/beam_seek.py "$d" "$dir" "$key" > "$dir/seek.json"
done
```

以原识别音频为回听范围。三种估计依次取组起点、按已识别字符序号占全组字数的比例在整段音频中插值、按同一比例只在有发言的区间内插值。误差取绝对值，从小到大取第 `ceil(0.95 × 已定位句数)` 个。前四字对齐只是开发检查，短句、关键事实和标注关键发言需单独验收。重复话语可能对齐到错误位置。

[Qwen3-ASR 技术报告](https://arxiv.org/abs/2601.21337v2)的强制对齐模型以 80 毫秒为时间单位预测词或字的起止位置。[上游实现](https://github.com/QwenLM/Qwen3-ASR)允许离线识别后单独做时间对齐。后续对照应冻结已识别原文，仅给对齐器原文及对应分路音频，保持相同的匹配分母。论文表 9 的平均绝对偏差与本项目起点误差 P95 口径不同。
