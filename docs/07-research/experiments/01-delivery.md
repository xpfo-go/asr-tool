# 单声道交付、事实核听与收敛消融

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## 单声道会议段落边界消融（2026-12-21）

**问题。** 单词对齐留下的空隙可能有语音，也可能是静音或其他人的声音。把已归属段落的回听和字幕区间扩展到声学发言边界，能否在不增加错归的前提下减少漏计时间？

**对照。** 复用六段 AliMeeting 单路远场及三场完整 RAMC 手机开发录音。核对原音、参考和 Qwen 1.7B 8-bit 60 秒窗主稿，重建原段落。七份沿用 RC3.2 交付记录，另外两份手机录音用已存全场稿，与原始 ASR 正文相同。原稿说话人、段号、重叠状态、未归属段落和正文均不动。只在评分副本里做两种改动。

1. 已归属且无重叠提示的段落，两端向空隙中点扩展，每侧最多沿用现有段落合并上限 500 毫秒。首尾受音轨约束。
2. 在上述范围内，要求原边界严格落在唯一有效声学发言内，该发言的编号与最终段落相符。向外最多到其边缘，遇另一发言时截断。若另有初轮发言轨，也要求该轨支持唯一发言，初轮和复核之间不直接比较编号。

| 场景与方案 | DER | 漏计秒 | 误报秒 | 混淆秒 | 含未归属的 cpCER |
|---|---:|---:|---:|---:|---:|
| 单路远场原稿 | 30.01% | 134.32 | 4.13 | 0.91 | 35.26% |
| 向中点扩展 | 30.44% | 111.43 | 27.71 | 2.20 | 35.26% |
| 再限制声学边界 | 27.60% | 113.63 | 12.65 | 1.88 | 35.26% |
| 手机对话原稿 | 24.83% | 426.37 | 104.99 | 635.44 | 24.51% |
| 向中点扩展 | 34.28% | 138.12 | 761.43 | 711.54 | 24.51% |
| 再限制声学边界 | 26.91% | 247.28 | 346.97 | 670.36 | 24.51% |

**结论。** 采用整场映射，零容差，重叠参与评分。受声学边界限制后六段远场 DER 均改善，但最差一段仍为 61.71%。手机 1422、1434、1447 分别从 46.48%、15.92%、10.12% 变为 44.83%、17.59%、16.72%。保留 1422 身份标注争议。在两组中混淆时间均增加，手机误报还多出 241.97 秒。增加播放时长不能证明找回漏字，未验证用户听感。两种方案都不采用，不继续微调时长。当前正式段落保持原样，可按需带上下文回听。无标注办公录音未参与评分。复现脚本及原始分项见本机忽略目录 `.cache/evaluation/mono-transfer-20261221/` 下的 `compare.py`、`report.log`、`result.json`。

## 混说英文补词消融（2026-12-21）

**用户问题。** 中文主导的会议中，另一份识别稿能否补回漏掉的英文，同时避免凭空加词？沿用下节全部 23 份单声道开发回放及 RC3.3 原稿。ASCEND 混说 CER 为 688/6,361，达到 10% 需降至最多 636 错。英文词错 204/839，含 77 个删除。未新增录音或改动参考。

**实验。** 固定主稿为 Qwen3-ASR 1.7B 8-bit、60 秒窗。复用同音频已保存的 Whisper large-v3-turbo Q8、离线 X-ASR 30 秒窗和同一 Qwen 30 秒窗输出。先不读参考正文，将主副稿按中英文词元做全文最小编辑对齐。仅当主稿两侧词元相邻、同段、中间至多有空白，副稿两侧词元相同且夹着纯英文词，并且这些副稿词元所在的段或窗都与主段有时间交集，才建议补词。第四组要求 Whisper 和 X-ASR 对补入位置和文字完全一致。只在评分副本中插入。各模型窗口和解码条件不同，结果只用于筛选组合。未测新增推理耗时。

| ASCEND 11 份 | 补入词数 | 字符错误 / 6,361 | 英文删除 / 插入 / 替换 | 英文词错 / 839 | 字错减少 / 增加的录音数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| RC3.3 原稿 | 0 | 688 | 77 / 42 / 85 | 204 | — |
| Whisper | 2 | 695 | 77 / 44 / 85 | 206 | 0 / 1 |
| X-ASR | 7 | 687 | 72 / 44 / 88 | 204 | 1 / 2 |
| Qwen 30 秒 | 4 | 686 | 75 / 44 / 85 | 204 | 2 / 1 |
| Whisper 与 X-ASR 一致 | 0 | 688 | 77 / 42 / 85 | 204 | 0 / 0 |

**漏词诊断。** 再用参考稿与每份识别稿分别做英文词对齐。主稿的 77 个删除位置中，Whisper、X-ASR 和短窗 Qwen 分别对上 13、14、5 个。前两者合计覆盖 23 个不同位置，共同对上 4 个，三者共同对上 0 个。共同的 4 个都在 spk20 的同一句，另外两位说话人均为 0。X-ASR 补词后，原删除位置仅 1 个转为匹配。编辑对齐会随新增词和重复词变化，不能从删除总数减少推断找回了多少词。

**跨场景。** SpeechIO 6 份中文演讲各组均为 116/5,057 字错。CoVoST 6 份英文朗读中 Whisper 补词让 WER 从 15/333 升至 17/333，其他组不变。一次核听中，英文朗读的 `curriculum` 只听到一次，副稿重复。混说 `the interesting for this` 中未听清副稿额外的 `thing`。两处均留待人工复核。

**现有复核能做什么。** 用当前 `fact_review.attach` 比较 23 份主稿副本与已有 Whisper 稿，混说 7 条提示中 4 条涉及中英分歧，另两组均无中英提示。77 个删除中，只有 13 个所在参考发言与中英提示的回听范围相交。参考只有整句时间，同一句还可能有其他分歧，不能据此计算漏词召回率。

针对共同命中的唯一一句，用 RC3.3 的 `task run --qwen -l zh --check-facts` 重新识别整份 `ascend-spk20-ses4-mixed-dev`。首段主稿为“回来我上 elementary school”，副稿为“when I was in elementary school”。直接补词会保留冲突的中文。实跑给出 1.04–6.72 秒回听提示，导出的 90,880 个采样与原音一致。除计时字段外，结果与已有两份稿的复核回放一致。正文、窗口、段落时间与未开复核的主稿一致。单次核听倾向英文读法，待人工复核。其余 22 份只回放已存稿件。

**决策。** 不上线自动补词或投票。保留可选回听，原始分数不变。未证明独立办公录音泛化。停止在这批输入上调补词规则。证据保存在 `.cache/evaluation/rc33-english-consensus-20261221/`。依次用评测环境运行 `propose.py`、`score.py` 复算 92 组结果。`check.sh` 记录单份实跑，`review.py`、`verify.py` 核对提示、原音、原稿和评分。候选和分数重复计算的文件指纹一致。

## RC3.3 单声道交付复现（2026-12-21）

**目的。** 确认已选研究配置经过正式文件入口、段落切分和字幕导出后，用户实际收到的文字是否仍保持原稿质量。先验证 53 条开发来源，再固定其中 ASCEND、SpeechIO、CoVoST 三个开发组的全部 23 份单声道回放。没有打开独立验证或最终验收录音。三组均为已用过的公开片段回放，不代表自然连续会议。只测一次，不据此选模型或调参数。

**条件。** M2 Pro、16 GB，RC3.3 的 `SHA256SUMS` 摘要为 `b3b852231dde33d5605e3d300ff897affdbc1da8d63438fd4a804c710ab9c6e9`。使用 `asr-file task`，ASR 工作进程禁网。模型为 Qwen3-ASR 1.7B 8-bit，独立 60 秒窗，温度 0，关闭文本整理、说话人和额外复核。逐条核对音频、参考、既有研究输出的 SHA-256 及模型和设置。同一录音分别按原有规则给原始 ASR 和交付段落计分。分组累计错误数除以累计参考量，不取逐份百分比均值。

| 开发回放 | 份数和语言 | 旧研究稿、RC3.3 原稿、段落三者同分 | 最差单份 | 删除 / 插入 / 替换 | 累计音频 / 出稿秒数 |
| --- | --- | --- | ---: | ---: | ---: |
| ASCEND 混说 | 11，zh | CER 688/6,361 = 10.82% | 18.22% | 225 / 146 / 317 | 1,163.08 / 119.63 |
| SpeechIO 中文演讲 | 6，zh | CER 116/5,057 = 2.29% | 3.92% | 21 / 12 / 83 | 1,413.35 / 114.63 |
| CoVoST 英文朗读 | 6，auto | WER 15/333 = 4.50% | 7.55% | 1 / 1 / 13 | 210.48 / 36.33 |

**交付。** 23 份原稿分别与 `quality-large-zh`、`speechio-20261219-fixed`、`quality-large-english` 中对应的原稿全文完全一致。388 段按顺序合并、去空白后与原稿一致。46 份 SRT 和 WebVTT 逐条核对正文、编号（SRT）及毫秒起止，FFprobe 解析的起点和时长也一致。累计出稿 270.59 秒，未计后续字幕导出。最高采样进程树 RSS 约 2.08 GiB，不含 GPU 驱动等分配。55 窗中 54 窗回听索引为 aligned，1 窗为 partial。索引齐全不能证明声学时间准确。

**混说英文。** 按现有英文分词，原稿与段落的英文 WER 均为 204/839（24.31%），删 77、插 42、替 85。全稿英文词对齐中，把参考词按本句左右去空白后紧邻汉字、其他位置分组。先单列 `uh/um/erm/ah/hmm`，将未知标记视作隔断。相邻组删或替 64/307（20.85%），其他组 79/511（15.46%），口语填充词组 19/21。另有 42 个插入无法归给参考词。以上分组比例不含插入，不能代替 WER。逐份留出一份再统计，差距仍同向，但 spk12 两组只有 17.11% 和 16.72%，spk20 为 31.82% 和 18.31%，spk7 为 12.50% 和 9.52%。只有三个说话人，不能据此判定切换语言是原因。

**参考和分窗。** 全文最小编辑对齐投到参考片段，插入归后句，末尾归末句。ASCEND 中有未知标记的 22 个片段合计 180 个错误，不能把这些错误都归因于标注，未扣除。参考时间横跨 60 秒切点的 ASCEND 片段 9 个，28/381 字错，余下 204 个片段 660/5,980 字错。SpeechIO 跨窗 19 个片段 20/520 字错，余下 173 个片段 96/4,537 字错。分组只描述整个片段，不能确定错误发生在切点或由切窗引起。两组均无全文对齐时整条参考全部删除的片段，这不排除句内漏字。

**核听线索。** 保留全部参考与原始分数。仅作单次诊断，未完成双人独立盲听，以下均待人工复核。

- SpeechIO 单列英文词为 31/37 错。两段金融演讲的参考把缩写拆为字母，原稿连写。两份分别产生 14 和 12 个英文词错误，但每份抽取的英文字母串均逐字一致。字母串相同不能证明含义或位置完全一致。
- `gIvg5f_U7PE-0` 的 147.991–152.622 秒，参考为 California，原稿写作“加利福尼亚”，Whisper 为“卡利福尼亚”。英文检索可能失配。另一个切片 `gIvg5f_U7PE-1` 的 67.005–70.709 秒，参考为 ASML，原稿为 SML，Whisper 为“斯麦尔”，既有停顿切窗为“埃斯迈尔”。疑似专名缺字与音译混杂，不据此新增专用词表。
- `Mo78NorEv-A-1` 的 57.648–63.648 秒，第一窗的“楚”没有词时间，段落 7 和两种字幕保留正文。下一窗开头是“是我第二层机构”。核听、参考稿、既有 Whisper 和停顿切窗稿均未明确支持“是我”。疑似插入，不能推断所有部分对齐都会多字。另听此前 RC3.1 两小时拼接稿中两个部分对齐点附近的原音，未发现同样明显的重复。该历史对照不计入本版成绩。

**决定。** 维持文件版冻结。混说 CER 比 10% 目标高 0.82 个百分点，按相同分母至少需净减少 52 个字符错误。现有分组未支持普遍更改切点。独立验证优先检查中英混说中的英文漏词、专名、真实否定和原音定位。不能用英文朗读结果代替混说英文或英文会议。证据保存在 `.cache/evaluation/rc33-mono-delivery-20261221/`，含 `plan.json`、各任务原稿和字幕、`run.py`、`analyze.py`、`audit.py`、`literal.py`、`verify.py`、`results.json`、`audit.json` 和校验清单。

## 关键金额与翻译定稿交付（2026-12-21）

**段落切分。** 对下文七份 RC3.2 交付稿逐一核验 SHA-256 和去空白正文一致性。854 段共 847 个相邻边界，筛查左侧以数字、汉字数词、负号或币种符号等结束，右侧以数字、日期、时间、元或百分号等开始的情况。命中 0 处。也没有发现货币符号紧接数字的样本。这次筛查无法证明其他录音没有拆分风险。保留原分段，不为合成例子调整边界。

**币种提示消融。** 复用 [OPUS 币种上下文](07-translation.md#opus-mt-currency-context-screen-2026-12-17)与[多币种](10-overlap.md#explicit-rmb-and-mixed-currency-translation-screen-2026-12-17)的 60 条历史构造输入及原译文。粗筛要求原文有“元”且译文出现美元符号或 dollar(s)。局部筛查提取以“元”结尾的数值，排除部分非金额用法和同一分句前文已指定的外币，再和译文带美元符号或单词的金额按数值匹配。仅统计触发句数，不推断真实币种。

| 已有构造组 | 句数 | 全句粗筛 | 数值配对 |
| --- | ---: | ---: | ---: |
| 普通金额及显式人民币对照 | 20 | 9 | 9 |
| 外币、非金额及机械插入反例 | 20 | 11 | 3 |
| 显式人民币与混合币种 | 20 | 11 | 1 |

配对避开了人民币货款加美元运费，能提示“人民币预算五百元”对应的 `$500`，仍会提示前一分句已经明确以美元结算的金额。它漏掉了“美元价格十五元”被译为 15 yuan，以及“零点五元”被译为时间。两组双向回放成功交付的 210 条中有 179 条中译英，其原文均不含“元”。缺少真实录音中的有效对照。**停止币种规则实验，保持原文与译文，不启用提示或自动替换。**

**有跨来源证据的改进。** 原管道能逐句报告翻译失败，但结束时无法区分最终交付缺口和已恢复的预览失败。按实际转发的原文定稿登记发言编号和版本，只在收到同版本最终译文时移除。两组历史回放共 226 条有 16 条缺译，结束事件现可直接定位全部 16 条。另用同输入压力回放和禁网 OPUS 实跑核对。[对照和限制](../../04-testing/records/01-2026-12-21.md#2026-12-21-实时翻译定稿完整性)。未改变识别模型、翻译策略或原始评分。

## RC3.2 会议归属消融（2026-12-21）

**问题。** 用户拿到一段会议稿，能否依靠段落编号确认是谁说的，尤其涉及否定和数字时？复用已选的六段单路远场开发录音及一场完整手机对话。RC3.2 本机文件包直接运行中文会议模式，比较同一任务首轮声学分段与全场复核后的归属。按相同词时间、相同段落生成器重新生成两份结果。后者逐段与交付稿的文字、正式编号、重叠与时间一致。两路均保留原文，仅空白间隔可能不同。参考稿只用于事后计分。

| 开发输入 | 原稿 CER | 首轮 DER | 交付 DER | 首轮 cpCER | 交付 cpCER |
| --- | ---: | ---: | ---: | ---: | ---: |
| AliMeeting M8004 | 14.51% | 70.19% | 25.81% | 124.09% | 33.42% |
| M8010 | 32.52% | 62.16% | 62.16% | 78.59% | 78.59% |
| M8011 | 10.48% | 46.28% | 25.69% | 71.21% | 31.95% |
| M8018 | 10.42% | 16.33% | 16.33% | 18.57% | 18.57% |
| M8019 | 12.80% | 26.56% | 26.56% | 27.20% | 27.20% |
| M8020 | 5.06% | 12.80% | 12.80% | 9.28% | 9.28% |
| 六段合计 | 14.65% | 42.85% | 30.01% | 62.51% | 35.26% |
| RAMC 1434 单场 | 6.13% | 22.61% | 15.92% | 31.20%¹ | 17.77%¹ |

¹ RAMC 有 17 个未标发言人的参考项，均为 `[*]` 或 `[LAUGHTER]`。原稿 483/7,882 字错，保留全部参考。按人诊断仅有 7,818 个参考字符可归属，全部输出仍计入。未标人的输出按插入加计，参考漏写仍计删除，cpCER 可超过 100%。不将这项已知发言人诊断混进完整参考的正式分数。远场 315/2,150 字错，其中删除 228、替换 69、插入 18。最终 cpCER 为 758/2,150，含 238 个未归属输出字符。

**为什么继续改编号的收益有限。** 对原参考和最终稿的全部时间边界分段，先按同一时刻超出一人的人数累计必漏时长，再将至少一人发言但没有正式编号的剩余一层分成三类。与 pyannote 零容差含重叠的漏判时长核对一致。以下按说话人秒计。标注时间空隙不一定意味着正文漏字。

| 场景 | 超出一人的同时发言 | 没有段落覆盖 | 重叠标记且未归属 | 其余未归属 | 漏判合计 | 混淆 | 虚报 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 远场六段 | 55.950 | 34.823 | 43.143 | 0.400 | 134.316 | 0.910 | 4.130 |
| 手机单场 | 0 | 111.069 | 56.520 | 18.563 | 186.152 | 29.957 | 28.988 |

沿用[既有理论下界方法](12-encoder.md#single-speaker-paragraph-der-bound-on-two-far-field-meetings-2026-12-17)，对每段比较最佳参考发言人的交集时长与段内无发言时长，净收益不为正时允许留空。保持未归属段为空时，即使其余段均选最优编号，远场 DER 最低仍为 29.83%，手机为 14.54%。允许给所有段选最优编号后，分别为 95.996/464.320（20.675%，三位小数）和 155.582/1,539.884（10.103%）。两种条件均高于相应的 20% 和 10% 目标。此处使用了参考答案，不是模型成绩。手机参考没有标出同时发言，不能据此认定所有重叠提示都是误报。

**数字和否定线索。** 取每条有发言人参考中的连续至少两位的阿拉伯数字或汉字数词，以及“不、没、未、无、否”单字。按全稿 CER 对齐，要求连续逐字一致、对应段落与该发言有时间交集、按整场 cpCER 最优匹配还原的发言人一致。远场否定字满足三项的从 8/17 到 9/17，另有 6 处无归属、2 处未逐字匹配。手机从 151/178 到 162/178，另有 9 处无归属、4 处编号不符、3 处未逐字匹配。数字串分别维持 8/10 和 3/6。手机两个编号不符的数字串来自同一开场发言。相同句子可以产生多条线索，单字可能没有否定含义，数字串也可能不是事实。全部保留待核听，不能据此判定关键事实、原意或观点归属正确率。

**决定。** 全场复核只在 M8004、M8011 和手机样本生效，降低了混淆，保留在实验性中文会议中。停止微调编号和把提示提升为正式标签。后续优先独立验证真实单声道会议的未覆盖发言、重叠与关键观点，保留原始时间和未知状态，不为降低 DER 拉伸段落。[交付验收与证据](../../04-testing/records/01-2026-12-21.md#2026-12-21-rc32-会议段落归属)

## Incomplete native FLAC and Apple CAF (2026-12-21)

A successful decoder exit did not establish file completeness. On two
12 s development recordings in four encodings, the original RC3.1
published four of eight truncated copies. A duration check alone would
miss CAF because the probe reported the available prefix. Check the
declared CAF data extent instead. Compare native FLAC decoded samples
with the declared track duration if present. Keep the same decoder
and existing MP3 and WAV safeguards. RC3.2 published none of these
truncated copies. All eight complete controls retained the same windows,
paragraphs, text and subtitles. No model selection or ASR scoring change.
See the [paired results and exceptions](../../04-testing/records/01-2026-12-21.md#2026-12-21-rc32-文件完整性).

## Mixed phrase lookup ablation (2026-12-21)

**Decision.** Ignore spaces between a nonnumeric Han character and an
ASCII letter after case and typography folding in MCP search. Keep
the original transcript, scoring, metadata and clip boundaries. Do not
remove all whitespace. That alternative produced five false matches in
six constructed negatives, including `New York` → `NewYork`, `A -5%` →
`A-5%` and `1 23 万` → `123万`. Old and selected lookup produced none.

**Paired diagnostic.** Reuse the same 1.7B 8-bit Chinese 60 s outputs in
`quality-large-zh` and `speechio-20261219-fixed`. Verify output and
reference SHA-256 values against the original dev reports. Extract each
ASCII letter run of at least two letters delimited by characters other
than letters, digits and apostrophes, paired with one adjacent nonnumeric
Han character on either side when available. Keep reference spacing
after baseline folding. Deduplicate per recording. Count a query once
if it occurs anywhere in the full draft using the same fold on both
sides. Check that the new function retains every previous hit.

| Dev source | Recordings with queries / total | Queries | RC3.1 hits | Source hits | Recordings gaining hits |
| --- | ---: | ---: | ---: | ---: | ---: |
| ASCEND | 11/11 | 447 | 115 | 216 | 8 |
| SpeechIO | 2/6 | 10 | 0 | 3 | 1 |

Flipping the spacing of phrases drawn from the drafts themselves gave
5/278 → 278/278 and 0/22 → 22/22. This checks formatting only. Full-text
substring hits can be partial words or different occurrences. They do
not establish citation precision, speaker identity, true recall or a
change in ASR error rates. No tuning on the remaining misses. The
[actual paragraph and audio checks](../../04-testing/records/01-2026-12-21.md#2026-12-21-混说短语检索)
use the two MCP tools with their normal paging and speaker restrictions.

Local evidence in `.cache/evaluation/rc31-mixed-search-20261221/` includes
`probe.py`, `probe.log`, per-recording JSON, `verify_probe.py` and
`verified.log`. The verification calls the source function and checks
each normalized string and the paired counts against the prototype.

## RC3.1 long file playback and speech onsets (2026-12-21)

**Question.** If a user locates the start of a sentence in a long file,
how much audio must they review, and does the returned audio include
the annotated onset? Compare the existing controls on the same unedited
RC3.1 output. The [file delivery record](../../04-testing/records/02-2026-12-21.md#2026-12-21-rc31-长文件交付)
lists the timing boundaries, cancellation and cross-entry checks.

**Sources and method.** Reuse the first three complete RAMC phone
conversations from the existing two-hour M4A replay. Confirm the original
WAV hashes, dev labels, source lengths and sample offsets using the original
assembly list. Include the next complete source only as a buffer at the
alignment boundary. Keep the original references unchanged. Use the earlier
`beam_seek.py` eligibility and prefix rule on the single chronological
transcript, with no speaker matching. Apply the benchmark normalization and
align characters globally. For each reference utterance of at least six
normalized characters, require its first four to match consecutively inside
one delivered paragraph. Keep failures in the denominator. Repeated phrases,
overlapping speech, transcript errors and annotation ambiguity all affect
these counts. The subset was not manually selected for important facts.

Pass the resulting UTF-16 ranges to the Swift `MeetingAlignment.excerpt`
implementation. Use the entire paragraph when no narrower range is available.
For a separate timing diagnostic, compare the published paragraph start and
the onset of the first matched token against the human label on the same
subset with a usable token. Use the nearest-rank P95 of absolute errors.
Playback intentionally includes context, so the beginning of an excerpt
and the timestamp of the recognized word have distinct meanings.

| RAMC source | Matched / eligible | Whole paragraph fallbacks | Sum of full / selected seconds | Usable token starts | P95 paragraph / token (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1447 | 380 / 461 | 56 | 3200.00 / 1413.84 | 365 | 8.427 / 0.070 |
| 1434 | 334 / 398 | 56 | 2785.11 / 1214.32 | 316 | 9.206 / 0.118 |
| 1422 | 309 / 363 | 47 | 2728.32 / 1179.78 | 281 | 8.991 / 0.213 |
| Total | 1023 / 1222 | 159 | 8713.43 / 3807.94 | 962 | 8.922 / 0.171 |

**Interpretation.** Replaying each matched request once, including repeated
visits to the same paragraph, reduces the summed audio length by 56.3%.
Actual human editing time was not measured. Among 962 usable starts, one
token estimate differed by more than a second. Another 61 matched openings
lacked a usable first token. There were also 199 unmatched utterances.
The conditional 171 ms P95 cannot establish the key-statement target.

The full paragraph and the selection both included 738 of 1023 annotated
onsets. In the other 285 the paragraph began later, by a median 53 ms and
at most 477 ms. Every returned interval intersected its respective reference
utterance. The existing optional 1.5 s paragraph context would include all
1023 onsets. For the largest late start on each call, actually request
both versions via the saved-document and task MCP tools. All 12 clips
matched a full decode sample by sample. Human annotation boundaries are
approximate. A late boundary alone cannot establish lost speech.

**Decision.** Retain selection playback for rapid review and use the existing
extended paragraph context for doubtful sentence openings. Adjacent speech
can belong to another person. Keep the current time boundaries and recognition
settings. Do not tune to these labels. Independent key statements, human
review time and speaker attribution remain open.

The older replay and the newly generated RC3.1 transcript gave identical
per-utterance diagnostics. Local evidence in
`.cache/evaluation/rc31-long-20261221/` includes `onsets.py`, `locate.swift`,
`candidate.onsets.json`, `candidate.onsets.log`, `context.py` and `context.log`.

## RC3 optional fact review (2026-12-21)

Should every file wait for a second recognizer? Use the same RC3 Mac
desktop replay, Qwen3-ASR 1.7B 8-bit, fixed 60 s windows, correction off
and no speaker analysis. Switch only `--check-facts` (local Whisper
large-v3-turbo Q8). Use the three existing inputs from
`product-compressed-20261220/recheck` and a private test task store.
Alternate order across inputs, one pair per input on the M2 Pro. Time
from process start through desktop replay exit, excluding input cloning
and subsequent result checks. These are single observations with
uncontrolled host load and cache state.

| Input | Mode | Run first | Off (s) | On (s) | Disagreements | Suggested listening (s) |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Delayed AAC in MP4 | zh | On | 5.118 | 6.544 | 1 | 6.00 |
| 232.33 s mixed WAV | zh | Off | 18.078 | 42.717 | 2 | 10.96 |
| 12 s English WAV | auto | On | 5.166 | 7.007 | 0 | 0 |

The draft text, paragraph fields except for review annotations, desktop
TXT and task SRT/VTT matched in every pair. The date alternatives included
2019 and 2009. Other differences concerned a repeated quantity and
the connector between presentation and debate. All three remain
unadjudicated. The review pointed to 16.96 s of audio. Each clip from
both MCP endpoints matched the corresponding samples in a full decode.
That checks extraction at the requested times. It does not establish
correct word timing or which model was right.

Keep review opt-in. It adds a full second pass and may flag differences
even when the draft is accurate. Do not tune detection on these cases.
Revisit the default only with independent evidence on missed facts,
false alarms and human review time. No reference or score changed.
Local evidence under `.cache/evaluation/unified-file-20261221/` includes
`paired.py`, `paired.log`, `paired/`, `verified_facts.py` and `facts.log`.
See the [RC3 integration record](../../04-testing/records/02-2026-12-21.md#2026-12-21-文件转写-rc3).

## Mixed speech translation coverage (2026-12-21)

**Question.** Can a Chinese-to-English subtitle keep more of the
original speech by leaving outer English clauses intact? In the previous
paced replay, the [OPUS Chinese-to-English model](https://huggingface.co/Helsinki-NLP/opus-mt-zh-en)
lost parts of mixed turns even when decoding completed. Use only existing
X-ASR finals, without changing audio, ASR or references. The comparison
concerns translation of the ASR draft. It cannot detect an error that was
already present in the source.

**Paired ablation.** The previous 170-turn far-field and mixed replay
includes 109 ASCEND finals containing both Han and Latin characters.
On nine of eleven ASCEND recordings, 24 finals had an outer English span
under the rule in `split.py`. Separate at sentence punctuation, keeping
the opening and closing English spans verbatim and translating the
remaining body once. Compare with translating the whole event, using
the same local model, four threads, six beams and 128-token cap on an
M2 Pro with the network disabled. Alternate order by event. Include
unsuccessful generations in timing and count their output as empty.

| Diagnostic on these 24 events | Whole | Separate outer English |
| --- | ---: | ---: |
| Generations passing completion, nonempty and repetition checks | 23 | 23 |
| Unmatched occurrences out of 242 English source words | 108 | 40 |
| Unmatched occurrences out of 169 outer English words | 54 | 12 |
| Median generation and decoding time | 0.384 s | 0.366 s |
| P95 including failures | 0.611 s | 0.682 s |

The count subtracts case-insensitive word frequencies in the output
from source frequencies, clipping negative differences to zero. It
ignores order, meaning, paraphrases and Chinese content. Preserving
words verbatim improves this measure by construction. Unmatched counts
fell from 62 to 32, 27 to 4 and 19 to 4 for speaker groups 12, 20 and
7 respectively. All recordings come from the same development corpus.

**Reject automatic splitting.** Turn 61 regained the group meeting
and still mentioned more than 10,000 words. Turn 156 regained the
postcard habit. Turn 71 no longer hit the token cap, but turn 49 now
hit it after generating unrelated repeated country names. Turn 162
introduced “A man is a man is a man.” The reference to an internship
in turn 54 remained absent. These examples identify risks relative to
the draft. They do not estimate semantic accuracy.

**Review without rewriting.** Keep whole-event inference. For zh-en
output with Han characters in the source, quote adjacent whitespace-
separated ASCII words that are all absent anywhere in the translation.
Compare complete words, folding case and straight/curly apostrophes.
Skip isolated words and spelled-out initials present as one abbreviation.
Return distinct original spans in source order as `english_review`.
They provide source excerpts for a listener, without introducing an
alternate translation. A word used in another context can mask a gap.
Inflection and paraphrasing can trigger review. Pure Chinese omissions,
individual terms and already mistranscribed facts remain unresolved.

Of 97 successfully translated ASCEND mixed finals in the earlier run,
29 had at least one hint. The 12 failed mixed finals are outside this
diagnostic. No independent labels were collected. Do not use this count
as the omission rate or tune the rule on these events.
[Replay and checks](../../04-testing/records/02-2026-12-21.md#2026-12-21-中英混说漏译核对).
Local artifacts in `.cache/evaluation/mixed-opus-20261221/` include
`screen.py`, `split.py`, `run.py`, `rows.jsonl`, `analyze.py` and
`analyze.log`. The split implementation remains outside the adapter.

## OPUS CPU threads (2026-12-21)

**Decision.** Retain four intra-op threads per translation worker.
Allow an explicit `--cpu-threads 2` for lower CPU use on a shared Mac.
The lower setting saved compute time but lost deliveries in the burst
test. Keep the same models, precision, search widths, queue policy,
2.5 s deadline and error handling. No new recordings or model downloads.

**Isolated inference.** M2 Pro, 16 GB, on AC power. Network denied,
Python 3.12.10, PyTorch 2.6.0, Transformers 4.49.0, local Marian OPUS
zh-en (six beams) and en-zh (four beams), 128 generated tokens maximum.
Vary only [PyTorch intra-op threads](https://docs.pytorch.org/docs/stable/generated/torch.set_num_threads.html).
Use the previous 56-turn alternating and 170-turn burst inputs. For each
source, take the midpoint of each of twelve equal index ranges of its
routable finals in the primary direction. Warm both settings, alternate
order within pairs. Measure tokenization through decoding, excluding
thread setting and startup. All 48 pairs produced identical token IDs.

| Source | Four threads, CPU s | Two threads, CPU s | Four threads, elapsed s | Two threads, elapsed s |
| --- | ---: | ---: | ---: | ---: |
| RAMC | 37.175 | 22.349 | 8.822 | 9.035 |
| AliMeeting single channel | 29.929 | 18.311 | 7.142 | 7.185 |
| ASCEND | 24.383 | 15.216 | 5.823 | 5.813 |
| CoVoST | 14.304 | 10.008 | 3.389 | 3.410 |

Process CPU time fell 37.7% in total. Elapsed time increased 1.1%.
This is a resource tradeoff. Power, battery life and thermal throttling
were not measured.

**Bidirectional stream.** Replay the complete existing event sequences
through separate processes with six seconds for model startup. Use
absolute submission times, paired endpoint previews and finals, and
reverse the order of configurations for the burst. Include startup and
shutdown in cumulative child CPU time. P95 below covers successful
finals from sending the final source event to reading its translation.
The 1.2 s count uses the same source clock. The product threshold starts
at the end of a meaningful spoken unit and requires separate evaluation.

| Input cadence | Threads per direction | Translated | Within 1.2 s | Successful P95 | CPU s |
| --- | ---: | ---: | ---: | ---: | ---: |
| CoVoST / RAMC alternating, 0.60 s | 4 | 53/56 | 51 | 1.010 s | 165.47 |
| Same | 2 | 53/56 | 51 | 0.995 s | 82.62 |
| AliMeeting / ASCEND, 0.35 s, mixed source zh | 4 | 103/170 | 8 | 2.451 s | 275.90 |
| Same | 2 | 97/170 | 8 | 2.437 s | 146.93 |

All source events were preserved. Each final got exactly one matching
translation or explicit error for its revision and interval. On alternating
turns the 53 translations, three year warnings, two repetition errors
and one direction error agreed. Under overload, 87 translations were
common and identical, 16 succeeded only at four threads and 10 only at
two. Delivery fell from 25 to 20 of 48 on far-field turns and from 78
to 77 of 122 on mixed turns. Four threads had 67 timeout or deadline
errors. Two had 72 plus one repetition. Timing varies with host load,
so these single paired runs do not establish a stable throughput gap.
Do not use successful-only percentiles to claim continuous coverage.

Artifacts in `.cache/evaluation/opus-cpu-20261221/` include
`four.py`, `two.py`, `paired.py`, `runs.jsonl`, `paired-summary.log`,
`replay.py`, `replay.log`, `compare.py`, `comparison.log`, event logs
and per-turn results. See [audio and CLI checks](../../04-testing/records/02-2026-12-21.md#2026-12-21-实时翻译线程消融).

## Selected text playback (2026-12-21)

**Integrity check.** Compared the concatenated ASR window texts, saved
full text and concatenated paragraph bodies after removing whitespace in
the same 12 saved drafts used below. All three agreed in each file.
This rules out a change in non-whitespace characters during paragraph
delivery in these examples. Errors already in the ASR windows remain.

**Paired comparison.** Use the same selected text and existing
[forced alignment](16-alignment.md#forced-alignment-and-frozen-text-2026-12-19) in
both arms. Compare listening to the paragraph with listening to the
intersecting whole tokens plus up to 1.5 s on each side inside that
paragraph. Retain the full paragraph for ambiguous hits. The probe
selects each match of a fixed expression covering digit strings, Chinese
numeral runs and common negative markers. These include false positives
and fragments of dates. Repeated hits in one paragraph count separately.
The lengths below include all fallbacks. No playback startup time or
human reaction time was measured.

| Saved draft | Shorter / selections | Median seconds, full → selected | Sum of seconds, full → selected |
| --- | ---: | ---: | ---: |
| Mixed speech | 28 / 33 | 8.16 → 3.08 | 325.12 → 133.30 |
| English call, auto | 33 / 50 | 9.36 → 3.48 | 447.12 → 286.40 |
| Bilingual review | 11 / 14 | 11.92 → 3.08 | 153.36 → 56.64 |
| Stereo meeting | 9 / 13 | 5.04 → 2.62 | 67.12 → 31.58 |
| MP3 | 9 / 13 | 8.80 → 3.08 | 104.48 → 38.66 |
| Mobile WAV | 2 / 3 | 12.00 → 3.32 | 36.00 → 18.48 |
| MP4 | 2 / 3 | 12.00 → 3.32 | 36.00 → 18.48 |
| MP4 with delayed audio | 3 / 3 | 12.021 → 3.32 | 36.06 → 10.12 |
| 60 min concatenation | 538 / 621 | 8.64 → 3.08 | 5192.40 → 2097.76 |
| 120 min concatenation | 1060 / 1229 | 8.56 → 3.08 | 10309.04 → 4230.28 |

Two short English files had zero matches. Several files share source
audio. Use the table for playback engineering only. All 1,695 shortened
intervals contained the selected tokens according to the saved index,
287 used full paragraphs. Checking against the same index cannot establish
the acoustic accuracy of that index. No change to ASR scores, references
or the 53 development inputs. Keep the explicit action and whole-paragraph
alternative. Stop tuning on these recordings.

Local evidence in `.cache/evaluation/selection-20261221/` includes
`screen.py`, `measure.swift`, `run.sh`, `intervals.log`, `check.py`,
`check-verified.log`, `player.swift` and `player.log`.

## Aligned short subtitles (2026-12-21)

**Question.** Can a user reduce unusually long subtitle cues from an
existing local draft while keeping the displayed words, speaker attribution
and paragraph clock? Compare the same 11 saved Qwen drafts from the
desktop export regression. Report the already studied 1,720.8 s Earnings21
English call separately. Long concatenations and repeated source material
are engineering checks. No new evaluation inputs were collected.

**Method.** Count an ASCII body character as one column and other
characters as two. Count speaker labels separately from the body. A cue
over 84 columns, or over seven seconds and 42 columns, is eligible.
The initial inventory used Unicode East Asian width and found 337 cues
over 84. The implementation's simpler estimate counts one pair of curly
quotes differently, giving 338. Use the latter consistently below. Neither
method measures rendered pixels. These are design heuristics, independent
of ASR acceptance thresholds.

Use only complete aligned windows. Require the ordered letters and
numbers of the paragraph to match the time-indexed tokens. Split at the
next token's start near a clause or word boundary. Retain original text
slices and the first and last timestamps. Avoid crossing neighboring
paragraphs. Skip corrected or mismatching passages. The final variant
requires at least one second and at most 20 estimated body columns per
second on each side. It leaves existing short or fast cues intact.

| Inputs and variant | Cues | Over 84 columns | Over 7 s | Under 1 s |
| --- | ---: | ---: | ---: | ---: |
| 11 drafts, paragraph default | 1,851 | 338 | 800 | 176 |
| Token cuts | 2,711 | 8 | 85 | 176 |
| With fact protection | 2,707 | 8 | 92 | 176 |
| With fact and speed protection | 2,706 | 8 | 93 | 176 |
| English call, paragraph default | 266 | 136 | 112 | 15 |
| Token cuts | 468 | 8 | 8 | 15 |
| With fact protection | 467 | 9 | 8 | 15 |
| With fact and speed protection | 437 | 41 | 15 | 15 |

**Trade-off.** The basic variant split numbers such as 12,200 and
122,000 at the comma. Seven suspect cuts in the call, including amounts
and durations, were absent after protecting adjacent number and unit
expressions. This targeted check cannot establish general fact accuracy.
With fact protection alone, time above 20 body columns per second on the
call went from 72.40 s to 190.16 s. Adding the speed guard restored 72.40 s
while leaving more long cues. On the mixed recording, time above that
rate went from zero to 1.28 s and back to zero. Its cue-level P95 still
increased from 13.65 to 16.99 columns per second. No reading preference
or acoustic alignment claim follows.

**Decision.** Offer the guarded variant as a per-export opt-in. Keep
paragraph export unchanged and end this screen. See the [desktop
checks](../../04-testing/records/02-2026-12-21.md#2026-12-21-桌面短字幕).
Local results under `.cache/evaluation/short-captions-20261221/` include
`v1`, `safe` and `paced` outputs and summaries, `measure.py`,
`pace.py`, `check.py` and the cut logs.

## Schedule and decimal protection (2026-12-21)

**Problem.** The Swift light-edit check compared weekdays and numbers
but could miss a reversal of AM/PM, a change from next to last Friday,
or a change from three point five to three to five million. Eight schedule
mutations and five decimal/range pairs in both directions passed the old
plain text and protected acoustic checks. Local cleanup already caught
two schedule changes. These are deterministic regression cases, excluded
from recognition scores.

**Ablation.** Replayed the same 58 saved logs from 29 development inputs
as in the empty-review experiment. Kept audio hashes, references, engine
events, order and scorer fixed. Disabled optional text correction. Compared
the baseline, strict time matching on both text and audio, and a policy
allowing the acoustic pass to supply a day part only when the streaming
text contains none. The latter still protects explicit AM/PM clock values
and relative weekdays. Only three delivered segments changed under strict
matching. Each was worse by whole-transcript edit distance.

| Bilingual restart group | Scoring units | Baseline errors | Strict time | Allow missing day part | Plus spoken decimal |
| --- | ---: | ---: | ---: | ---: | ---: |
| AliMeeting single channel | 2,150 characters | 723 | 733 | 723 | 723 |
| ASCEND mixed | 6,361 characters | 1,318 | 1,321 | 1,318 | 1,318 |
| Earnings21 English calls | 10,637 words | 3,703 | 3,715 | 3,703 | 3,703 |

The rejected revisions contained 晚上, 下午 or morning plus other words.
The deltas measure the cost of rejecting each whole revision. They cannot
establish the correctness of a specific time. All other groups were
unchanged. The selected policy preserves the baseline text for every one
of 1,625 finals and adds three read-only comparisons plus a time topic on
six existing ones. Total review entries rise from 792 to 795.

**Text correction.** Keep time checks strict for text-only proposals.
Preserve the position of 点, 點 or point between neighboring quantities
in both paths. The decimal change had no incremental effect on these logs.
Separately replayed 72 stored text proposals from six previous local runs
on the same 12 source passages (49 distinct pairs). Both plain correction
and cleanup accepted 21 of 72 before and after, with identical decisions
per proposal. These controls do not estimate the prevalence of schedule
errors or the real-world benefit of correction.

**Decision.** Keep the regression fixes and end this rule screen. Day-part
additions can still be wrong. Lexical checks cannot verify which person
or event a time refers to. No new model runs, benchmark inputs or reference
changes. Independent fact retention and real microphone trials remain
open. See [desktop and MCP checks](../../04-testing/records/02-2026-12-21.md#2026-12-21-日程与金额纠错保护).
Local evidence in `.cache/evaluation/time-review-20261221/` includes
`baseline.swift`, `strict.swift`, `time.swift`, `final.swift`, `pairs.py`,
`run.sh`, `compare.py`, per-policy decisions, replay JSONL and score logs.

## Empty dictation review ablation (2026-12-21)

**Question.** When streaming ASR returns no text, can the user inspect a
rejected local acoustic candidate without silently adding words? The old
comparison required two nonempty texts and missed every such final. The new
read-only view requires an empty streaming pass and empty delivered text,
a rejected final review and a valid candidate containing a fact cue, at
least two English words or at least two Han characters. Users can filter
for likely gaps or for numbers, currencies, dates, durations and negations.

**Paired design.** Replay 58 saved engine logs from 29 existing development
inputs through the old and new Swift transcript code, with text correction
off. Each input occurs under two modes. Keep the audio hashes, reference,
event order and scorer fixed. Across 1,625 finals, the delivered UTF-8 text
matched historical desktop output byte for byte and all 586 previous
comparisons survived. The old view showed 0 of 250 empty finals with a
candidate. The new view showed 206 across 13 logs, including 66 with a fact
cue. **No delivered CER or WER changed.**

For diagnosis only, insert one candidate at its utterance position and
rescore the whole transcript against the unchanged reference. Each row
counts events by the direction of the change in character errors for Chinese
and mixed inputs or word errors for English. Restart and continuous use the
bilingual streaming model. English uses the English dictation mode.

| Development source | Mode | Logs | Empty with candidate | Shown | Fewer errors | Same | More errors |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| AliMeeting single channel | Restart | 6 | 20 | 17 | 16 | 1 | 0 |
| AliMeeting single channel | Continuous | 6 | 6 | 2 | 2 | 0 | 0 |
| RAMC phone | Restart | 3 | 1 | 0 | 0 | 0 | 0 |
| RAMC phone | Continuous | 3 | 3 | 2 | 2 | 0 | 0 |
| ASCEND mixed | Restart and continuous | 22 | 1 | 0 | 0 | 0 | 0 |
| CoVoST English | Restart | 6 | 3 | 2 | 1 | 1 | 0 |
| CoVoST English | English | 6 | 0 | 0 | 0 | 0 | 0 |
| Earnings21, two mono and one downmix | Restart | 3 | 204 | 183 | 162 | 19 | 2 |
| Same Earnings21 calls | English | 3 | 12 | 0 | 0 | 0 | 0 |
| Total | | 58 | 250 | 206 | 183 | 21 | 2 |

**Ablation.** Exposing every candidate would add 250 comparisons, with
186 individual insertions reducing errors, 35 ties and 29 increases.
Filtering hides 44, including 3 beneficial, 14 tied and 27 harmful
insertions. On the three English calls in English mode, inserting all 12
together raises word errors from 2,481 to 2,492 out of 10,637 words. In
bilingual restart mode on those same calls, inserting all 183 displayed
candidates together reduces errors from 3,703 to 2,830 but adds 81 insertion
errors. Inserting all 204 instead yields 2,841 errors and 93 extra insertions.
Joint edits can change the alignment, so these totals are scored separately.

**Decision.** Keep English dictation for all-English speech. Retain read-only
review and stop tuning this filter on these inputs. In the three bilingual
call logs, selecting the combined fact filter cuts the full list from 386 to
219 entries. Review burden remains substantial. Neighboring segments may
already contain part of a number, and a lower edit distance can still hide
a change of meaning. No independent listeners adjudicated these candidates.
The call-heavy distribution, absence of new mixed-language hints and reused
inputs preclude a general accuracy claim. Reconsider automatic insertion
only with independent evidence on omissions, hallucinations, key facts and
editing effort.

**Local evidence.** Under `.cache/evaluation/empty-review-20261221/`,
`before.swift`, `main.swift` and `run.sh` capture the comparison,
`impact.py` scores the unfiltered and filtered counterfactuals, and
`summary.py` aggregates `before.jsonl`, `final.jsonl` and
`impacts-final.json`. See `all.log`, `final.log`, `summary.log` and
the [desktop replay record](../../04-testing/records/02-2026-12-21.md#2026-12-21-听写漏段核对).
The live 0.6B checkpoint was unavailable. No new inference, downloads,
microphone trials or changes to installed software were involved.
