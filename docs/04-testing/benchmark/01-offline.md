# 原稿、语言与实时对照

[返回总览](../04-benchmark.md) · 从仓库根目录执行，先按总览设置 Python 路径。

## 对照和执行记录

1. 冻结样本与计分规范后，先跑相同设备和输入的项目基线、候选 A/B。同一模型比较流程改进，再比较同一流程里的模型适配器。录音并行任务、模型预热、术语、纠错开关、网络条件均记录。质量与速度使用同一候选和配置。
2. 对竞品使用对应任务。听写对比 Handy 和 VoiceInk 的首字、稿件可编辑时间和人工修改数。会议稿对比 MacWhisper、Meetily 的回听定位和归属核对耗时。Agent 对照 VoiceStudio 或 Meetily 的任务与结果读取。翻译使用 WhisperLiveKit 本地对照，Soniox 在线体验对照。线上工具使用授权公开样本，单列网络和托管条件。 [Handy](https://github.com/cjpais/Handy) · [VoiceInk](https://tryvoiceink.com/docs/local-models) · [MacWhisper](https://macwhisper.com/) · [Meetily](https://meetily.ai/mcp) · [VoiceStudio](https://github.com/debpalash/VoiceStudio/blob/main/docs/mcp.md) · [WhisperLiveKit](https://github.com/QuentinFuxa/WhisperLiveKit) · [Soniox](https://soniox.com/docs/stt/rt/real-time-translation)
3. 每组输出总分、分场景值、最差录音、典型错例和受阻项。记录候选产物、模型和适配器版本、输入指纹、设备、网络、计分版本、样本量、目标值、实测值与产物链接。发生范围差异时标注可比项，不能执行的对照在结果里标为未测。

既有评测工具和数据可以用于 CLI 开发回归。目标态听写、Agent、纠错与双语实机结果按本页新口径记录。 [历史公开评测及命令](../../07-research/experiments.md) · [执行用例](../02-test-cases.md)

带 `paragraphs` 的候选同时报告 `paragraph_timeline`、`paragraph_cer` 和 `paragraph_wer`，分别使用交付稿的归属区间与正文。已有 `raw_diarization` 和 `attributed_timeline` 用于定位差异。归属缺失的段落按漏判计入，混说组用混合 CER 判定。

### 先比较 ASR 原稿

在仓库根目录使用评测环境。用 `evaluate.py run --no-speakers --deny-network` 在同一开发组生成两份报告，关闭文本整理，固定音频、标注、术语和计分版本。比较模型时记录各自前处理和窗口策略。比较特定参数时只改这一项。实时另用原速流式回放与麦克风测时延、丢音和原稿，不运行归属。

```bash
python lab/metrics/quality.py asr baseline/report.json candidate/report.json
```

按场景分别运行。核对整组加权 CER、英文 WER 和逐条错误增减，正数表示候选多错。旧报告缺英文计分时不得声称英文无退步。出现方向冲突时回听错例，核对术语和关键事实后再选型。不得逐条用人工答案挑选模型。离线入围后恢复归属，分单人、双人重叠、三人以上重叠对照。以单人误插入、各路文字、最终稿 DER 和回听共同判定，保留未知，禁止用重复文字填补缺失发言。

### 复现 MLX 对照

macOS 使用独立评测环境和 MLX 推理环境。前者安装 `lab/requirements.txt`，后者见 [离线原稿入口](../../../README.zh-CN.md)。样本由已有 prepare 工具准备。以下路径对应本机缓存，换机时指定本地目录。每个条件使用不同标签。

```bash
d="$PWD/.cache/evaluation"
PATH="$d/mlx-audio-venv/bin:$PATH" "$d/eval-venv312/bin/python" lab/benchmarks/evaluate.py run \
  --candidate qwen3-mlx-8bit --binary lab/experiments/recognition/mlx_qwen_candidate.py \
  --model-dir "$d/qwen3-asr-mlx-quant-20261218/q8" --window-seconds 60 \
  --no-speakers --deny-network --cases 'ascend-*-mixed-dev' --label mixed-q8-60-dev --resume
```

评测默认 20 秒以兼容旧基线，独立转写入口默认 60 秒。4-bit 使用 `--candidate qwen3-mlx` 和对应目录。可加 `--pause-aware` 验证切窗前最多 4 秒内的连续低能量区间。每窗生成上限为每秒 32 token，最低 64，最高 8192。触达上限或返回多个内部片段时抛弃该候选，从同一采样点按一半长度重试。小于 4 秒仍失败时整条失败，禁止发布截断稿。`--resume` 核对运行清单、输入和已完成记录的分数、输出及日志哈希，按原顺序继续。更换构建或模型后必须换标签。资源紧张时串行执行。

英文朗读复现使用 [固定 CoVoST 2 验证分片](../../07-research/experiments/08-stream.md#covost-2-english-to-chinese-development-screen-2026-12-17)，遵守 CC BY-NC 4.0。运行 `python lab/benchmarks/english_replay.py datasets/sources/en-zh-validation-00000.parquet`，再选择 `covost-english-qa-*-dev`。按 chronological WER 比较纯英文，混合组另报英文子序列 WER。

实时评测的 `onsets_with_change_within_1s_fraction` 以所有标注起点为分母，原速回放中未出字也计入。文本未变的端点事件不算新内容。该指标只测文本变化，正式验收仍需人工核实首段意思和真实开口时间。音频时钟空隙超过 1 毫秒时须有原始 PCM 证明为数字静音。

`finalization_p95_seconds` 从检测到端点开始计时，仅反映复核等待。`utterance_end_to_final_p95_seconds` 从人工标注片段结束算到与其相交的最后一段定稿，提前完成记 0。相交段均无文字时单列 `ends_without_text`，计入 2 秒内交付比例的分母。长段可跨多句，不能据此证明每句原意均已交付。`drain_seconds` 记录原速回放超过音频长度的时间，不代表实际按键停止时延。

### 单独评本地表达整理

先听音拆出必须保留的观点、修饰条件、数字和发言人，提前标记是否需要整理。隐藏模型名称、随机交换原稿和交付稿顺序后评阅，分歧回听裁定。按原音区分 ASR 已有错误与整理新增错误。原稿和交付稿各做一次直接可用性判定，记录修改理由。评阅人完成判断后按下例填写 JSON 数组。

```json
[{"id":"example-1","raw":"嗯，那个，我们，我们明天再讨论。","delivered":"明天我们再讨论。",
  "needs_cleanup":true,"meaning_preserved":true,"facts_preserved":true,
  "clearer":true,"raw_ready":false,"ready_to_use":true,"fallback":false}]
```

运行 `python lab/metrics/quality.py cleanup reviews.json`。有效整理率以全部预标需整理样本为分母，只有保意、保事实、更清楚且可直接使用才算成功。回退继续计入，未改原文不算提升。直接可用率以全样本为分母。单列失真 ID 和关键事实损坏数，逐条复核。没有需整理样本时有效整理率为空。脚本只汇总人工判断，不自动推断语义。

### macOS 文件完整交付计时

准备本机模型和 FFmpeg，在含 `lab/requirements.txt` 依赖的 Python 环境中运行。选用一个可读取时长的单音轨输入。输出目录须为新目录。独立录音先按[来源检查](../04-benchmark.md#独立验证前检查来源)核对授权与隔离。下方省略来源参数的用法只供开发或单独计时，独立组须在启动任务前[登记原音和参考稿](#独立录音的文件交付)。

测量本机文件版时使用交付目录的 `asr-file`，必须明确选择 `--qwen-language zh` 或 `--qwen-language auto`。普通话和中文为主的混说选 `zh`，英文为主或语言未知选 `auto`。用自己的音频和参考文件替换示例中的 `datasets/meeting.wav` 和 `datasets/reference.json`。先核对包，再计时。

```bash
trial="$PWD/build/releases/v3.4.2"
mkdir -p datasets/reports
"$trial/asr-file" models download transcription &&
"$trial/asr-file" verify &&
python lab/benchmarks/file_delivery.py \
  --binary "$trial/asr-file" --qwen-language zh \
  --audio datasets/meeting.wav \
  --output datasets/reports/delivery-mtg01
```

省略 `--qwen-language` 沿用原生 Whisper 任务，整个提交命令置于禁网沙箱中。当前 Qwen 任务由本机控制器为识别进程启用禁网，不能在外层重复套用 macOS 沙箱。报告中 `network_denial_scope=asr_worker` 只描述这层限制。对整个交付流程的断网验收须另行确认设备断网。两条路径的探测与取稿命令均禁网。

脚本在计时前用 `ffprobe` 读取输入音轨时长。可用 `--timeout-seconds` 调整单次离线任务的资源保护时限（默认 1800 秒）。触发保护需记录为未完成，不能据此推断文字质量。脚本通过 `task result` 取回稿件，校验 UTF-8、JSON、原音指纹、段落 ID 和回听区间后结束计时。普通音轨与稿件时长相差超过 0.5 秒时失败。带片头的 Qwen 视频须核对音轨起点，扣除片头后与音轨时长之差最多 1 毫秒。实时因子以音轨时长为分母。

Qwen 另查 1.7B 8-bit 权重标识、解码语言、固定 60 秒窗、温度、窗口采样连续性和原稿重建。允许已有的缩窗重试和无声尾窗。用试用包入口时另记录所在目录的 `SHA256SUMS` 指纹，避免只凭同一份启动脚本识别不同构建。该指纹不替代运行前的 `verify`。

目录保留 `run.log`、`transcript.json` 和 `report.json`。报告包含总交付时间、清醒时段用时、输入与稿件时长、资源采样和二进制指纹。两种计时相差至少 1 秒时，报告休眠时间，标记 `timing_comparable=false`，保留可评分的稿件。拼接素材的报告用于开发性能对照。用真实会议和独立人工参考验证内容完整率及回听表现。

已有交付稿可直接与同一录音的人工参考 JSON 计分，省去重新转写。

```bash
python lab/benchmarks/evaluate.py score-delivery \
  datasets/reference.json datasets/reports/delivery-mtg01 \
  > datasets/reports/delivery-mtg01/scores.json
```

命令核对稿件与交付报告的 SHA-256，以及人工参考、稿件原音和报告记录的音频指纹。结果包含正文和段落的独立指标及三个输入文件的指纹。Qwen 原稿按识别窗重建并与交付正文核对，段落按稿件中的原始内容另算。窗口不提供逐词时间。普通 Qwen 文件路径无说话人归属，不能据此报告 DER 或 cpCER。带片头的人工时间标注须与视频时间一致。

### 独立录音的文件交付

在上面的文件命令中同时指定 `--stage`、`--reference`、`--prior-sources`。不必把原始媒体另存成 WAV。参考稿需要与实际提交文件一致的 `audio_sha256`，填写 `id`、`split`、`corpus`、`recording` 或原始来源列表、`turns`、`duration`、`text` 等评分字段。没有说话人标注时使用空的 `turns` 和 `speaker_scoring_applicable=false`。录音及说话人应使用跨会话稳定的匿名标识，带片头的时间按视频时钟标注。以下以首次独立验证为例，先将 `prior` 换成已核验的累计来源台账，指定已授权的 `audio`、`ref` 和全新的 `out` 路径。

```bash
trial="$PWD/build/releases/v3.4.2"
prior="datasets/reports/development.json"
"$trial/asr-file" verify &&
python lab/benchmarks/file_delivery.py --binary "$trial/asr-file" --qwen-language zh \
  --stage validation --prior-sources "$prior" --reference "$ref" --audio "$audio" --output "$out" &&
python lab/benchmarks/evaluate.py score-delivery "$ref" "$out" > "$out/scores.json"
```

1. 先核对既往台账，再读取参考和原音。禁网 FFmpeg 以 16 kHz 单声道 float32 小端流计算整条 PCM 指纹。预检不计入交付耗时。参考文字不传给识别器。
2. 来源检查通过后、启动任务前写入 `$out/sources.json`，记录先前来源和当前录音的来源信息、原文件和 PCM 指纹、参考稿指纹。下一份使用这份累计台账作为 `--prior-sources`，输出另选新目录。即使任务失败也要保留已写出的台账，避免把已接触的来源重新当作未见数据。
3. 全部验证来源登记完毕后，最终验收才可使用 `--stage acceptance` 和包含全部验证记录的累计台账。旧任务缺少事先登记记录时，不能靠修改 `split` 转成独立成绩。`score-delivery` 复查台账、来源隔离和参考稿指纹。开发评分沿用原命令。

[本机回归](../records/01-2026-12-21.md#2026-12-21-文件交付来源隔离)覆盖同一波形更换容器。精确指纹无法可靠识别裁切、有损重编码或改用同场其他麦克风的录音。使用授权、来源标识、累计台账完整性和人工标注质量仍需单独核实。

### 中文会议最终段落归属

保持同一包、媒体和语言，用新目录在上面的计时命令中增加 `--qwen-meeting`。只对已授权的单条音轨操作。以下示例假定试用包和参考指纹已经核验。

```bash
python lab/benchmarks/file_delivery.py \
  --binary "$trial/asr-file" --qwen-language zh --qwen-meeting \
  --audio datasets/meeting.wav --output datasets/reports/delivery-speakers &&
python lab/benchmarks/evaluate.py score-delivery \
  datasets/reference.json datasets/reports/delivery-speakers
```

- 报告记录请求的会议模式、实际 `speakers_available`、`speaker_model` 和警告。可选分析失败仍保留原稿。有标注时全未归属按漏判计入。省略会议开关的普通 Qwen 原稿不作归属评测。
- `cer` 对识别窗原稿计分，`paragraph_cer` 另计展示段落。正式 `paragraph_timeline.der` 对照参考 `turns` 的整场重叠时间线，零容差。只读取段落上的 `speaker`，忽略候选 `speaker_hint` 和内部分段。明确不适用归属或无时间信息的参考不报告 DER。
- 人工 `words` 含文字、时间及发言人时，用 `speaker_text.cer.error_rate_including_unattributed` 报告含未归属输出的 cpCER。按人合并后整场一次匹配，参考漏项仍计删除，未归属输出另计插入，结果可超过 100%。任一参考项缺少说话人时，仅在 `speaker_text_known_reference` 报告已标人部分与全部输出的诊断值，并列出 `unlabeled_reference_items`。保留原参考和完整原稿评分，不并入正式 cpCER。
- 指标不能判断金额、否定或关键观点的原意。是否正确归属仍需按完整发言核听。参见[本机回归](../records/01-2026-12-21.md#2026-12-21-rc32-会议段落归属)。

### 实时原稿前缀实验

以下为 Apple Silicon 上的研究入口。使用已准备好的 ASCEND 开发组，按原速向模型逐次提供截至当前的音频，模型加载和读取 WAV 不计入时延。每 80 毫秒检查信号，有声音时每约 480 毫秒重识别当前段。连续 640 毫秒能量低于阈值或达到 10 秒时定稿。没有说话人和文本整理。输出目录请使用新名称。

```bash
d="$PWD/.cache/evaluation"
out="$d/prefix-replay-new"
mkdir "$out" || exit 1
for k in ascend-spk12-ses1-mixed-dev ascend-spk7-ses2-mixed-dev ascend-spk7-ses3-mixed-dev; do
  sandbox-exec -p '(version 1)(allow default)(deny network*)' \
    "$d/mlx-audio-venv/bin/python" lab/experiments/dictation/mlx_live_probe.py \
    "$d/cases/$k/audio.wav" --model-dir "$d/qwen3-asr-mlx-quant-20261218/q8" \
    > "$out/$k.jsonl" || exit 1
done
"$d/eval-venv312/bin/python" lab/metrics/score_prefix.py "$out"/*.jsonl > "$out/report.json"
```

`prefix_screen` 是检查首屏内容的辅助指标。略过标注未知项、开头的嗯、呃、um、uh，取归一化后前两个字符，检查新文字是否以它们开头。仅统计起点不早于标注前 100 毫秒的段，跨句延续的段可能漏计。英文只匹配两个字母也可能误判。结合逐条人工回看判断，不能替代首段语义验收。`boundaries_inside_clips` 统计落在片段内部的定稿边界，需回听判断是否断句有误。静音由拼接生成，计时结果不可外推至嘈杂环境。

### 普通话数字核对

对 FLEURS 普通话开发组使用 `python lab/validation/number_audit.py .cache/evaluation/quality-final-mandarin .cache/evaluation/cases`。脚本核对整组文件、人工参考和字符错误数，在参考中取阿拉伯数字整数。要求两侧能找到唯一相同的短上下文，按原数字、中文同值写法、需复核和无法定位分组。仅列举部分标准读法，不猜测“一千二”等省略说法。

这项诊断保留原文和原始 CER。即使整数相同，单位、否定或上下文也可能不同。该实验不涵盖全部金额、日期和专名，不能用于认定关键事实保留率。复核时结合上下文及原音检查不一致和无法定位的样本。

### 复现模型规模与语言提示实验

沿用上方 MLX 命令。将模型目录换成 `$d/qwen3-asr-mlx-17/q8`，候选换成 `--candidate qwen3-mlx-1.7b-8bit`，保持 60 秒固定窗口。第二次加 `--mlx-language Chinese`，两次使用不同新标签。对照使用 `ascend-*-mixed-dev`。旧 ASCEND 保留组已曝光，独立验证须换新来源。只在已知语言的场景测试语言提示，不按参考稿逐窗挑选参数。数字核对输出的 `clip_start`、`clip_end` 来自公开人工标注的整句范围，`approximate_excerpt` 仅用于寻找相邻识别文字，不能证明时间或数字匹配。

### 实时首段稳定性和显示试验

在前缀实验命令中使用 `--language Chinese` 对照主语言提示。未传时自动检测。`--first-frames` 设定开始识别需要的帧数，`--second-frames` 设定下一次更新的间隔，均以 80 毫秒为单位。每句重新计数，其后每 6 帧尝试更新。未完成的临时识别不发布，保留上一版，并在结束事件的 `skipped_prefixes` 记录失败区间。定稿不完整则该条失败，不能把临时稿冒充定稿。

`score_prefix.py` 仍报告 `within_1s`，另统计一秒时仍匹配的 `visible_at_1s` 和一秒内开始匹配且直到定稿不再改变的 `stable_within_1s`。后两项要求对应识别段的起点和标注起点相差不超过 100 毫秒，避免把同一片段中途重启误认为开头。以每次变更前后归一化文本的最长公共前缀为界，旧稿中此后需要重绘的字符累计为 `withdrawn`，包括被替换后又恢复的后缀。这项计数不等同于识别错误数。

```bash
python lab/experiments/dictation/live_display.py --policy bounded "$out"/*.jsonl
```

在已完成的原速事件上模拟显示。可选 `agreement`（首版直接显示，其后取相邻两版的一致前缀）、`large_edits`（暂缓会撤回至少四个原始字符的改写，下一次更新放行）和 `bounded`（大改写至多等 550 毫秒，模拟独立定时器）。端点和定稿立即放行。每个最终字符连同前面全部文字从此不再变化的时刻，与原始显示时刻相减得到额外稳定等待，可为负。该方法只评估历史事件上的显示策略，不证明实际界面时延。

### 句尾复核与原速对照

先在已有原速日志上独立测试不同模型的句尾解码。以下命令使用先前 3 条公开开发回放。省略 `--language Chinese` 可测自动识别。评分核对参考稿、输入音频、原事件文件指纹及所有定稿边界。单段计算时间不包含等待端点、加载模型或并发竞争。

```bash
d="$PWD/.cache/evaluation"
logs="$d/quality-live-prefix"
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  "$d/mlx-audio-venv/bin/python" lab/experiments/dictation/endpoint_probe.py \
  "$logs" "$d/cases" "$d/qwen3-asr-mlx-17/q8" --language Chinese > "$d/endpoints-new.jsonl"
"$d/eval-venv312/bin/python" lab/metrics/score_endpoints.py "$logs" "$d/endpoints-new.jsonl"
```

再运行前缀实验，替换为同一 1.7B 模型目录，使用 `--first-frames 6 --second-frames 4 --final-language Chinese`。临时稿自动检测，端点才指定中文，始终只加载一个模型。若不传 `--final-language`，定稿沿用前缀配置。

在原速对照上增加 `--max-preview-lag-ms 160`，当准备启动一次临时识别时已落后该帧超过 160 毫秒，跳过这次计算并写入 `stale_previews`。下一次识别仍从该段开头取完整音频，端点必须执行。这个阈值只限制启动时的积压，单次推理仍可能耗时更长。比较时须核对两次所有定稿的起止时间、文字、首段与句尾等待，以及跳过次数。

### 连续会议原速回放

从已准备的 AliMeeting 开发录音 R8001_M8004_MS801、R8007_M8010_MS803、R8009_M8018_MS809 中各取开头连续原音。在累计标注结束时间超过一分钟后，寻找首个长度大于 100 毫秒且没有其他发言延续的间隙，在中点截断。选择只决定样本尾部，不向解码器提供任何标注或说话人信息。脚本校验参考与输入指纹、PCM 逐字节一致、事件完整性及时间覆盖。

```bash
d="$PWD/.cache/evaluation"
py="$d/eval-venv312/bin/python"
clips="$d/natural-new"
logs="$d/natural-new-logs"
"$py" lab/benchmarks/continuous_replay.py "$clips" || exit 1
mkdir "$logs" || exit 1
for wav in "$clips"/*.wav; do
  sandbox-exec -p '(version 1)(allow default)(deny network*)' \
    "$d/mlx-audio-venv/bin/python" lab/experiments/dictation/mlx_live_probe.py "$wav" \
    --model-dir "$d/qwen3-asr-mlx-17/q8" --first-frames 6 --second-frames 4 \
    --final-language Chinese --max-preview-lag-ms 160 \
    > "$logs/$(basename "$wav" .wav).jsonl" || exit 1
done
"$py" lab/benchmarks/continuous_replay.py "$clips" --logs "$logs" > "$logs/report.json"
"$py" lab/experiments/dictation/preview_commit.py "$logs" "$clips"
```

对照再用新日志目录，加入 `--adaptive --quiet-frames 4 --max-seconds 6`。按过去至多 50 帧的均方能量第 60 百分位估算局部音量，取对应 RMS 的 30%，阈值限制在 0.002 至 0.006。停顿判定由 640 改为 320 毫秒，最长段由 10 改为 6 秒。三项同时改变，只能评价组合效果。

`deadline.matching_within_2s` 按全文字符对齐，要求参考句与定稿段时间相交且字符相同、定稿不晚于参考句结束后 2 秒。分母包含漏字，额外插入由 CER 单独惩罚。重复内容和重叠发言的对齐不唯一，不能解释为逐词时延或语义保留率。`retrospectively_stable_within_2s` 使用事后已知的最终文字，诊断临时显示中哪些字已不再变化，不能用于在线判定。`preview_commit.py` 仅模拟按连续版本一致前缀提前锁定的后果，单列与真实定稿冲突的段数，不修改原稿。

新回放在首条事件记录送入解码器的单声道小端 float32 PCM 和回放脚本的 SHA-256。评分时核对输入摘要，三条录音须使用一致的脚本摘要与设置。仅重算旧日志时显式传 `--legacy`，报告中 `pcm_bound=false` 表示当时未记录输入摘要。历史文件仍须通过原音比对。

只解码定稿段可快速筛选参数。下列命令沿用上文的变量。第二轮在 `--screen` 后增加 `--soft-limit`，另存日志。此策略在段长达到 2 秒后接受连续 160 毫秒低音量，距硬上限不足一秒时接受 80 毫秒。原速复测使用相同参数。

```bash
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  "$d/mlx-audio-venv/bin/python" lab/experiments/dictation/endpoint_probe.py --screen \
  "$clips" "$d/qwen3-asr-mlx-17/q8" > "$logs/screen.jsonl" || exit 1
"$py" lab/benchmarks/continuous_replay.py "$clips" --screen "$logs/screen.jsonl"
```

预筛仅复用同一音频起止位置完全相同的识别结果。评分时再根据原始 PCM 重建每个分段。`zero_compute_matches` 假设切段瞬间即可定稿，表示该段文字固定时能准时匹配的字符数上限。真实解码耗时和积压只能通过原速回放测量。

### 远场整句遗漏复核

对同一组开发原音用 `--cases 'ali-R800[19]_M80[01][48]_*-full-dev' --no-speakers --deny-network --window-seconds 60 --mlx-language auto` 分别运行 0.6B 和 1.7B 8-bit。用 `quality.py asr` 比较两次的 report.json，再对每个结果目录运行以下命令。

```bash
"$d/eval-venv312/bin/python" lab/experiments/meetings/overlap_errors.py "$run" "$d/cases"
```

该脚本复核 MLX 输出中的窗口逐采样连续性和生成预算。按每句被其他说话人覆盖的时长比例分为无重叠、部分重叠和至少一半重叠。统计归一化后至少 6 字的标注句，其中全文对齐后所有字符均为删除的记为整句漏识。这个筛选只用于定位错误，短句仍参与 CER 和漏字统计。重叠与重复可能改变对齐，关键发言需要回听确认。

### 生成上限对照

对同一模型、同一批开发录音重复上节命令，仅在候选中增加 `--mlx-max-tokens 640`，另存新目录。默认每次尝试最多生成 8,192 个 token，同时按输入秒数乘以 32 限制，最低预算 64。默认 60 秒窗实际为 1,920，30 秒为 960。新上限只影响超过 20 秒的尝试。达到上限会丢弃整个尝试并缩短输入重试，不可输出截断文字。逐窗比较应忽略预算值，保留文字、语言、起止、采样数、实际生成量及重试标志。

```bash
"$d/eval-venv312/bin/python" lab/metrics/quality.py asr "$base/report.json" "$trial/report.json"
"$d/eval-venv312/bin/python" lab/experiments/meetings/overlap_errors.py "$trial" "$d/cases"
python3 - "$base" "$trial" <<'PY'
import json, sys
from pathlib import Path
base, trial = map(Path, sys.argv[1:])
for row in json.loads((base / "report.json").read_text()):
    name = row["id"] + ".json"
    a, b = (json.loads((folder / name).read_text()) for folder in (base, trial))
    assert (a["model"], a["duration"], a["text"]) == (b["model"], b["duration"], b["text"])
    assert (a["settings"]["max_tokens"], b["settings"]["max_tokens"]) == (8192, 640)
    for raw in (a, b):
        for window in raw["windows"]:
            del window["token_budget"]
    assert a["windows"] == b["windows"], name
    print(name, len(a["windows"]))
PY
```

若窗口或输出不同，须按原稿重新评估错漏和关键事实。耗时为进程墙钟，每次同时记录重试次数及其消耗，区分少做的生成工作和机器负载波动。
