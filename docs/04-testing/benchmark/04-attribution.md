# 强制对齐、弱发言与说话人归属

[返回总览](../04-benchmark.md) · 从仓库根目录执行，先按总览设置 Python 路径。

## 离线强制对齐与插话顺序

在 Apple Silicon 上使用 [MLX 社区 8-bit 对齐模型](https://modelscope.cn/models/mlx-community/Qwen3-ForcedAligner-0.6B-8bit)，模型卡标注 Apache-2.0。测试版本为 `998b617c695f61865d444c62051fe51030acef6f`，权重 SHA-256 为 `be19ef8ac4326d032e7673342930b14c2df30bd68c1632493b0f563e30829f91`。将下列文件放在独立目录，加载前校验全部九个文件的组合摘要。使用与上文相同的 MLX Python 及禁网执行方式。本机版本为 mlx-audio 0.6.12、mlx 0.32.5、transformers 5.27.1。

```text
chat_template.json
config.json
generation_config.json
merges.txt
model.safetensors
model.safetensors.index.json
preprocessor_config.json
tokenizer_config.json
vocab.json
```

在[八通道独立试稿](02-meetings.md#八通道独立试稿)的命令后加 `--align-model /path/to/forced-aligner-8bit` 即可输出可选的 `playback.segments`。序号 `segment` 从 0 开始，与原稿 `segments` 一一对应。时间单位为相对整个原文件的秒。若整次对齐失败，原稿仍可用，`playback.status` 为 `unavailable`。单组结果无效时对应组为 `window_only`。时间仅用于提示回听位置。该试稿入口使用原有的自适应活动检测，下面的研究则复用按房间训练的发言组。

下例沿用上文整场输入。已生成的 4 场直接使用原有的 `groups.json`、WAV、`decode.jsonl`、`report.json` 及 `seek.json`。另两场 M8018、M8011 也用相同步骤生成整会文件，以下循环对已有目录只检查文件。全程不重写原稿。

```bash
set -e
align=/path/to/forced-aligner-8bit
work=$(mktemp -d "$d/forced.XXXXXXXX")
keys=(R8009_M8019_MS810 R8007_M8010_MS803 R8001_M8004_MS801 R8009_M8020_MS810 R8009_M8018_MS809 R8007_M8011_MS806)
dirs=()
for key in "${keys[@]}"; do
  dir="$room/$key-learned-full"
  if [ ! -e "$dir" ]; then
    "$py" lab/experiments/dictation/detector_replay.py prepare "$d" "$room" learned --whole "$key"
    "${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$dir" "$large" > "$dir/decode.jsonl"
    "$py" lab/experiments/microphone_array/beam_transcript.py "$dir" --score "$d" "$key" > "$dir/report.json"
    "$py" lab/validation/stream_audit.py "$d" "$dir" "$key" --grouped > "$dir/audit.json"
    "$py" lab/experiments/microphone_array/beam_timing.py "$d" "$dir" "$key" > "$dir/order.json"
    "$py" lab/experiments/microphone_array/beam_retime.py "$d" "$room" "$trim" "$key" --protect-spans > "$trim/$key-protected.json"
    "$py" lab/experiments/microphone_array/beam_seek.py "$d" "$dir" "$key" > "$dir/seek.json"
  fi
  for file in groups.json decode.jsonl report.json seek.json; do test -s "$dir/$file"; done
  dirs+=("$dir")
done
"${offline[@]}" "$mlx" lab/experiments/microphone_array/beam_align.py "$align" "$work/raw" "${dirs[@]}"
"$py" lab/experiments/microphone_array/beam_align_score.py "$d" "$room" "$work/raw" "${keys[@]}" > "$work/score.json"
"$py" lab/experiments/microphone_array/beam_interleave.py "$d" "$room" "$work/raw" "${keys[@]}" > "$work/order.jsonl"
"$py" lab/experiments/microphone_array/beam_words.py "$d" "$room" "$work/raw" "${keys[@]}" > "$work/words.jsonl"
```

推理时只提供已识别的分路音频和原稿，固定中文提示。按音频及解码日志摘要校验，每组严格对应原有文本，不能丢弃未能对齐的句子。每个输出词对应的多个字符共享词起点。若文本不符、时间倒序、起点越界，或末尾超出音频一个时间步以上，整组回听评分退回原先的线性插值。试稿中对此类组仅提供原有区间。检查所有已定位句与 `seek.json` 逐条相同，保留未匹配分母。

顺序对照按各组首字时间排序，或在另一方向已开始时，将当前组在标点处断开重排。相邻两字起点间隔至少 480、720 或 1000 毫秒，左右至少各 3 个归一化字符。另测不要求标点的对照。每个方向重新拼接后必须与原文完全一致。只用于分析。

归属对照在同组内部合并前词结束到下词开始间隔不超过 560 或 960 毫秒的词，首尾各补 80 毫秒并限制在原音频组内。对齐无效时沿用原方向活动区间。按实际采样点算零宽限含重叠 DER，同时要求按人和按组起点两种文本计分均不变。仅改变时间线，不把排序和归属两个实验的最优结果拼在一起。

下列两项分别检查参考切分的影响、同一成稿的字错和归属。第一项仅为诊断，合并同一标注说话人前句结束与后句开头完全相等的连续标注，再按首句起点排列，不影响正式计分。第二项完全沿用原标注，按估计方向数选择规则。双方向使用 560 毫秒词间停顿和标点处 480 毫秒相邻字起点间隔的切分。四方向使用 960 毫秒词间停顿，整组按首字起点排序。按下段首字起点分配拆分前的发言区间，确保总时长和每个方向的原字均不变。相对原输入，每个新段仍能查到原组编号。分路和排序方案只用于评测，未用于默认原稿。

```bash
"$py" lab/experiments/microphone_array/beam_reference_order.py "$d" "$room" "$work/raw" "${keys[@]}" > "$work/sensitivity.jsonl"
"$py" lab/experiments/microphone_array/beam_combined.py "$d" "$room" "$work/raw" "${keys[@]}" > "$work/combined.jsonl"
```

## 归属边界与回听误差复核

沿用上节六场解码文件和对齐日志。以下命令使用 Bash。若分批对齐，把每场的 `$key-learned-full.jsonl` 软链接到同一空目录，并将 `pred` 指向它。所有预测都要通过原音频、路径和解码摘要校验。无效组保持原区间。

```bash
set -e
pred="$work/raw"
two=(R8009_M8018_MS809 R8009_M8019_MS810 R8009_M8020_MS810)
four=(R8001_M8004_MS801 R8007_M8010_MS803 R8007_M8011_MS806)
keys=("${two[@]}" "${four[@]}")
"$py" lab/experiments/microphone_array/beam_seek_tail.py "$d" "$room" "$pred" "${keys[@]}" > "$work/tail.json"
"$py" lab/experiments/microphone_array/beam_misses.py "$d" "$room" "$trim" "$pred" "${keys[@]}" > "$work/exact-miss.jsonl"
"$py" lab/experiments/microphone_array/beam_combined.py "$d" "$room" "$pred" "${keys[@]}" --context-ms 160 160 > "$work/even.jsonl"
"$py" lab/experiments/microphone_array/beam_combined.py "$d" "$room" "$pred" "${two[@]}" --context-ms 240 160 > "$work/skew.jsonl"
"$py" lab/experiments/microphone_array/beam_combined.py "$d" "$room" "$pred" "${four[@]}" --context-ms 80 240 >> "$work/skew.jsonl"
```

- `beam_misses.py` 在所有参考和预测边界上按采样点计算人数缺口，分别累计新增和恢复的发言人秒。漏报只看人数，错归另计。归属边界扩展在原音频组内进行，相接或相交时合并，保持每路原字和顺序。对照零宽限含重叠 DER 的漏报分量。
- `beam_seek_tail.py` 按 `seek.json` 逐句复核旧分母和插值基线。若最后一词正好从组末开始，且全文一致、其余时间有效，只检查有效前缀，越界词不提供时间。第二项探针用连续四字起点减去字序号乘 160 毫秒，取中位数。仅在中位数比首字晚超过 800 毫秒且最后两个相邻间隔各不超过 480 毫秒时试用。同步报告绝对误差 P95、超过 1 秒及晚播超过 400 毫秒的句数。均不用于产品。

## 四人组内声音恢复与跨方向重复检查

沿用上节变量和方向得分。下例只处理三场四人会。先在原组内部恢复声音，用原衰减曲线逐样本验证能还原旧 WAV。连续组复用禁网解码结果。用独立目录存放恢复稿和选择稿，保留原音频、日志和模型。选择环节不读取参考标注。若恢复版新增的连续四字也出现在时间相交的另一方向原组中，整组保留旧版。组间相交按各组首尾时间判断。选择时保留对应的音频、识别结果和对齐记录。

```bash
set -e
c=$(mktemp -d "$d/restore.XXXXXXXX")
g="$c/guard"
e="$c/extend"
mkdir "$g" "$e"
score_beam_folder() {
  local folder="$1" key="$2"
  "$py" lab/experiments/microphone_array/beam_transcript.py "$folder" --score "$d" "$key" > "$folder/report.json"
  "$py" lab/validation/stream_audit.py "$d" "$folder" "$key" --grouped > "$folder/audit.json"
  "$py" lab/experiments/microphone_array/beam_seek.py "$d" "$folder" "$key" > "$folder/seek.json"
}
set_beam_source() {
  src="$d/spatial-dev"
  grid="$src/energy"
  if [[ "$1" == R8007_M8011* ]]; then grid="$src/energy-more"; src="$src/others"; fi
}
dirs=()
for key in "${four[@]}"; do
  set_beam_source "$key"
  original="$room/$key-learned-full"
  "$py" lab/experiments/microphone_array/beam_context.py "$src/$key.wav" "$grid/$key.npy" "$original" "$c/$key"
  "${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$c/$key" "$large" --reuse "$original/decode.jsonl" > "$c/$key/decode.jsonl"
  score_beam_folder "$c/$key" "$key"
  dirs+=("$c/$key")
done
"${offline[@]}" "$mlx" lab/experiments/microphone_array/beam_align.py "$align" "$c/raw" "${dirs[@]}"
"$py" lab/experiments/microphone_array/beam_combined.py "$d" "$c" "$c/raw" "${four[@]}" --suffix "" > "$c/combined.jsonl"
for key in "${four[@]}"; do
  "$py" lab/experiments/microphone_array/beam_guard.py "$room/$key-learned-full" "$c/$key" "$pred" "$c/raw" "$g/$key"
  score_beam_folder "$g/$key" "$key"
done
"$py" lab/experiments/microphone_array/beam_combined.py "$d" "$g" "$g" "${four[@]}" --suffix "" > "$g/combined.jsonl"
"$py" lab/experiments/microphone_array/beam_combined.py "$d" "$g" "$g" "${four[@]}" --suffix "" --context-ms 80 240 > "$g/skew.jsonl"
```

进一步测试尾音缺失。最后一字起点距组尾不超过 160 毫秒时，附加最多 640 毫秒的同方向分离音频。保留原组全部采样点，遇到同方向下一组或文件末尾即停止。对齐失败的组不扩展。原始组起点、首字排序、按人拼接和时间受限计分分开报告。

```bash
dirs=()
for key in "${four[@]}"; do
  set_beam_source "$key"
  "$py" lab/experiments/microphone_array/beam_extend.py "$src/$key.wav" "$grid/$key.npy" "$g/$key" "$g/$key.jsonl" "$e/$key"
  "${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$e/$key" "$large" --reuse "$g/$key/decode.jsonl" > "$e/$key/decode.jsonl"
  score_beam_folder "$e/$key" "$key"
  dirs+=("$e/$key")
done
"${offline[@]}" "$mlx" lab/experiments/microphone_array/beam_align.py "$align" "$e/raw" "${dirs[@]}"
"$py" lab/experiments/microphone_array/beam_combined.py "$d" "$e" "$e/raw" "${four[@]}" --suffix "" > "$e/combined.jsonl"
for key in "${four[@]}"; do
  "$py" lab/experiments/microphone_array/beam_timed_text.py "$d" "$room/$key-learned-full" "$pred/$key-learned-full.jsonl" "$key" >> "$c/baseline-timed.jsonl"
  "$py" lab/experiments/microphone_array/beam_timed_text.py "$d" "$g/$key" "$g/$key.jsonl" "$key" >> "$c/guard-timed.jsonl"
  "$py" lab/experiments/microphone_array/beam_timed_text.py "$d" "$e/$key" "$e/raw/$key.jsonl" "$key" >> "$c/extend-timed.jsonl"
done
```

采用 [MeetEval 0.4.3](https://github.com/fgnt/meeteval) 的时间受限全局说话人匹配方法，按归一化字符计分。参考稿在每条标注区间内按字符均分时间，假设稿取强制对齐字起点，失败时用原组内均分区间的中点。分别给预测点前后 1 秒、5 秒的容差。参考稿缺乏逐字实测时间，结果只反映对时间限制的敏感程度。正式 CER 仍按时间顺序对完整原稿计分，DER 不加时间宽限。

用附加片段各方向的均方根振幅筛选。文字不变的保留原组。文字改变时，要求该方向至少达到其余最响方向的 0.5 倍，并检查与相交方向的新增连续四字。验证原采样点及附加段能逐样本复现。用 `--threshold` 可在新目录中复核 0、0.25、0.5、1.0 四个开发对照。下例固定 0.5。

```bash
v="$c/gate"
mkdir "$v"
for key in "${four[@]}"; do
  set_beam_source "$key"
  "$py" lab/experiments/microphone_array/beam_tail_gate.py "$src/$key.wav" "$grid/$key.npy" "$g/$key" "$e/$key" "$e/raw" "$v/$key"
  score_beam_folder "$v/$key" "$key"
  "$py" lab/experiments/microphone_array/beam_timed_text.py "$d" "$v/$key" "$v/$key.jsonl" "$key" >> "$c/gate-timed.jsonl"
done
"$py" lab/experiments/microphone_array/beam_combined.py "$d" "$v" "$v" "${four[@]}" --suffix "" > "$v/combined.jsonl"
```

最终开发对照固定双方向使用原稿和前后各 160 毫秒，四方向使用两次筛选后的原稿和前 80、后 240 毫秒。将每场原字、排序和时间线放在同一输出上计分。汇总按参考字数和发言人秒加权。回听只看 `seek.forced`，另外两种起点为诊断。原稿和筛选稿都需要各自的 `seek.json`。

```bash
"$py" lab/experiments/microphone_array/beam_candidate.py "$d" "$room" "$pred" "$v" --original "${two[@]}" --changed "${four[@]}" > "$c/candidate.json"
```

## 否定词改动回查

将两次筛选稿与最早的原始分路稿比较。对归一化字符做编辑对齐，原稿中的“不没未无别非勿莫否”若被删除或替换，记录位置，并在对照版回退整组。此规则会误报“非常”等词，也发现不了原稿本来就漏掉的否定。只作为开发检查。复用上节输入。

```bash
n="$c/negation"
mkdir "$n"
for key in "${four[@]}"; do
  "$py" lab/experiments/microphone_array/beam_negation.py "$room/$key-learned-full" "$v/$key" "$pred" "$n/$key"
  score_beam_folder "$n/$key" "$key"
done
"$py" lab/experiments/microphone_array/beam_candidate.py "$d" "$room" "$pred" "$n" --original "${two[@]}" --changed "${four[@]}" > "$c/negation.json"
```

## 四方向插话阅读视图

[八通道试稿](02-meetings.md#八通道独立试稿)可以显式开启阅读视图。适用范围为四个固定声源，16 kHz 同步八通道。保留主稿、分段和回听索引，增加 `reading.text` 和 `reading.pieces`。下例已知方向数为四。未知时可省略 `--directions` 让程序估计，估计结果不等于四或对齐不可用时仍保存主稿，`reading.status` 为 `unavailable`。

```bash
"${offline[@]}" "$py" lab/experiments/microphone_array/array_draft.py /path/to/array.wav \
  --python "$mlx" --model "$large" --align-model "$align" --directions 4 \
  --reading-view -o /path/to/new-reading.json
```

各片段的 `segment` 是原始 `segments` 从零开始的索引。`begin` 到 `stop` 是原组文本中的 Python 字符下标，左闭右开，包含原标点。`start` 是全文件秒数，只作回听提示。对齐失败时沿用原组起点。遇到中文句号、感叹号、问号、逗号或分号，若前词结束与后词开始相隔至少 960 毫秒且两侧各至少两个归一化字符，则允许切开。按首字时间稳定排序，若中间没有其他组插话就恢复完整组。不得改写同方向任何原字。

整会复核沿用上节的否定词保护稿 `n`。该稿使用按房间留出的发言检测和多轮重解码，独立试稿使用原有自适应检测和一次识别。两者共享阅读排序代码，不能把整会结果当作独立试稿的准确率。双人组仍沿用原有配置。下列命令在同一批四人会的三版原稿上比较整组和六档停顿。只用否定词保护稿做六场汇总。

```bash
set -e
o=$(mktemp -d "$d/order.XXXXXXXX")
"$py" lab/experiments/microphone_array/beam_order_audit.py "$d" "$room" "$pred" "${four[@]}" --suffix=-learned-full > "$o/masked.jsonl"
"$py" lab/experiments/microphone_array/beam_order_audit.py "$d" "$c" "$c/raw" "${four[@]}" > "$o/restored.jsonl"
"$py" lab/experiments/microphone_array/beam_order_audit.py "$d" "$n" "$n" "${four[@]}" > "$o/pairs.jsonl"
"$py" lab/experiments/microphone_array/beam_candidate.py "$d" "$room" "$pred" "$n" --original "${two[@]}" --changed "${four[@]}" --pause-ms 960 > "$o/order.json"
```

`order_conflicts` 统计固定的同方向且时间相交的匹配字中，至少要移去多少个，剩下的才能符合标注顺序。`crossings` 另按标注发言和交付片段的对应关系去重。两条对应关系先后相反时计一对。先发言的标注另有更早或同位置的输出片段时记为拆分，靠前的输出片段另有更早或同位置的标注时记为合并，兼有两种现象时单列。两项统计单位不同，都不能直接从 CER 中扣除。

## 连接已有活动的弱发言

重复按房间留出训练。在全部方向的 64 毫秒帧上计算模型概率，沿时间做三帧中值滤波。先验证 0.5 阈值能完全重建旧的活动矩阵。在同一方向上，尝试只接纳与原活动连续相接的低阈值片段。另做全局放宽阈值的对照。三个四人会议均检查检测误差。只对 M8004 的 0.30 连续扩展做整会解码，不把新结果混入上节六场成绩。保持原来的组内音频衰减，未叠加多轮恢复。

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
growth="$o/growth"
"$py" lab/experiments/microphone_array/beam_growth.py "$d" "$room" "$growth" "${four[@]}" > "$o/activity.jsonl"
mv "$o/activity.jsonl" "$growth/"
key=R8001_M8004_MS801
"$py" lab/experiments/microphone_array/beam_growth.py "$d" "$room" "$growth" "$key" --prepare 0.30
dir="$growth/$key"
"${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$dir" "$large" > "$dir/decode.jsonl"
score_beam_folder "$dir" "$key"
"${offline[@]}" "$mlx" lab/experiments/microphone_array/beam_align.py "$align" "$growth/raw" "$dir"
"$py" lab/experiments/microphone_array/beam_combined.py "$d" "$growth" "$growth/raw" "$key" --suffix "" --context-ms 80 240 --pause-ms 960 > "$o/weak-combined.json"
"$py" lab/experiments/microphone_array/beam_combined.py "$d" "$room" "$pred" "$key" --context-ms 80 240 --pause-ms 960 > "$o/old-combined.json"
"$py" lab/experiments/microphone_array/beam_order_audit.py "$d" "$growth" "$growth/raw" "$key" > "$o/weak.jsonl"
"$py" lab/experiments/microphone_array/beam_review.py "$d" "$dir" "$key" 电商 不会的
```

## 按方向扩展弱发言

沿用[四人组内声音恢复与跨方向重复检查](#四人组内声音恢复与跨方向重复检查)的函数和上文的 `room`、`pred`、`large`、`align`、`two`、`four`、`offline`。保留上轮否定词保护稿目录 `$c/negation`。评测 Python 需要能导入 ONNX Runtime 1.28.0 CPU。所有模型推理都在禁网环境下进行，使用已下载的 Silero v6.2、Qwen3-ASR 1.7B 8-bit 和强制对齐 0.6B 8-bit。

```bash
set -e
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
u=$(mktemp -d "$d/adaptive.XXXXXXXX")
keys=("${two[@]}" "${four[@]}")
"$py" lab/experiments/microphone_array/beam_growth.py "$d" "$room" "$u/prob" "${keys[@]}" > "$u/activity.jsonl"
mv "$u/activity.jsonl" "$u/prob/"
"${offline[@]}" "$py" lab/experiments/microphone_array/beam_evidence.py "$d" "$d/literature/silraw.onnx" "$u/evidence" "${keys[@]}"
"$py" lab/experiments/microphone_array/beam_adaptive.py "$d" "$room" "$u" "${keys[@]}" > "$u/detection.jsonl"
```

每个方向按整场分离音频的 64 毫秒 RMS 第 95 百分位缩放到 0.05，超过 ±1 的采样点截断。每路独立保存 Silero 状态，每场清零。相邻两次 32 毫秒结果取均值。先从原检测概率 ≥0.50 的帧出发，沿同方向连接 ≥0.30 的帧。对每路新增帧，计算本路 Silero 概率大于 0.5 且独占所有方向最高值的比例，再乘方向数。所得数值 ≤0.4 保留原阈值 0.50，≥0.8 降到 0.30，中间线性插值。以选出的阈值从原始种子重新扩展。需要整场信息，不用于实时。文件内 `baseline`、`unrestricted`、`adaptive` 都只计解码前的检测结果，第二项指所有方向统一做 0.30 连续扩展。

下列分组只适用于本次六场开发会。三场双人会的音频分组逐组核对不变，三场四人会按新掩码生成。缓存复用要核对源音频、采样边界、方向、分离方式、单声道采样值。复用对齐还需文字一致。强制对齐子进程继承禁网环境。另建原始单次对照目录，仅链接旧结果，以便两边使用相同的 960 毫秒阅读规则。

```bash
mkdir "$u/base"
for key in "${four[@]}"; do
  original="$room/$key-learned-full"
  ln -s "$original" "$u/base/$key"
  ln -s "$pred/$key-learned-full.jsonl" "$u/base/$key.jsonl"
  "$py" lab/experiments/microphone_array/beam_adaptive.py "$d" "$room" "$u" "$key" --write > "$u/$key.json"
  dir="$u/$key"
  "${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$dir" "$large" --reuse "$dir/reuse.jsonl" > "$dir/decode.jsonl"
  score_beam_folder "$dir" "$key"
  "${offline[@]}" "$py" lab/experiments/microphone_array/beam_realign.py "$original" "$pred" "$dir" "$align" "$mlx" "$u/$key.jsonl"
done
score_six_meetings() {
  "$py" lab/experiments/microphone_array/beam_candidate.py "$d" "$room" "$pred" "$1" --original "${two[@]}" --changed "${four[@]}" --pause-ms 960
}
score_six_meetings "$u/base" > "$u/single.json"
score_six_meetings "$u" > "$u/adaptive.json"
"$py" lab/experiments/microphone_array/beam_phrases.py "$d" "$room" "$pred" "${keys[@]}" --suffix=-learned-full > "$u/single.jsonl"
"$py" lab/experiments/microphone_array/beam_phrases.py "$d" "$c/negation" "$c/negation" "${four[@]}" > "$u/reviewed.jsonl"
"$py" lab/experiments/microphone_array/beam_phrases.py "$d" "$u" "$u" "${four[@]}" > "$u/new.jsonl"
```
