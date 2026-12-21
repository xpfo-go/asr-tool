# 英文电话、词表与金融视频

[返回总览](../04-benchmark.md) · 从仓库根目录执行，先按总览设置 Python 路径。

## 连续英文电话会议与事实复核

选用 [Earnings-21](https://github.com/revdotcom/speech-datasets/tree/c05ab6fd8b4b627d123c922a22a39e993dd37635/earnings21)。保留 Eval-10 不动，剩余录音按时长升序，每个行业最多一条，取前三条开发录音。只下载所选 MP3、NLP 文件、实体标签。原始文件按 Git 对象 ID 验证，不接收下载截断或错误页面。录音、标注与导出片段保留在本地缓存，不随产品分发。Rev.com 对文本及相关对齐文本文件指定 CC BY-SA 4.0，不能据此推断音频可再分发。

两场原生单声道，一场立体声按左右各 0.5 下混。统一 16 kHz PCM16。同一份 WAV 评估两个系统，保留其各自的解码、VAD 和切分机制。关闭说话人和整理，自动语言，无提示词。参考使用原始 token 流。项目全文 WER 沿用原归一化，数字、标点等会影响与上游 fstalign 的可比性。单独保留无逐词时间的参考，重叠秒数、DER、回听误差和按段纠错收益均不可据此验收。

以下 zsh 命令从项目根目录执行。仅首次准备时使用 --download。已准备的录音及台账不覆盖。Whisper 使用有完整运行依赖的本机二进制。每轮使用新标签，将下方标签中的日期改为新的运行编号，记录模型与二进制哈希。推理断网，下载仅在准备阶段。

```bash
d="$PWD/.cache/evaluation"
py="$d/eval-venv312/bin/python"
n="$d/office-20261219"
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
"$py" evaluation/datasets/office_calls.py "$n" --download || exit 1
"$py" evaluation/metrics/office_facts.py "$d" "$n/draw.json" || exit 1
"$py" evaluation/validation/split_guard.py --prior "$d/mono-20261219/development.json" \
  "$d"/cases/earnings21-*-dev > "$n/development.json" || exit 1
export PATH="$d/mlx-audio-venv/bin:$PATH"
common=(--no-speakers --deny-network --cases 'earnings21-*-dev' --resume)
"$py" evaluation/benchmarks/evaluate.py run "${common[@]}" --candidate qwen3-mlx-1.7b-8bit \
  --binary research/recognition/mlx_qwen_candidate.py --model-dir "$d/qwen3-asr-mlx-17/q8" \
  --window-seconds 60 --label office-20261219-qwen > "$n/qwen.log" || exit 1
"$py" evaluation/benchmarks/evaluate.py run "${common[@]}" --candidate whisper \
  --binary "$d/native-candidate-build/asr-tool" --model-dir "$HOME/.cache/whisper" \
  --label office-20261219-native-whisper > "$n/whisper.log" || exit 1
w="$d/office-20261219-native-whisper"
q="$d/office-20261219-qwen"
for run in "$w" "$q"; do
  "$py" evaluation/metrics/office_facts.py "$d" "$n/draw.json" --run "$run" --output "$run/facts.json" || exit 1
  "$py" research/recognition/money_probe.py "$d" "$run" "$run/value.json" || exit 1
done
"$py" research/recognition/office_review.py "$d" "$n/draw.json" "$w" "$q" "$n/paired"
```

在诊断结果中，literal_match 表示整场一次词序对齐后，标注范围内的词连续且字面一致。保留小数、币种、正负号、百分号，金额和数量还检查紧随的数量级或单位。人名、公司、日期、专业缩写分项报告。NEGATION_CUE 仅检查英文否定词形，不能判定否定对象是否正确。上游 wer_tags 可嵌套、重叠，部分 MONEY 只标数量级或近似词，禁止相加推算实际事实正确率。

money_probe 独立统计参考中带美元符号的数字，要求两侧紧邻词同时匹配。用十进制定点数比较明确的数字金额、美元和美分写法。缺单位、英文拼读、缺上下文等保留未决。区间省略相同数量级也可能触发差值。原始 WER 和原标签检查结果均保留。

每场识别前按全部实体和否定词形随机抽 25 项。每系统从剩余不匹配项按类别各补抽最多 2 项。paired/blind 保留原音裁剪，先盲听，再使用 paired/review.json 的两个系统上下文和参考。时间范围依据 Whisper 输出段落估算，首尾各放宽一秒。被删内容仅按相邻段落定位，遇到不确定回听原文件。未经双人复核，不变更任何分数。

双系统否定分歧提示用相同开发录音的两份原稿。检查对应 WAV 标识与输出哈希，逐段比较最小编辑对齐中否定词形数量有差异的区间。只生成待回听提示，不读参考文字、不自动改稿。同一数量的不同否定、同样的错识和否定对象变化仍可能漏报。不同语言、复读和汉字构词会造成误报。

```bash
"$py" research/recognition/negation_review.py "$w" "$q" > "$n/negations.json"
"$py" research/recognition/negation_review.py "$d/quality-full-whisper" "$d/quality-large-zh" > "$n/negations-mixed.json"
"$py" research/recognition/negation_review.py "$d/quality-english-whisper" "$d/quality-large-english" > "$n/negations-read.json"
```

## 独立资料词表对照

先按上一节固定 Earnings-21 三场业务电话原稿。本轮只取两场原生单声道。另用原有 ASCEND 混说、CoVoST 英语朗读开发回放作无关资料对照。使用 [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) 的上下文能力和 [MLX Audio](https://github.com/Blaizzy/mlx-audio) 0.6.12 的 hotwords 接口。参考 [Earnings-21 词表说明](https://github.com/revdotcom/speech-datasets/tree/c05ab6fd8b4b627d123c922a22a39e993dd37635/earnings21/bias_lists)，其两套词表均使用了参考答案，全部排除。

只使用在会议前形成的 2019 财年公开年报。pdftotext 26.11.0 保持版面抽文本，至少出现两次，按频数降序、同频按字典序，取含多个大写字母的词前 20 和连续首字母大写的短语前 10。不增删常用词，不用录音原稿、参考文本或实体标注选词。原件、清单、明文提示及识别结果仅留在本机开发缓存。本实验入口的命令行和清单会记录提示内容，仅限公开资料。

沿用上一节的环境变量和模型路径。为复现使用新的目录名。先保存资料、冻结生成脚本和词表，再按下面的顺序逐一解码。每组均禁网，不加说话人分析或纠错。

```bash
set -e
prefix=context-repeat01
v="$d/$prefix"
mkdir "$v"
base=https://www.annualreports.com/HostedData/AnnualReportArchive
curl -fsSL "$base/a/NASDAQ_ACRX_2019.pdf" -o "$v/NASDAQ_ACRX.pdf"
curl -fsSL "$base/o/NYSE_OGS_2019.pdf" -o "$v/NYSE_OGS.pdf"
"$py" research/recognition/context_terms.py "$v/NASDAQ_ACRX.pdf" > "$v/ACRX.json"
"$py" research/recognition/context_terms.py "$v/NYSE_OGS.pdf" > "$v/OGS.json"
shasum -a 256 research/recognition/{context_terms,mlx_qwen_candidate}.py evaluation/benchmarks/evaluate.py \
  adapters/recognition/qwen/qwen_mlx.py "$v"/{ACRX,OGS}.json > "$v/preflight.sha256"
function run_context_control() {
  local label="$1" language="$2" pattern="$3" doc="$4" terms=""
  if [[ -n "$doc" ]]; then terms=$(jq -er '.terms|join(", ")' "$v/$doc.json"); fi
  "$py" evaluation/benchmarks/evaluate.py run --binary research/recognition/mlx_qwen_candidate.py \
    --candidate qwen3-mlx-1.7b-8bit --model-dir "$d/qwen3-asr-mlx-17/q8" --window-seconds 60 \
    --mlx-language "$language" --no-speakers --deny-network --cases "$pattern" \
    --label "$prefix-$label" --prompt "$terms" --resume > "$v/$label.log"
}
run_context_control 4367318-related auto earnings21-mono-4367318-dev ACRX
run_context_control 4384683-unrelated auto earnings21-mono-4384683-dev ACRX
run_context_control 4384683-related auto earnings21-mono-4384683-dev OGS
run_context_control 4367318-unrelated auto earnings21-mono-4367318-dev OGS
run_context_control mixed-unrelated Chinese 'ascend-*-mixed-dev' ACRX
run_context_control english-unrelated auto 'covost-*-dev' ACRX
run_context_control mono-repeat auto 'earnings21-mono-*-dev' ''
run_context_control mixed-repeat Chinese 'ascend-*-mixed-dev' ''
run_context_control english-repeat auto 'covost-*-dev' ''
shasum -a 256 -c "$v/preflight.sha256"
"$py" research/recognition/context_compare.py "$d" "$v" "$q" mono
"$py" research/recognition/context_compare.py "$d" "$v" "$d/quality-large-zh" mixed
"$py" research/recognition/context_compare.py "$d" "$v" "$d/quality-large-english" english
```

比较前校验原文档摘要、重新提词、重算原始错误数，核对录音、参考、窗口边界、模型、配置、提示、输出和日志。以同版本无提示复跑为基线，另报与历史原稿是否逐字一致。每个标注项按 ID 逐项记录得失。按词表项计算全文出现次数，忽略大小写，保留英文词边界。仅统计从基线缺口中补回的次数和超过基线与参考较大值的次数。位置不一致、同形异义和普通词可能影响结果，不能据此判定幻觉或术语正确率。

## 中文金融视频片段回放

[SpeechColab 原始目录](https://github.com/SpeechColab/Leaderboard) 将 ZH00000 标为已公开的调试集，涉及经济、金融、货币方面的视频会议和论坛演讲。使用 [yuekai 的 Parquet 封装](https://huggingface.co/datasets/yuekai/speechio_test/tree/bdba6aa3daeddb2996eaa31c44bbdf633a07a31f/SPEECHIO_ASR_ZH00000)，仅本地研究，不再分发。原始视频许可和采集设备未知。封装的 test 字段保留，项目中整个来源划入开发，不得用于独立验收。[第三方书面稿版本](https://huggingface.co/datasets/TaurenMountain/Speechio-Formal) 把 ZH00020、ZH00021 描述为会议，上游分别列为纪录片和汽车短视频。未使用其场景分类、书面稿或音频。

按片段编号最后一个下划线前的完整前缀分组，保留包含下划线的视频 ID。封装 speaker 列不作为真实说话人。每源排序后从前后两半各随机抽连续 32 个片段，按固定种子抽取。编号相邻不保证时间相邻。中间插入 1 秒静音，首尾不加静音。保留全部原始标注和重复音频，记录相邻片段尾首至少 256 个样本的完全匹配，静音也可能匹配。拼接只测识别和分窗，不测实时、原音起点、DER 或观点归属。

在项目根目录沿用业务电话部分的环境与模型。首次准备时下载单个 Parquet，脚本固定版本、文件摘要、来源、采样率、声道、位深和时长。已生成的材料与实验输出用新目录保留，勿覆盖。命令中 speechio-20261219 是首次运行标签。

```bash
set -e
j="$d/speechio-20261219"
mkdir "$j"
url=$("$py" -c 'from evaluation.benchmarks.speechio_replay import SOURCE; print(SOURCE)')
curl -fsSL "$url" -o "$j/zh00000.parquet"
"$py" evaluation/benchmarks/speechio_replay.py "$d" "$j/zh00000.parquet"
"$py" evaluation/validation/split_guard.py --prior "$n/development.json" "$d"/cases/speechio-zh00000-*-dev > "$j/development.json"
common=(--no-speakers --deny-network --cases 'speechio-zh00000-*-dev' --resume)
qargs=(--candidate qwen3-mlx-1.7b-8bit --binary research/recognition/mlx_qwen_candidate.py \
  --model-dir "$d/qwen3-asr-mlx-17/q8" --window-seconds 60 --mlx-language Chinese)
"$py" evaluation/benchmarks/evaluate.py run "${common[@]}" "${qargs[@]}" --label speechio-20261219-fixed > "$j/fixed.log"
"$py" evaluation/benchmarks/evaluate.py run "${common[@]}" "${qargs[@]}" --longest-pause --label speechio-20261219-longest > "$j/longest.log"
"$py" evaluation/benchmarks/evaluate.py run "${common[@]}" --candidate whisper --binary "$d/native-candidate-build/asr-tool" \
  --model-dir "$HOME/.cache/whisper" --label speechio-20261219-whisper > "$j/whisper.log"
"$py" research/dictation/replay_diagnostic.py "$d" "$j/review" "$j-fixed" "$j-longest" "$j-whisper"
```

抽样台账在识别前固定随机 25 条，分层抽样在固定窗结果中排除随机样本后按各类最多 5 条补充。review/blind 用于原音盲听。review/review.json 保存原参考、同一全局对齐下各系统的文字和分层依据。review/summary.json 按视频来源列总错、删、增、替换及完整命中片段数。否定、数字、语气字和英文字母分别只查原稿对应字符被删或替换的数量，包含构词成分，无法反映语义或新增内容。人工裁决仍按普通录音复核协议。

另外在每条盲听片段上重新运行 Qwen 和 FireRedASR2，供复核时对照长窗中的文字。每段核对音频摘要和生成完整性。两模型相同的非空异文仍留待人工复核。

```bash
offline=(/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)')
"${offline[@]}" "$d/mlx-audio-venv/bin/python" evaluation/validation/audit_decode.py large \
  "$d/qwen3-asr-mlx-17/q8" "$j/review/blind" 2>"$j/large.log"
"${offline[@]}" "$d/starling-venv312/bin/python" evaluation/validation/audit_decode.py fr \
  "$d/firered-aed-int8-models" "$j/review/blind" 2>"$j/fr.log"
"$py" evaluation/validation/audit_evidence.py "$j/review" "$j/fr.log" > "$j/review/evidence.json"
```

补充诊断 output_integer_forms 从原稿中寻找阿拉伯整数，保留标点、正负号及相邻上下文，用 number_audit.inspect_numbers 反查参考稿中的对应中文读法。分母随系统输出变化，不能据此比较数字召回或修正 CER。首次运行保留原 summary.json，增加该字段的重算结果在 summary-v2.json，其余统计逐项一致。
