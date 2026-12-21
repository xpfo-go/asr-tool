# 单声道会议核听与可信交付

2026-12-21，M2 Pro、16 GB。基线 `cf42182`。沿用[产品指标](../../01-requirements/02-product-goals.md)和开发录音，独立验证与验收集封存。

## 谁说了这句话

Qwen 文件会议模式已经按词对齐。短应答在声学边界附近容易留空，长段可能混入提问和回答。对照只换归属方法，保留 Qwen3-ASR 1.7B 8-bit 中文提示、60 秒窗、词时间和原有重叠警告。决定采用前同时检查 DER、含未归属的 cpCER、短句和新增错归。通过改编号降低总体分数但增加错归时，停止自动替换。

[WhisperX](https://github.com/m-bain/whisperX/blob/main/whisperx/diarize.py) 按词和各说话人相交时间投票。第一组只在未归属词有唯一胜者时采用，重叠仍留空。第二组复用[OpenMOSS 联合识别](22-meetings.md#full-mobile-conversations-and-cross-window-identities)的 27 窗输出。按字符对齐，双方时间相交、文字完全相同才投票。每个窗口内两个编号互为过半多数才建立映射。仅替换能完整对应单一编号的词。两组都从词重建段落，整体评分采用 [pyannote](https://github.com/pyannote/pyannote-audio) 零宽容、计重叠和 [MeetEval](https://github.com/fgnt/meeteval) 全场排列。

| 开发组 | DER | cpCER | 未归属字占比 | 混入多人的段数 | 短句匹配字正确归属 / 疑似错归 |
| --- | ---: | ---: | ---: | ---: | ---: |
| RAMC 三场原稿 | 24.83% | 24.51% | 2.61% | 11 | 474 / 133 |
| 相交时间投票 | 24.68% | 24.24% | 2.40% | 11 | 479 / 134 |
| 联合识别对齐 | 24.01% | 23.15% | 2.08% | 8 | 558 / 98 |
| AliMeeting 六段单路原稿 | 30.01% | 35.26% | 12.27% | 5 | 38 / 0 |
| 相交时间投票 | 29.93% | 35.07% | 12.16% | 5 | 38 / 0 |
| 联合识别对齐 | 29.83% | 34.88% | 12.16% | 5 | 38 / 0 |

短句最多四字。疑似错归和多人同段按全文匹配且参考时间与交付段相交的字符统计，固定原稿 cpCER 映射。RAMC 有 50 条参考缺少身份，cpCER 只用有身份的参考，交付稿未知字仍计错。三场原稿 CER 5.50%（删 302、插 358、替 563），远场 14.65%（228、18、69），三种策略正文完全一致。远场与别人同时发言的参考句共 1,134 字，删除 216 字，含同一句内未重叠部分。RAMC 未标出相交的异人发言，无法推断重叠漏识。单路最差 M8010 的 CER 32.52%、DER 62.16%、cpCER 78.59% 均未变。

三场手机对话中，单纯投票使疑似错归从 3,035 增到 3,045，停止。联合识别降至 2,986，1434 的 DER 从 15.92% 降至 14.24%，1447 从 10.12% 降至 9.70%。最差 1422 的 DER 从 46.48% 降至 46.09%，疑似错归却从 2,826 增至 2,829。该录音的[编号争议](19-dictation.md#unresolved-identity-discrepancy)仍待核听。远场两段受益、四段持平。联合识别另需一次推理，且存在新增错归，只验证能否提示核听，保留主稿、段号和已知标签。关键观点原意与归属仍待人工标注。

复算用 [word_assignment.py](../../../lab/experiments/meetings/word_assignment.py) 和[测试](../../../tests/evaluation/test_word_assignment.py)。将已归档的 RC3.2 六段单路和 1434、file-level 的 1422 与 1447 分别放到 `meet/<开发编号>/{transcript,reference}.json`，同级 `joint/` 放 mono-joint 的 whole 单路和 long 手机输出，文件名为 `<开发编号>.<从零开始的窗号>.json`。在评测环境执行 `python -m lab.experiments.meetings.word_assignment datasets/reports/trust32/meet/*`，逐份核对指纹与原段落，输出仅含汇总、匿名编号和文件摘要。

## 共享模型已就绪但没有重叠提示

[原有复核器](../../../src/adapters/recognition/qwen/speaker_draft.py)只认目录软链接，公共缓存生成的是目录内逐文件链接。改为检查目录是否可用，继续由加载器验证每个权重。手动软链接和缺少可选模型的路径均保留[回归测试](../../../tests/evaluation/test_overlap_hints.py)。

用前述六份单路原音，依次在基线和修复版执行 `asr-tool FILE --qwen-meeting -l zh -o NEW.json`。修复前六份均无复核记录。修复后有三份共六处候选，生成 4 条 `speaker_hint`，另三份无候选。排除新增提示后，六份段落逐字段一致，仍不将重叠中的候选人写成发言人。六次命令总耗时 56.92 → 72.92 秒，每版一次，包含进程和模型启动。额外时间只适用于选择会议模式且有符合条件的重叠，普通文件默认关闭说话人。

## 短句归属只提示核听

[可选命令](../../05-usage/cli.md#核对短句是谁说的)在原稿之外写一份带 `speaker_checks` 的 JSON。[产品实现](../../../src/adapters/recognition/qwen/speaker_checks.py)复用公共缓存的 [MOSS 0.9B](https://huggingface.co/OpenMOSS-Team/MOSS-Transcribe-Diarize/tree/10304d926740cf5a5cee05a268086e3265197910)，每次最多处理 300 秒，按窗用 Python SequenceMatcher 对齐，避免新增运行依赖。与研究中的全文最小编辑对齐分开复测。重叠段不投票。时间、文字、原模型归属均不改。

| 开发组 | 需听段落 | 段长合计 | 提示数 | 可比字中原稿疑似错归 / 未知 / 原稿正确 | 候选疑似错归 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 六段单路 | 5 | 0.80 秒 | 5 | 3 / 2 / 0 | 0 / 5 |
| RAMC 1422 | 28 | 9.84 秒 | 30 | 14 / 21 / 8 | 17 / 43 |
| RAMC 1434 | 103 | 48.32 秒 | 111 | 57 / 57 / 2 | 2 / 116 |
| RAMC 1447 | 18 | 6.16 秒 | 20 | 1 / 24 / 0 | 0 / 25 |

九份归档回放，段长不含回听上下文。只计匹配字且词时间与参考句相交的部分。提示数、字数和实际观点数不同。1422 的结果说明直接改发言人会出错。两次从原音独立实跑，1434 和 1447 的全部提示与归档回放一致，分别增加 218.78、190.21 秒，RTF 0.117 和 0.098，系统报告峰值 footprint 5.43 和 5.37 GiB。原稿与输出剔除新字段后完全一致。保留为按需核听，停止自动重标。

[单元测试](../../../tests/evaluation/test_speaker_checks.py)覆盖重复短句、时间、平票、重叠、缺窗和编辑稿。[Agent 回归](../../../tests/integration/agent_transports.py)对照 stdio、HTTP MCP 和 REST。两场手机录音分别抽查首末提示段，MCP 取得的上下文共四段，解码采样与原始 WAV 对应区间一致。只证明按指定区间取音准确，不能证明观点起点误差达标。

## 全篇复核与只听高风险段

用户希望少等第二遍识别，也要知道第一遍漏掉的风险。参考 [Whisper.cpp](https://github.com/ggml-org/whisper.cpp) 在本机的加载方式，沿用产品 Whisper large-v3-turbo Q8。固定 Qwen 原稿。全篇复听与[局部复听](../../../lab/experiments/recognition/selective_review.py)均调用 `--whisper --no-speakers`，只改变音频覆盖和相应启动次数。按主稿中的数字、日期和金额标志、否定、条件或大写缩写选段，两侧各加两秒，合并相交区间。只要耗时或提示覆盖不能跨组保持收益，就保留全篇。复算命令为 `python -m lab.experiments.recognition.selective_review BINARY AUDIO_WAV TRANSCRIPT_JSON NEW_DIRECTORY`，输入使用开发录音与对应的原稿。

| 单声道开发录音 | 复听秒数 / 总秒数 | 分段数 | 全篇 → 局部墙钟秒 | 提示条数 | 同段同类 |
| --- | ---: | ---: | ---: | ---: | ---: |
| ASCEND 11 份 | 470.63 / 1163.08 | 28 | 99.12 → 54.27 | 7 → 4 | 2 |
| SpeechIO 6 份 | 888.63 / 1413.35 | 46 | 78.32 → 93.86 | 1 → 0 | 0 |
| AliMeeting 6 份 | 164.06 / 457.93 | 16 | 38.44 → 30.70 | 5 → 3 | 2 |

每份先全篇后局部，各一次，含进程启动和切片，不含主稿识别。原稿没写出的数字无法保证触发。切片还改变了语境，13 条全篇提示只重合 4 条。分歧不是标准答案，不能说局部漏掉了 9 个事实。停止按主稿筛片，不给产品增加第二套调用方式。已有未标注的办公录音保留为流程诊断，不计正确率。

## 数字没变，单位或限制变了

[Microsoft Recognizers Text](https://github.com/microsoft/Recognizers-Text)将数量与单位一起解析，[NeMo 文本归一化](https://github.com/NVIDIA/NeMo-text-processing)区分读法和写法。本轮只在已对齐的两个文本片段中比对明确的单位、上下限和日程差异，避免引入大型词法运行时。沿用 `number` 核听提示，不换算单位或自动改稿。

[可复现实验](../../../lab/experiments/recognition/fact_perturbations.py)从三场手机、六段远场、六段财经和十一份混说的原稿各取首个至少十字符的段落，在副本末尾附上相同的短句。每次只换一处，两种方向都测。按不同短句对计数，26 份上下文不能算 26 次独立事实。运行 `python -m lab.experiments.recognition.fact_perturbations TRANSCRIPT_JSON ...`。

| 构造对照 | 基线提示 | 新版提示 |
| --- | ---: | ---: |
| 相同数值、不同单位 | 0/4 | 4/4 |
| 数量上下限相反 | 0/3 | 3/3 |
| 半点及日期前后 | 0/2 | 2/2 |
| 原有金额、日期、百分比和否定 | 5/5 | 5/5 |
| 同义或相同对照误提示 | 3/6 | 3/6 |

[产品对比器](../../../src/adapters/recognition/qwen/fact_review.py)和[测试](../../../tests/evaluation/test_fact_review.py)另验证 8 种变化。对真实 23 份开发原稿和 Whisper 全篇副稿重跑比较命令，13 条原提示及片段均保持，未发现新提示。仅比较文本与分配时间的五次中位数为 60.9 → 62.0 毫秒。收益限于构造的明确冲突。公里与千米、公斤与千克、半点与三十分仍可能误提示。未证实 99% 事实正确率，保留可选 `--check-facts`。
