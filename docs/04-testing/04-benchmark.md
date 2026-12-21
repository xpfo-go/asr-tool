# Benchmark 方案

先看 [3.1.0 评测快速开始](benchmark/quickstart.md)，选择模型、数据集或产品流程。下文保留专项实验和评分规则。

[实测结果与模型对比](results.md) · [验收记录](03-acceptance-records.md)

新机器先按[开发与验证](development.md)准备指定数据集。以下原始实验命令中的 `.cache/evaluation` 指旧工作区，复现时先参考[历史批次](development.md#历史批次)。新评测结果按批次放在 `datasets/reports/`。

从仓库根目录运行。评测与研究使用 Python 包导入，在运行各节命令前执行 `export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"`。历史示例中引用的录音文件名需替换成已准备的样本。使用当前共享模型时，先按[模型说明](../05-usage/cli.md#模型)准备对应功能，再设置以下变量。`view` 指向本次构建的模型链接目录。

```bash
view=$("$(tools/dev path)/asr-tool" models path | python3 -c 'import json,sys; print(json.load(sys.stdin)["view"])')
```

本阶段按[普通录音研究计划](05-mono-research.md)执行三组来源隔离、随机与错误分层复核、cpCER、事实和语义诊断。旧实验各保留原始口径。

2026-12-16 · 以 [产品硬指标](../01-requirements/02-product-goals.md) 判定。项目基线、模型对照与竞品对照使用同一套可比较的输入和计分口径。当前页定义执行方法，实测值写入 [验收记录](03-acceptance-records.md)。

## 候选打包的测试门禁

打包候选时可将测试门禁与应用构建放在同一次离线构建中。设置
`ASR_RUN_TESTS=1` 后，`tools/build/build-macos-app.sh` 会先构建全部 CTest
目标，运行 `ctest --output-on-failure`，再运行 `swift test`，最后继续签名和
组装应用。默认值为 `0`，普通打包仍只构建应用目标。`ASR_OFFLINE_BUILD=1`
仍需提供已缓存的 sherpa、whisper 和 headers-only 来源。

## 普通录音抽样与复核

仅在公开开发集运行。完整记录见[普通录音计划](05-mono-research.md)。先按原始录音及其派生关系登记来源，再固定抽样，最后加载原稿错误。旧记录的 acceptance 字样保留历史含义。已公开成绩的 AliMeeting R8003、R8008、AMI EN2002b、ASCEND spk3 和 spk17 不得再次证明泛化。AMI 的两场开发会也已登记在 exposed_sources.json。

以下命令为 zsh，使用已生成的本地公开开发回放与原始评测目录。每次使用新的输出目录。没有权重或原音时不能仅凭旧汇总表生成证据。

```bash
d="$PWD/.cache/evaluation"
m=$(mktemp -d "$d/mono.XXXXXXXX")
py="$d/eval-venv312/bin/python"
mlx="$d/mlx-audio-venv/bin/python"
offline=(sandbox-exec -p '(version 1)(allow default)(deny network*)')
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
"$py" lab/validation/split_guard.py "$d"/cases/{ali-*-full-dev,ascend-*-mixed-dev,fleurs-*-replay-dev,covost-*-dev} > "$m/development.json" || exit 1
for name in large-zh large-mandarin-v2 large-english far-large-pair; do
  base=("$d/cases" "$d/quality-$name" "$m/$name.draw.json")
  "$py" lab/validation/mono_audit.py "${base[@]}" --seed 20261219 --random 25 || exit 1
  flags=()
  case "$name" in
    large-zh) flags=(--compare "$d/quality-full-firered-aed" --compare "$d/quality-full-whisper");;
    large-english) flags=(--compare "$d/quality-english-whisper");;
    far-large-pair) flags=(--headsets "$d/headsets-dev-20261219");;
  esac
  "$py" lab/validation/mono_audit.py "${base[@]}" --export "$m/$name" --per-group 5 "${flags[@]}" || exit 1
  "$py" lab/experiments/meetings/mono_sensitivity.py "$d/cases" "$d/quality-$name" > "$m/$name/sensitivity.json" || exit 1
done
inputs=("$m/far-large-pair/blind" "$m/far-large-pair/near" "$m/large-mandarin-v2/blind")
"${offline[@]}" "$mlx" lab/validation/audit_decode.py large "$d/qwen3-asr-mlx-17/q8" "${inputs[@]}" 2>"$m/large.log" || exit 1
"${offline[@]}" "$d/starling-venv312/bin/python" lab/validation/audit_decode.py fr "$d/firered-aed-int8-models" "${inputs[@]}" 2>"$m/fr.log" || exit 1
for name in large-mandarin-v2 far-large-pair; do
  "$py" lab/validation/audit_evidence.py "$m/$name" "$m/fr.log" > "$m/$name/evidence.json" || exit 1
done
```

### 独立验证前检查来源

分组以原始录音或会话为单位。自建拼接回放应在 reference.json 的 source_recordings 列出全部原始录音 ID，保留 source_clips、说话人、原声哈希。将调参来源标为 dev 或 used_for_tuning。三组使用 dev、validation、acceptance。上方抽样流程的 `$m/development.json` 只覆盖早期 41 条，不能用作独立验证的完整台账。

在项目根目录运行以下命令。仅检查台账，不读取新录音或参考稿。

```bash
d="$PWD/.cache/evaluation"
py="$d/eval-venv312/bin/python"
prior="$d/ramc-20261219/development.json"
"$py" lab/validation/split_guard.py --stage validation --prior "$prior"
```

完整台账包括 53 条开发输入。若需从现有开发目录重建，可在 zsh 中写入新文件，按源 ID 逐项核验，顺序不限。

```bash
prior=$(mktemp "$d/development.XXXXXXXX") || exit 1
"$py" lab/validation/split_guard.py \
  "$d"/cases/{ali-*-full-dev,ascend-*-mixed-dev,fleurs-*-replay-dev,covost-*-dev,earnings21-*-dev,speechio-zh00000-*-dev} \
  "$d"/ramc-20261219/ramc-*-dev > "$prior" || exit 1
"$py" lab/validation/split_guard.py --stage validation --prior "$prior" || exit 1
```

`evaluate.py run` 默认只读开发组，独立验证时指定 `--validation --prior-sources "$prior"`。实机或其他独立脚本也应先核对来源。对于已获授权并登记的验证案例目录，在转写前给 `split_guard.py` 传入 `--stage validation --prior "$prior"` 和所有验证案例路径，将成功输出的累计台账另存到新文件。最终验收前用 `--stage acceptance --prior` 加累计台账检查，运行评测时传 `--acceptance --prior-sources` 和同一累计台账。仅有开发记录不能启动最终验收。

[冻结指纹](../../lab/validation/frozen_development.json)按 ID 记录参与隔离检查的来源标识集合摘要。它能发现旧台账缺项和已登记标识的变化。另核对已曝光的历史保留组、同源关系、说话人、回放片段、文件及整条 PCM 摘要。未登记的裁切、跨库重编码和说话人别名仍可能漏检。验证组清单是否完整、样本是否有使用授权须另审。旧保留组只可查历史结果。

### 复核参考文本

每库随机抽 25 条，余下按全句删除、仅删除、仅插入、仅替换、多种错误各抽最多 5 条。随机结果仅描述当前库的参考片段，重复文本与同人录音相关，不能外推到独立用户。全文使用一次最小编辑距离对齐，边界插入归后句，末尾插入归末句。对齐结果只作索引，不是模型时间戳。标记区间仅统计其中的替换和删除。不同最优对齐可能改变局部归因。重叠顺序使用每句中点作一次冻结对照，拒绝改变同人语序。

两人先独立盲听 blind 目录，记录第一次听写，再依据 review.json 的 ID、时间回到完整原音。对会议另听 near 的同名录音。查看 evidence.json 时注意 null 表示无法验证完整性。每人保存一份 JSON，字段 reviewer、review_sha256 和 decisions。decisions 按 review.json 里的单位 ID 索引，每条含 clip_sha256、cause、text（人工核定文字）和 evidence（初听、复听和理由）。分类可选 reference、not_spoken、number_format、oral_variant、order、asr、correct、unclear，后四类保留原文。缺项、争议和不确定均为 pending。两份文件的身份和独立性需要人工确认。只生成新的诊断结果，不回写原始文件。

```bash
"$py" lab/experiments/dictation/review_diagnostic.py "$d/cases" "$d/quality-$name" "$m/$name/review.json" \
  "$m/first.json" "$m/second.json" "$m/diagnostic-v1.json"
```

### 单声道长窗复现

使用上一节设置的 d、m、py。各策略新建标签。固定 60 秒、最长停顿 60 秒、固定 120 秒依次对比。120 秒仅评测入口开放，保持温度、最大 token、每秒预算和不完整生成重试规则一致。普通话朗读将 cases 换成 `fleurs-cmn-*-replay-dev`，语言改为 auto，另用新标签。

```bash
export PATH="$d/mlx-audio-venv/bin:$PATH"
for policy in fixed longest extended; do
  flags=()
  seconds=60
  if [[ "$policy" == longest ]]; then flags=(--longest-pause); fi
  if [[ "$policy" == extended ]]; then seconds=120; fi
  "$py" lab/benchmarks/evaluate.py run --binary lab/experiments/recognition/mlx_qwen_candidate.py \
    --candidate qwen3-mlx-1.7b-8bit --model-dir "$d/qwen3-asr-mlx-17/q8" --window-seconds "$seconds" \
    --mlx-language Chinese --no-speakers --deny-network --cases 'ascend-*-mixed-dev' \
    --label "$(basename "$m")-$policy" "${flags[@]}" --resume > "$m/$policy.log" || exit 1
done
"$py" lab/metrics/quality.py asr "$m-fixed/report.json" "$m-extended/report.json"
```

## 样本与参考

| 数据组 | 样本设计与核对依据 |
| --- | --- |
| 文件转写与归属 | 独立人工标注合计至少 3 小时，覆盖清晰普通话、普通室内多人会议、中英混说、英文及计划支持的困难会议。普通和困难组各采多场，覆盖远近讲话、重叠与插话。另用足长 60 分钟、120 分钟录音测完整交付 |
| 听写 | 真实 Mac、按键和麦克风，累计至少 400 轮，分布在真实编辑器、聊天草稿与浮窗。用普通话、中英混说、术语、数字、否定和后台切换任务，记录人工参考与是否可直接使用 |
| 本地纠错 | 固定同一批 ASR 原稿，覆盖真实误识别段落、已正确的句子和关键事实。保留原稿、人工参考、候选和采用结果。包含可删填充和不可删指代、复读和有意强调、条件和否定等对照 |
| 长会与翻译 | 2 小时真实麦克风转写。另做 60 分钟中英双向字幕，含自然停顿、快速轮流、术语与关键数字，事先标注意群结束、参考译意和理解问题 |
| 人与 Agent | 10 名首次使用者，10 项仅凭公开说明的 Agent 任务。固定媒体和任务目标，记录完成、失败、耗时与人工介入 |

样本清单记录 ID、语言、场景、时长、设备、音频和标注哈希、来源及使用权限。多人标注区分说话人、重叠、未知、听不清的依据和关键发言区间。中文会议、中英混说和困难会议组各自报告。相同录音及同场切片归到同一分组，开发与独立验收按原始录音隔离。真实私有录音与参考稿留在授权环境，项目记录保存样本编号与汇总证据。

## 计分与计时

| 指标 | 口径 |
| --- | --- |
| CER、WER、混合 CER | 对全文计替换、遗漏和插入，分母为参考单位总数。中文按字、英文 WER 按词。混合 CER 对中英文按规范化字符计分，另报告英文词误差和术语命中。计分前冻结大小写、标点、简繁和数字等价规则，保留原始文本供事实核对 |
| 归属和回听 | DER 计算最终稿附着的说话人时间线，整场全局匹配匿名标签，零容差区间，包含重叠、漏判和虚报。关键观点依人工发言标注判对错、未知或缺失。回听覆盖率分母为全部标注关键发言，时间误差从已定位发言的起始时间计算 |
| 表达整理 | 盲评完整意思、关键事实、清晰度和直接可用性。逐字差异不扣分，漏掉条件、把可能改成确定或增加结论均判失真 |
| 实时延迟与完整性 | 以采集与界面或客户端的同一单调时钟为准。记录实际开口、松键、停止采样、首段出现、意群结束、首版译文、稳定文本或译文与会话结束。首段须与人工参考语义相符。漏出、超时与异常独立计失败，未出结果的样本视为超时进入时限达标率。同时报告 P50、P95、最大值、总样本数与失败数 |
| 翻译 | 人工判每个预标注发言是否完整传达原意，计漏译与关键事实错漏。报告听众答题正确数、稳定字幕被改写次数，以及分时段的延迟与滞后趋势 |
| 文件时间与资源 | 从提交到可打开完整稿计时，另记纠错额外耗时。记录实时因子、峰值进程树内存、系统压力、任务失败和冷暖启动，在模型就绪后的目标环境记录时间，质量相当再比较效率 |

混说开发评测的 `english_wer` 将参考稿和识别稿分别按全文顺序提取 ASCII 英文字母构成的词，保留词内数字与英文撇号。先执行 NFKC 和大小写折叠，将弯撇号映射为直撇号，并忽略 `[UNK]` 标记。中文与标点作为英文词的边界，独立数字不计入此项。输出英文词插入、删除、替换数及参考词数，参考词数为零时比率为 `null`，仍报告插入数。该指标不定位词的时间和说话人，不覆盖非 ASCII 字母或独立数字，未知语音对应的识别词可能计为插入；应结合混合 CER、术语和关键事实核对。

## 分组查阅

- [原稿、语言与实时对照](benchmark/01-offline.md)
- [阵列、会议与语音边界](benchmark/02-meetings.md)
- [混说、跨窗与整场回听](benchmark/03-context.md)
- [强制对齐、弱发言与说话人归属](benchmark/04-attribution.md)
- [短语分歧与空间分离](benchmark/05-separation.md)
- [英文电话、词表与金融视频](benchmark/06-office.md)
