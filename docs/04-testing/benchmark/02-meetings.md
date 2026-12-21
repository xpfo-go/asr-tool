# 阵列、会议与语音边界

[返回总览](../04-benchmark.md) · 从仓库根目录执行，先按总览设置 Python 路径。

## 八通道远场发言恢复实验

仅在已有 AliMeeting 授权开发数据和本地 1.7B 8-bit 模型的评测环境运行。使用三个固定开发录音 R8001_M8004_MS801、R8007_M8010_MS803、R8009_M8018_MS809。原始压缩包来自 AliMeeting / Alibaba Speech Lab（CC BY-SA 4.0），校验压缩包、成员、参考和第 1 路单声道对照。不解出近讲耳麦或保留验收集。使用新目录防止混合历史结果。

```bash
set -e
d="$PWD/.cache/evaluation"
py="$d/eval-venv312/bin/python"
s="$d/spatial-new"
"$py" lab/experiments/microphone_array/spatial_meeting.py "$d" "$s"
spatial_decode() {
  /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
    "$d/mlx-audio-venv/bin/python" lab/experiments/microphone_array/spatial_decode.py \
    "$1" "$d/qwen3-asr-mlx-17/q8" > "$1/decode.jsonl"
}
spatial_batch() {
  local folder="$1"
  shift
  "$py" lab/experiments/microphone_array/spatial_meeting.py "$d" "$s" --prepare "$folder" "$@"
  spatial_decode "$folder"
  "$py" lab/experiments/microphone_array/spatial_score.py "$d" "$folder" "$@" > "$folder/scores.jsonl"
}
spatial_batch "$s/first"
spatial_batch "$s/more" --followup
"$py" lab/experiments/microphone_array/spatial_continuous.py "$d" "$s/continuous" --source "$s"
spatial_decode "$s/continuous"
"$py" lab/experiments/microphone_array/spatial_continuous.py "$d" "$s/continuous" > "$s/continuous/report.json"
```

**受控片段。** 以全员停顿超过 100 毫秒为界，保留 4 至 18 秒之间的发言组。按同一时刻最多 1、2、3 人发言分组，按达到该人数的累计时长降序，每场每组先取前两段，再取第 3 至 6 段。依赖人工标注选段和已知整场人数，两批来自同三场会议，只用于研究。分离器按整场的 512 毫秒音频块估计八路信号的两两相位差，聚类得到声源方向，选择方向最明确的块估计每个方向的空间协方差。对分离信号做维纳滤波、时频掩蔽和重叠相加。单声道和每个方向均用相同的模型、中文提示和解码参数。

**选择与回退。** 仅考虑有音频块与方向中心余弦相似度超过 0.4 的方向。两路归一化后各不少于 8 字且 Indel 相似度 ≥0.65 时，保留均方根音量较强的一路。剩余不足两路就回退第 1 路原音。该做法可能误删多人复述，保留各路原稿供复查。

**连续片段。** 使用前文三段连续会议原音，内部每 10 秒切窗，末尾不足 3 秒并入前窗。回退时将原音文本归入平均得分最高的方向。额外测试只保留方向得分超过 0.25 的块及前后各 256 毫秒上下文。每段只匹配一次方向与参考发言人，跨窗保持同一方向编号。声源数仍取自整场标注，空间模板利用全场音频。

**读数。** cpCER 按发言人分别拼接文本，以一对一排列取最小字符编辑距离。多出的一路全部计入插入，少一路计入删除。单声道对照只有一路，天然不具备归属能力。片段 cpCER 不能与普通 CER、说话人 DER 或整场归属验收等同。另按每路归一化文本统计连续 4 字组合的出现次数，按参考与输出次数的较小值计匹配，报告匹配数、参考总数及输出总数。该指标无需知道输出发言人，重复生成会拉低精确率。连续四字命中仍不能证明关键事实正确。

用相同参数做两项对照。受控片段增加时间限制时，分别执行 `spatial_batch "$s/gated" --gated` 和 `spatial_batch "$s/gated-more" --followup --gated`。另一组连续回放使用三个不同的开发录音和发言人。以下命令沿用前文变量与函数。

```bash
"$py" lab/experiments/microphone_array/spatial_meeting.py "$d" "$s/others" --other
continuous_batch() {
  local folder="$1" source_dir="$2" dataset="$3"
  shift 3
  "$py" lab/experiments/microphone_array/spatial_continuous.py "$d" "$folder" --source "$source_dir" $dataset "$@"
  spatial_decode "$folder"
  "$py" lab/experiments/microphone_array/spatial_continuous.py "$d" "$folder" $dataset > "$folder/report.json"
}
continuous_batch "$s/more" "$s/others" --other
continuous_batch "$s/auto" "$s" "" --estimate
continuous_batch "$s/auto-more" "$s/others" --other --estimate
continuous_batch "$s/energy" "$s" "" --estimate --energy-filter
continuous_batch "$s/energy-more" "$s/others" --other --estimate --energy-filter
```

`--estimate` 仅用于已知有多位发言人的场景。从两个方向开始逐一增加，最多六个。平均最佳余弦相似度增量小于 0.06 即停止。加上 `--energy-filter` 时，仅在选择方向个数时忽略均方根音量不超过全场中位数四分之一的块，选定后用全部音频重新聚类。阈值在观察开发数据后选择，不能视为独立人数验收。可在相同解码环境下给 `spatial_decode.py` 传 `--reuse 同模型旧目录/decode.jsonl`，仅复用文件名和模型标识一致、音频摘要相同的结果。若 WAV 头的创建时间变化，核对旧文件摘要和新旧两份解码后 float32 单声道 PCM，逐字节相同才复用。复用时不计速度。

连续回放的 `dominant` 将每个单声道窗口分给最强方向。`guarded` 使用整窗分离音频和重复检测。`restricted` 增加方向有效时间限制。`nested` 再检查长度不同的重复文本，若较短的至少 12 字且其中至少 80% 在较长文本中按序出现，则保留音量更强的一路。`combined` 在整窗重复检测回退时也直接用单声道。比较归属时统一使用 `dominant` 对照。无声源方向的纯单声道 `mono` 仅供诊断。

## 八通道整场转写与时间线

沿用上节的环境和已解出的开发录音。固定窗整场模式只保存原音对照与限制时间后的分离轨，省略未限制的分离轨。最后不足一个 512 毫秒块的原音沿用末块方向得分，采样全部保留。每场固定一次方向对应，参考句按起点归入分钟区间。每分钟只比较全场对齐后的正确字符数，不为每分钟重新配对。插入单独计入全场 cpCER。

```bash
key=R8009_M8019_MS810
out="$s/whole-8019"
"$py" lab/experiments/microphone_array/spatial_continuous.py "$d" "$out" --source "$s/others" --estimate --energy-filter --whole "$key"
spatial_decode "$out"
"$py" lab/experiments/microphone_array/spatial_continuous.py "$d" "$out" --whole "$key" > "$out/report.json"
"$py" lab/validation/stream_audit.py "$d" "$out" "$key" > "$out/audit.json"
```

时间线单独按整场、零容差、计重叠计算 DER。使用八通道的声源方向得分和每 64 毫秒分离轨均方根音量。对每路做 3 帧平滑并按各自第 95 百分位归一化。保留超过 0.18 且超过当前最强路 60% 的帧。要求方向得分超过 0.05，若未经平滑的相对音量超过当帧最强路的 80%，则允许方向得分超过 −0.15。向两侧各扩展 3 帧。若各路对数音量的两两相关系数中位数大于 0.7，则只用方向得分超过 0.25 的块，填补一个块的内部中断。该规则由前三场开发数据选取。下面的 `--verify` 要求自有逐区间积分方法与 pyannote 的 DER、漏检、误报、混淆及参考发言总时长分别一致。

```bash
activity_batch() {
  local src="$1" dir="$2"
  shift 2
  "$py" lab/experiments/microphone_array/spatial_activity.py "$d" "$dir" "$@" > "$dir/activity.jsonl"
  "$py" lab/experiments/microphone_array/beam_levels.py "$d" "$src" "$dir" "$@"
  "$py" lab/experiments/microphone_array/beam_activity.py "$d" "$dir" "$@" --adaptive --setting .18 .6 3 --verify > "$dir/adaptive.jsonl"
}
activity_batch "$s" "$s/energy"
activity_batch "$s/others" "$s/energy-more" --other
```

按发言分段的离线原型无需标注即可准备音轨、解码和汇总。把同方向间隔不超过 0.95 秒的短发言合为一组，最长 14 秒。若没有其他方向活动，保留第 1 路原音，否则使用对应方向分离轨。组内保留原始采样时钟和有效区间。只在评分时使用开发录音标注。空文字组不计入有稿时间线，组内的逐字归属和起始时间还需单独验证。

```bash
folder="$s/groups-8019"
"$py" lab/experiments/microphone_array/beam_transcript.py "$folder" --prepare "$s/others/$key.wav"
spatial_decode "$folder"
"$py" lab/experiments/microphone_array/beam_transcript.py "$folder" > "$folder/transcript.json"
"$py" lab/experiments/microphone_array/beam_transcript.py "$folder" --score "$d" "$key" > "$folder/report.json"
"$py" lab/validation/stream_audit.py "$d" "$folder" "$key" --grouped > "$folder/audit.json"
```

`joint` 只按标注句与方向活动区间的交集时长做一次全场最优匹配，不使用文字选对应关系。随后统计相同方向中全文字符对齐相等的字数，再单列所在发言组与标注句在时间上相交的字数。不能代替逐词时间戳、事实和观点归属检查。普通原稿 CER 按发言组起点排序后整篇计算。分路 cpCER 允许各人独立成稿。两者都需要报告。

## 单声道双路分离对照

沿用前面的 36 个开发片段和同一个 1.7B 模型。只读取已固定的单声道原音。MossFormer2 使用已有的 ModelScope 1.30.0、PyTorch 2.9.1 环境、[固定权重](../../07-research/experiments/10-overlap.md#mossformer2-two-speaker-separation-smoke-test-2026-12-17)与禁网 CPU 推理。先保留 16 kHz 对照，再生成经 8 kHz 往返的混合音对照。两条分离轨在归一化前记录峰值，独立缩放到峰值 0.5 后重采样为 16 kHz。按旧实验的规则，若弱路峰值小于强路 10%，或有一路没有文本，直接返回 16 kHz 原稿。其余情况检查两路文字重复，重复时也返回原稿。原始结果均保留用于诊断。

```bash
mono="$d/mono-new"
"$py" lab/experiments/meetings/mono_separation.py prepare "$d" "$mono"
/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  "$d/mossformer2-venv/bin/python" lab/experiments/meetings/mono_separation.py separate "$d" "$mono"
spatial_decode "$mono"
"$py" lab/experiments/meetings/mono_separation.py score "$d" "$mono" > "$mono/report.json"
```

`original` 和 `narrow` 均只输出一路。`both` 强制两路，`gate` 按上述规则回退。在首批结果上提出的 `conservative` 还要求原稿归一化后至少 8 字，且不存在单路和原稿的最长公共子序列覆盖原稿 80% 或以上，否则回退。换新目录，在 `prepare` 和 `score` 两条命令末尾加 `--other`，中间分离和解码命令保持不变，可复现另三场的 14 段。每段以所有输出和参考发言人一对一最优配对。双路模型无法独立交付同时发言的第三人。片段边界和分组依赖标注，不能推出真实会议全场分离效果。

抽查原稿时可按参考短语列出标注区间、按全场活动时长匹配的方向，以及所有时间相交的识别组。保留缺失和误归候选，避免只查找识别正确的窗口。例如在八通道发言分段结果上运行下列命令。

```bash
"$py" lab/experiments/microphone_array/beam_review.py "$d" "$s/groups-8019" R8009_M8019_MS810 世界一家亲 让你更好的懂我 不选周末
"$py" lab/experiments/microphone_array/beam_review.py "$d" "$s/groups-8010" R8007_M8010_MS803 房租 堵车 五十个左右 停车位
```

参考句和输出发言组的粒度不同，输出组可以同时覆盖多句，不能按字符串出现次数统计事实正确率。第二个命令需要先按照同一发言分段流程，改用 `$s/R8007_M8010_MS803.wav` 生成 `$s/groups-8010`。

## 八通道独立试稿

沿用前面的评测环境、MLX 环境和已验证的本地模型。输入为 16 kHz、八路同步麦克风、位置稳定的多人录音。至少需要 8.192 秒，并且有足够的有效声音。短录音容易多估声源，有可靠信息时可加 `--directions 2` 至 `--directions 6`。输出为新建文件。组内 `regions` 是原音中的活动区间，方向编号只在本录音内有效。所有组都需要复核。计分只取各组的文字，排除展示用方向前缀。

```bash
/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  "$py" lab/experiments/microphone_array/array_draft.py /path/to/array.wav \
  --python "$d/mlx-audio-venv/bin/python" --model "$d/qwen3-asr-mlx-17/q8" \
  -o /path/to/new-draft.json
```

## 单声道整场基线与插话切分复现

用同一模型从第 1 路连续原声计算普通 CER。下例随后读取上文分组流程生成的 M8010 整场目录。该场原始八通道文件位于 `$s/$key.wav`。切分实验复用相同波形，对至少 320 毫秒的停顿，要求两侧各有至少 1.5 秒，且有另一路在本组开始后加入并在停顿中活动。只重新识别发生拆分的组。新目录对未拆分音轨使用符号链接，需保留原目录。

```bash
key=R8007_M8010_MS803
ctl="$s/control-8010"
"$py" lab/experiments/meetings/mono_control.py "$d" "$key" "$ctl" --prepare
spatial_decode "$ctl"
"$py" lab/experiments/meetings/mono_control.py "$d" "$key" "$ctl" > "$ctl/report.json"

src="$s/groups-8010"
out="$s/pauses-8010"
"$py" lab/experiments/microphone_array/beam_pauses.py "$src" "$out"
/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  "$d/mlx-audio-venv/bin/python" lab/experiments/microphone_array/spatial_decode.py \
  "$out" "$d/qwen3-asr-mlx-17/q8" --reuse "$out/reuse.jsonl" > "$out/decode.jsonl"
"$py" lab/experiments/microphone_array/beam_transcript.py "$out" --score "$d" "$key" > "$out/report.json"
"$py" lab/experiments/microphone_array/beam_pauses.py "$src" "$out" --score-unchanged "$d" "$key" > "$out/unchanged.json"
```

最后一项仅接受拆分前后归一化字符完全相同的组，用于估算改变交错顺序的影响。此条件忽略部分标点，不保证含义不变。两种拆分都未启用。

## 普通话切窗与参考稿核对

沿用 MLX 禁网命令，选择 `--cases 'fleurs-cmn-*-replay-dev'`，60 秒、自动语言、关闭说话人。1.7B 使用 `--candidate qwen3-mlx-1.7b-8bit --model-dir "$d/qwen3-asr-mlx-17/q8"`。每种配置独立标签。固定窗不加参数，`--pause-aware` 在最后 4 秒找最后一个持续 200 毫秒的低能量区间，实验参数 `--longest-pause` 从最后 8 秒找至少 200 毫秒的最长低能量区间，等长取较晚者。两者互斥。选中区间的中点作为切点，覆盖所有原始采样。未检测到合适区间时按固定上限切分。

```bash
"$py" lab/datasets/mandarin_cuts.py "$d/quality-large-mandarin-v2" \
  "$d/quality-large-pause-mandarin" "$d/cases" > "$d/cuts-quality-large-pause-mandarin.json"
"$py" lab/datasets/mandarin_cuts.py "$d/quality-final-mandarin" \
  "$d/quality-q8-longest-mandarin" "$d/cases" --longest-pause > "$d/cuts-quality-q8-longest-mandarin.json"
```

按整条回放做一次字符对齐，插入计入其后片段，末尾插入计入最后一段。切点在片段内部才计作切开。多种等价对齐可能改变局部归因。参考片段分组先取含英文字母的片段，剩下的再分有无阿拉伯数字。逐字符删除与替换按参考字符分类，插入单列输出字符类别。`names_for_review` 列出括号内纯拉丁字母和空格的内容，仅用于回听。保留所有原始字符和分母。用原始标注时间回听，不能批量删括号内容或凭读法反推标准外文拼写。

本轮回听后的敏感性分析可用 `"$py" lab/experiments/recognition/mandarin_listening.py "$d/quality-large-pause-mandarin" "$d/cases"` 复现。脚本固定本次 18 条参考清单的摘要及 5 处单独朗读记录，在内存中排除其余 58 处未听到单独朗读的括号外文。保留混合说明、数字和实际识别输出。该结果仅作开发诊断，独立验收仍需逐字听录。

## 实时历史音频和前文续写对照

沿用连续会议的三个原音片段和环境变量。以下命令只读取本机已准备的模型与音频。第一项按 2、4、6 秒上限尝试前一段加当前段的联合识别，比较相同起止位置。第二项每 2 秒更新，定期清空前文。对同一轮内相同前缀和音频只解码一次。累计时间包含复用项的原始计时，不能当作实际交付延迟。用 MLX Audio 0.6.12 的内部接口，只在评测环境运行。

```bash
local_probe() {
  /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
    "$d/mlx-audio-venv/bin/python" "lab/experiments/dictation/$1.py" "$clips" "$d/qwen3-asr-mlx-17/q8" "${@:2}"
}
local_probe endpoint_context > "$d/endpoint-context.jsonl"
"$py" lab/experiments/recognition/context_score.py "$clips" "$d/endpoint-context.jsonl"
local_probe rollback_probe --reset 10 --warmup 2 > "$d/rollback-test.jsonl"
local_probe rollback_probe --reset 30 --warmup 4 > "$d/rollback-30.jsonl"
local_probe rollback_probe --reset 30 --warmup 4 --refresh-final > "$d/rollback-refresh.jsonl"
for n in test 30 refresh; do
  "$py" lab/experiments/dictation/rollback_score.py "$clips" "$d/rollback-$n.jsonl" > "$d/rollback-$n.json"
done
```

原速回放沿用 `mlx_live_probe.py`，每组使用独立空日志目录。共同参数为 `--first-frames 5 --second-frames 4 --final-language Chinese --max-preview-lag-ms 160 --adaptive --quiet-frames 4 --soft-limit`。两秒试验使用 `--max-seconds 2`，分别关闭和开启 `--use-context`。仅当前一段至少有四个字母或数字类字符（含汉字），且联合识别完整重现前文并保留非空后文时取后文。否则仅识别当前段。六秒预览试验使用 `--max-seconds 6 --language Chinese`，分别设 `--preview-rollback 0` 和 `--preview-rollback 5`。前两次预览都重算，之后可保留前文并回退末尾指定数量的 token。端点仍独立解码整个当前段，不沿用预览文字。

在 `endpoint_probe.py --screen --soft-limit` 基础上加入 `--relative-pause` 可复测相对音量下降触发提前结束。上述预筛、回放均按连续会议章节评分。[研究依据与结果](../../07-research/experiments/14-array.md#published-approaches-and-local-mlx-continuation-2026-12-18)

## 原生连续会议对照

沿用三段原音。使用已配置的 CMake 构建目录和本机已有的 Whisper、双语 Zipformer 模型。日志目录须新建。核对原音及日志摘要，重新识别时保留原生端点，拒绝遗漏和重叠。原生回放等待所有复核结束。Qwen 只重算文字，其限时匹配数假设零计算耗时。

```bash
build="$d/native-candidate-build"
m="$HOME/.cache/whisper"
logs="$d/live-natural-native"
mkdir "$logs" || exit 1
cmake --build "$build" --target live_replay_candidate -j 4 || exit 1
for wav in "$clips"/*.wav; do
  /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
    "$build/live_replay_candidate" "$wav" -m "$m" \
    --stream-model-dir "$m/streaming-zipformer-bilingual-zh-en-2023-02-20" \
    -o "$logs/$(basename "$wav" .wav).jsonl" || exit 1
done
/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  "$d/mlx-audio-venv/bin/python" lab/experiments/dictation/native_endpoint_control.py \
  "$clips" "$logs" "$d/qwen3-asr-mlx-17/q8" > "$logs/control.jsonl" || exit 1
"$py" lab/metrics/native_meeting_score.py "$clips" "$logs" --control "$logs/control.jsonl"
```

## 实时短分段与历史原音

从项目目录执行。以下命令使用上一节相同的模型和解释器。每个条件新建日志目录。首批沿用 3 个片段，第二批使用 `--other` 另取 M8011、M8019、M8020 的连续开头。每次独立运行只使用同一批，清空历史后再处理下一份录音。上限 1.6 秒，320 毫秒低音量可提前结束。仅定稿使用历史时设置 `--history 3`，预览也使用历史时追加 `--history-preview`。空后缀回退到当前段独立识别。两组均关闭说话人和整理。

```bash
d="$PWD/.cache/evaluation"
py="$d/eval-venv312/bin/python"
for group in natural other; do
  flag=()
  if [ "$group" = other ]; then flag=(--other); fi
  clips="$d/live-$group-input"
  if [ ! -d "$clips" ]; then
    "$py" lab/benchmarks/continuous_replay.py "$clips" "${flag[@]}" || exit 1
  fi
  for mode in history0 history3 histpreview; do
    opts=()
    if [ "$mode" != history0 ]; then opts=(--history 3); fi
    if [ "$mode" = histpreview ]; then opts+=(--history-preview); fi
    logs="$d/live-$group-$mode"
    mkdir "$logs" || exit 1
    for wav in "$clips"/*.wav; do
      /usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
        "$d/mlx-audio-venv/bin/python" lab/experiments/dictation/mlx_live_probe.py "$wav" \
        --model-dir "$d/qwen3-asr-mlx-17/q8" --first-frames 5 --second-frames 4 \
        --language Chinese --final-language Chinese --max-preview-lag-ms 160 \
        --adaptive --quiet-frames 4 --max-seconds 1.6 "${opts[@]}" \
        > "$logs/$(basename "$wav" .wav).jsonl" || exit 1
    done
    "$py" lab/validation/onset_audit.py "$clips" "$logs" "${flag[@]}" > "$logs/onsets.json" || exit 1
  done
done
```

`ends_late_by_cut` 表示在最后覆盖标注句的音频切点处已超过 2 秒，`ends_late_after_cut` 表示切点尚未超时但最终交付超时。两项均仅统计有文字覆盖的标注句。另报未覆盖句。各分量的 P95 不能相加。开头检查先对齐全文，再要求标注开头两个字连续匹配（单字句取一个字），其定稿音频与标注时间相交，且字符及此前缀在开口后 1 秒内出现并保持到定稿。保留语气词、重叠和遗漏。此指标可受重复和语序影响，仅作诊断。

1.28 秒实验把上述命令的 `--first-frames 5 --second-frames 4` 改为 `--first-frames 4 --second-frames 3`，上限改为 `--max-seconds 1.28`，新目录分别为 `shortcontrol`（无历史）、`histfast`（`--history 3 --history-preview`）。各次评分核对相同音频摘要、同一组设置和完整时间覆盖。对照必须保留相同的预览间隔和切点。标注中另一位发言人已在开口时发言的情况标记为 `overlap_at_start`，仅供事后分析。
