# 短语分歧与空间分离

[返回总览](../04-benchmark.md) · 从仓库根目录执行，先按总览设置 Python 路径。

## 自适应分组复核和短语分歧

在新分组上重复原组内恢复、同时发言重复检查、尾音筛选、否定词回查。以下复现方式仅复用本轮相邻步骤的相同音频，实测还复用了上轮同阶段逐样本相同的音频。两种方式均要求同一模型和中文提示。保持全部三场四人会的规则一致。

```bash
r="$u/recheck"
g="$r/guard"
e="$r/extend"
v="$r/gate"
n="$r/negation"
mkdir "$r" "$g" "$e" "$v" "$n"
for key in "${four[@]}"; do
  set_beam_source "$key"
  "$py" lab/experiments/microphone_array/beam_context.py "$src/$key.wav" "$grid/$key.npy" "$u/$key" "$r/$key"
  "${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$r/$key" "$large" --reuse "$u/$key/decode.jsonl" > "$r/$key/decode.jsonl"
  "${offline[@]}" "$py" lab/experiments/microphone_array/beam_realign.py "$c/$key" "$c/raw" "$r/$key" "$align" "$mlx" "$r/$key.jsonl"
  "$py" lab/experiments/microphone_array/beam_guard.py "$u/$key" "$r/$key" "$u" "$r" "$g/$key"
  "$py" lab/experiments/microphone_array/beam_extend.py "$src/$key.wav" "$grid/$key.npy" "$g/$key" "$g/$key.jsonl" "$e/$key"
  "${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$e/$key" "$large" --reuse "$g/$key/decode.jsonl" > "$e/$key/decode.jsonl"
  "${offline[@]}" "$py" lab/experiments/microphone_array/beam_realign.py "$g/$key" "$g" "$e/$key" "$align" "$mlx" "$e/$key.jsonl"
  "$py" lab/experiments/microphone_array/beam_tail_gate.py "$src/$key.wav" "$grid/$key.npy" "$g/$key" "$e/$key" "$e" "$v/$key"
  "$py" lab/experiments/microphone_array/beam_negation.py "$u/$key" "$v/$key" "$u" "$n/$key"
  score_beam_folder "$n/$key" "$key"
  "$py" lab/experiments/microphone_array/beam_phrases.py "$d" "$n" "$n" "$key" > "$r/$key-phrases.json"
  "$py" lab/experiments/microphone_array/beam_changes.py "$c/negation/$key" "$u/$key" > "$u/$key-changes.json"
  "$py" lab/experiments/microphone_array/beam_changes.py "$c/negation/$key" "$n/$key" > "$r/$key-changes.json"
done
score_six_meetings "$n" > "$r/candidate.json"
```

- `beam_phrases.py` 读取标注，仅用于计分。先按时间重合确定说话人与方向的一一对应，再按人对齐全场字符。否定短语、带单位数量和 12 个开发术语须连续匹配，每个贡献字符的输出片段都要与该句标注时间相交。排除“一个”“一点”“一块”。六场统计时保留 `single.jsonl` 中三场双人记录，用对应版本的三场四人记录补齐。单独汇总每类 `counts.timed`，分母包含未匹配和错时项。
- `beam_changes.py` 不读取参考标注，要求同一音频和同一套方向编号。只查组内短语，按方向全场对齐。文字、类别、对应位置一致且起点相差不超过 1 秒才消除分歧。其余逐项记录所在版本、方向、原音秒数、原句和另一版本附近的同方向原句。时间为强制对齐或组内均分估计。两个版本共同错写、跨组短语、未覆盖词表的事实仍会漏检。不要按提示自动替换原稿。

## 分歧短语的局部音频复核

上节的 `peers` 列出同版其他方向起点相差不超过一秒的相同短语，用于查串音。多人同时复述同一数字也会被标出。保留全部提示，不自动消除。复核直接从整场八通道音频重新分离该方向，保留连续声音，不套发言掩码。以分歧短语起点为准，统一取前后各 0.75/1.5/3 秒，尾部另加 1 秒，在文件边界截断。原始提示词不传给识别模型。需有至少一处分歧才运行该场的重解码。

```bash
p="$r/relisten"
mkdir "$p"
dirs=()
for key in "${four[@]}"; do
  set_beam_source "$key"
  "$py" lab/experiments/microphone_array/beam_relisten.py "$r/$key-changes.json" "$p/$key" --prepare "$src/$key.wav" "$grid/$key.npy"
  "${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$p/$key" "$large" > "$p/$key/decode.jsonl"
  dirs+=("$p/$key")
done
"${offline[@]}" "$mlx" lab/experiments/microphone_array/beam_align.py "$align" "$p/raw" "${dirs[@]}"
for key in "${four[@]}"; do
  "$py" lab/experiments/microphone_array/beam_relisten.py "$r/$key-changes.json" "$p/$key" --report "$p/raw/$key.jsonl" > "$p/$key.json"
done
```

每项的 `probes` 分别记录三个窗口的原文。类别和短语须相同，且强制对齐后的短语起点与触发时间相差不超过 0.5 秒，才记为支持。无法对齐的记录为 `null`。这是同一识别器对窗口的敏感性检查，不作为投票改稿依据。

## 单次插话与相近起点诊断

固定四人会的 960 毫秒阅读视图。每次仅把同一原组的一个续句移回上段末尾，其他片段相对顺序不变。输出 `cuts[].change` 为移回后的全场顺序错误数减去原错误数。负值表示原先切开后错误更多。各次变化相互影响，禁止累加，也不根据标注挑选片段出稿。

另检查时间接近的插话。对每个续句，允许移到相差不超过 80 至 400 毫秒的相邻新发言之前。遇到同方向或另一个续句即停止。只检查排序，不改原文和时间，未接入试稿入口。输出依次是固定单次、固定复核、自适应单次、自适应复核。每版三场。

```bash
"$py" lab/experiments/microphone_array/beam_order_audit.py "$d" "$n" "$n" "${four[@]}" > "$r/order-audit.jsonl"
for base in "$u/base" "$c/negation" "$u" "$n"; do
  "$py" lab/experiments/microphone_array/beam_cut_audit.py "$d" "$base" "${four[@]}"
done > "$r/cut-audit.jsonl"
```

## 识别窗口外的独立弱发言

沿用[按方向扩展弱发言](04-attribution.md#按方向扩展弱发言)和[自适应分组复核](#自适应分组复核和短语分歧)的目录、数组与函数。下文 `n` 为自适应复核稿，`pred` 为原始组的对齐目录，先保存为 `original_align`。需要评测 Python 可导入 sherpa-onnx 1.13.8，使用项目已有的 ERes2Net base 16 kHz 中文模型。处理本机公开开发阵列录音，推理禁网。声纹只在本场内存中计算，落盘的是窗口索引、相似度和差值。

```bash
set -e
h=$(mktemp -d "$d/missing.XXXXXXXX")
original_align="$pred"
model="$HOME/.cache/whisper/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"
set_island_source() {
 src="$d/spatial-dev"
 grid="$src/energy"
 if [[ ! -f "$grid/$1.npy" ]]; then grid="$src/energy-more"; src="$src/others"; fi
 old="$n/$1"
 if [[ ! -d "$old" ]]; then old="$room/$1-learned-full"; fi
}
for key in "${four[@]}" "${two[@]}"; do
  set_island_source "$key"
  "${offline[@]}" "$py" lab/experiments/microphone_array/beam_islands.py "$src/$key.wav" "$grid/$key.npy" "$old" "$u" "$model" "$h/$key"
done
```

封住同方向原有窗口的完整首尾区间，包括组内停顿。Silero ≥0.5 且检测概率 ≥0.18 时进入候选。若本方向 Silero 概率还高于所有其他方向，可放宽到 0.10。沿时间做三帧闭运算。保留 4 至 60 帧、峰值至少 0.20、两边六帧范围不接触已有窗口的片段。每帧 64 毫秒。前加两帧，后加一帧。每个方向从已有窗口中选最多八段不重叠的 2.56 秒高置信音频作为本场参照。按本方向检测概率、Silero 概率及其他方向最高检测概率的补数三者乘积的均值排序。计算短片段与对应方向平均声纹的余弦相似度，减去最相似的其他方向得分。仅对差值大于零的片段解码。

```bash
for arm in extra long; do
  extra="$h/$arm"
  frames=0
  if [[ "$arm" == long ]]; then frames=4; fi
  mkdir "$extra"
  dirs=()
  for key in "${four[@]}" "${two[@]}"; do
    set_island_source "$key"
    "$py" lab/experiments/microphone_array/beam_fill.py "$extra/$key" --tail-frames "$frames" --prepare "$h/$key/islands.json" "$src/$key.wav" "$grid/$key.npy"
    "${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$extra/$key" "$large" > "$extra/$key/decode.jsonl"
    dirs+=("$extra/$key")
  done
  "${offline[@]}" "$mlx" lab/experiments/microphone_array/beam_align.py "$align" "$h/$arm-align" "${dirs[@]}"
  for key in "${four[@]}" "${two[@]}"; do
    ln -s "$h/$arm-align/$key.jsonl" "$extra/$key.jsonl"
    set_island_source "$key"
    raw="$n"
    if [[ "$old" != "$n/$key" ]]; then raw="$original_align"; fi
    "$py" lab/experiments/microphone_array/beam_gap_audit.py "$d" "$old" "$raw" "$extra/$key" "$key" >> "$h/$arm.jsonl"
  done
done
```

两种窗口使用同一份短片段声纹分数。长版尾部最多增加四帧，遇到同方向下一候选或文件尾停止。对照差值严格大于 0、0.05、0.10、0.15、0.20。初筛固定原稿的时间映射，逐方向计字错，另对阅读顺序计完整 CER。`missing` 仅表示标注时间与该方向所有输入窗口完全不相交，和按人拼接字符对齐得到的 `audit.json` 整句删除不同。长句为归一化后至少六字。

```bash
score_island_draft() {
  local extra="$h/$1" filled="$h/$2" threshold="$3" raw dir key
  mkdir "$filled"
  for key in "${four[@]}" "${two[@]}"; do
    set_island_source "$key"
    raw="$n"
    if [[ "$old" != "$n/$key" ]]; then raw="$original_align"; fi
    dir="$filled/$(basename "$old")"
    "$py" lab/experiments/microphone_array/beam_fill.py "$dir" --merge "$old" "$raw" "$extra/$key" --margin "$threshold"
    score_beam_folder "$dir" "$key"
  done
  "$py" lab/experiments/microphone_array/beam_candidate.py "$d" "$filled" "$filled" "$filled" --original "${two[@]}" --changed "${four[@]}" --pause-ms 960 > "$filled.json"
  "$py" lab/experiments/microphone_array/beam_phrases.py "$d" "$filled" "$filled" "${four[@]}" > "$filled-phrases.jsonl"
  "$py" lab/experiments/microphone_array/beam_phrases.py "$d" "$filled" "$filled" "${two[@]}" --suffix=-learned-full >> "$filled-phrases.jsonl"
}
score_island_draft extra selected .10
score_island_draft long strict .15
```

## Souden MVDR 对照

按 [TorchAudio 的 Souden MVDR 公式](https://docs.pytorch.org/audio/2.8.0/generated/torchaudio.functional.mvdr_weights_souden.html)计算波束权重。目标协方差取当前方向的空间模板，噪声协方差取其余方向之和，使用第一个麦克风为参考。保留模板原有的对角加载。不接入实时或默认路径。

先在四人开发会上检查有标注的单句。首批包括所有无识别窗口的长句，以及按时间均匀抽取的重叠过半和无重叠对照。每场每类至少有六条符合要求才抽取六条。第二批每场再抽 30 条重叠过半的发言，时间与首批及同批其他片段不相交。后者只比原算法与保留原空间掩码的 MVDR。两个诊断都使用标注起止时间及已匹配方向，不能当作整场结果。

```bash
"$py" lab/experiments/microphone_array/beam_souden.py "$h/souden" --prepare "$d" "$n" --keys "${four[@]}"
"${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$h/souden" "$large" > "$h/souden/decode.jsonl"
"$py" lab/experiments/microphone_array/beam_souden.py "$h/souden" > "$h/souden.json"
"$py" lab/experiments/microphone_array/beam_souden.py "$h/more" --followup --prepare "$d" "$n" --keys "${four[@]}"
"${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$h/more" "$large" > "$h/more/decode.jsonl"
"$py" lab/experiments/microphone_array/beam_souden.py "$h/more" > "$h/more.json"
```

最后回到自动分组。在没有加入独立弱发言的自适应复核稿上，每场从已分离、连续、未补尾音的 1.5 至 8 秒片段中按组号均匀抽 30 组。先逐采样点复现原音频，再替换分离算法。所有替换组强制重新对齐，未替换组逐个检查音频、文字和对齐项。双人三场保持不变。

```bash
trial="$h/trial"
mkdir "$trial"
for key in "${four[@]}"; do
  set_island_source "$key"
  dir="$trial/$key"
  "$py" lab/experiments/microphone_array/beam_spatial_trial.py "$n/$key" "$dir" --prepare "$src/$key.wav" "$grid/$key.npy"
  "${offline[@]}" "$mlx" lab/experiments/microphone_array/spatial_decode.py "$dir" "$large" --reuse "$n/$key/decode.jsonl" > "$dir/decode.jsonl"
  "${offline[@]}" "$py" lab/experiments/microphone_array/beam_realign.py "$n/$key" "$n" "$dir" "$align" "$mlx" "$trial/$key.jsonl" --changed-audio
  "$py" lab/experiments/microphone_array/beam_spatial_trial.py "$n/$key" "$dir" > "$trial/$key-changes.json"
  score_beam_folder "$dir" "$key"
done
"$py" lab/experiments/microphone_array/beam_candidate.py "$d" "$room" "$original_align" "$trial" --original "${two[@]}" --changed "${four[@]}" --pause-ms 960 > "$h/trial.json"
"$py" lab/experiments/microphone_array/beam_phrases.py "$d" "$trial" "$trial" "${four[@]}" > "$h/trial-phrases.jsonl"
```

## 识别窗口覆盖与句内漏字位置

沿用[独立弱发言](#识别窗口外的独立弱发言)的原复核稿和长窗口 0.15 补录稿。先根据交付时间线匹配方向，再在原始识别窗口上检查整条发言的覆盖。按人拼接后逐字对齐，按标注发言累计漏字，核对总字数、删除、替换及按人错误数与该版整会报告一致。

```bash
for key in "${four[@]}" "${two[@]}"; do
  set_island_source "$key"
  raw="$n"
  if [[ "$old" != "$n/$key" ]]; then raw="$original_align"; fi
  "$py" lab/experiments/microphone_array/beam_loss_map.py "$d" "$old" "$raw" "$key" >> "$h/loss-base.jsonl"
  "$py" lab/experiments/microphone_array/beam_loss_map.py "$d" "$h/strict/$(basename "$old")" "$h/strict" "$key" >> "$h/loss-strict.jsonl"
done
```

`outside` 表示没有同方向窗口相交。`multiple` 表示与多个同方向窗口相交。只有一个相交窗口时，完整覆盖为 `inside`，其余为 `partial`。窗口按整组音频首尾计算，内部衰减并不算缺窗。完全删除的句子单列 `whole`。其余按首末非删除字符区分 `leading`、`trailing`、`internal`，替换也属于非删除。位置仅代表文字对齐关系，不假设逐字音频时间，不推断窗口是唯一错误来源。

对 `partial` 再按标注结束时间减去窗口结束时间分组。差值不大于零为 `end-0`，其余按上界 160、320、640、1280 毫秒分组，超过上限为 `end-longer`。比较各组的 `turns` 和 `trailing`，不要累计重复分类的桶。
