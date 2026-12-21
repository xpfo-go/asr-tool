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
