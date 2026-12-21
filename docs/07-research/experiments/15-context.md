# 历史上下文、近讲与全场对照

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Short causal history and endpoint delay (2026-12-18)

Separate time waiting for the end of the final covering segment from
time between that cut and the last covering final. Count endings with
no nonempty final separately. Do not sum the percentiles.

| Three initial excerpts | Late by cut | Late after cut | No text | In time / 67 |
| --- | ---: | ---: | ---: | ---: |
| Native | 42 | 11 | 4 | 10 |
| MLX 6 s soft | 19 | 4 | 0 | 44 |
| MLX 2 s independent | 0 | 7 | 0 | 60 |
| MLX 2 s context check | 0 | 12 | 0 | 55 |

Use rolling audio and a forced text prefix from up to three preceding
closed segments, inspired by the Qwen continuation study above. For
each new segment strip trailing sentence punctuation from the prompt
and only emit new text. Fall back to a standalone decode for an empty
continuation. Never reassign earlier audio or edit earlier finals.
This assumes prior ASR was right and can propagate mistakes. Reset on
empty text and between files. All tests below are offline-network,
paced single-channel development replays using 1.7B 8-bit with Chinese
selected for both preview and final, without speaker processing.
Compare the earlier three starts and three more from M8011, M8019 and
M8020, previously used for spatial analysis. Total 457.93 s, 2150
characters, 147 annotated utterances. These are not held-out meetings.

At 1.6 s the first preview is scheduled at 400 ms, next after 320 ms.
All 321 endpoint intervals matched across conditions. The two variants
with history had identical final text at every endpoint. The 1.28 s
condition moves both preview intervals to 320/240 ms. Count a stable
opening only when the first two normalized reference characters (one
for a single-character utterance) align consecutively in overlapping
final segments and both become stable within the first second. This is
a retrospective diagnostic vulnerable to ambiguous overlap alignment.
It does not measure semantic acceptability of a preview.

| Cap / history | Errors | CER | Correct by +2 s | Worst end P95 | Onsets with a change ≤1 s | Stable openings ≤1 s | Withdrawn chars |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.60 s / none | 508 | 23.63% | 1728 | 1.799 s | 140 | 57 | 567 |
| 1.60 s / finals | 395 | 18.37% | 1793 | 1.930 s | 139 | 46 | 1005 |
| 1.60 s / both | 395 | 18.37% | 1793 | 1.903 s | 137 | 47 | 282 |
| 1.28 s / none | 549 | 25.53% | 1706 | 1.492 s | 142 | 56 | 599 |
| 1.28 s / both | 384 | 17.86% | 1805 | 1.634 s | 142 | 51 | 334 |

The 1.28 s pair used the same script hash and exactly 383 identical
segment ranges. Errors fell on each excerpt (111→69, 144→134, 55→32,
129→78, 68→49, 42→22). Insertions fell from 109 to 45, deletions
from 288 to 241, substitutions from 152 to 98. Stale previews skipped
rose from 4 to 42. Worst onset-to-change P95 was 1.154 s with history,
excluding two utterances without any update during speech. All 147
utterances intersected nonempty text delivered by end + 2 s, which
does not imply their content was preserved. Short clips spanning
several updates can receive text belonging to another voice.

With 1.28 s history, 44/81 nonoverlapping starts and 7/66 overlapping
starts had a stable opening within one second. Utterances overlapping
for at least half their duration account for 173 of 241 deletions.
The worst recording M8010 still had 134/369 errors. Treat the 1.28 s
condition as a research candidate only. Independent real-time sessions,
factual checks and a comparison on continuous mixed speech remain open.

### ASCEND timed development runs (2026-12-19)

The longest run per validation speaker/session containing mixed speech
and gaps of at most one second yielded 707.65 s (105 zh, 36 en, 47 mixed).
Missing sound was replaced by zeros. The 12 [UNK] markers remain in
the published character scoring convention. This differs in content
from the fixed-gap mixed-only control. See the [paired results](../../04-testing/records/06-2026-12-19.md#2026-12-19-混说实时切分).

For fixed 640 ms, adaptive 320 ms and 1.28 s history respectively,
deletions/insertions/substitutions were 139/60/151, 143/52/156 and
143/228/199. Correct characters finalized by end + 2 s were 1460,
3044 and 3546. Late at cut / late after cut counts were 110/18,
20/4 and 0/2. Worst CER was 13.86%, 16.44% and 57.93%. The short
policy also changed language prompting and preview cadence. Its original 320-token
continuation produced a 141-character repetition on one 1.28 s interval.
With a 32-token cap and independent current-audio fallback, the aggregate
was 435/3902 character errors (11.15%), English WER 112/424 (26.42%),
122/188 stable openings, 474 boundaries inside labelled clips, and worst
per-run end P95 1.77 s. Both 32 and 64 triggered one final fallback each at 14.56 s on ses1-spk20, verified from run_end.
This improved the repetition case but remained worse in character errors
than the adaptive long-window control. It does not justify a product default.
A paired 64-token cap retained identical transcript errors and stable-opening count; its worst per-run end P95 increased slightly from 1.77 to 1.82 s. No reason to keep the larger cap emerged. A two-second cap reached 10.46% CER and left 16 post-cut deadline violations. A four-second cap with a causal deadline after a detected energy dip reached 369/3902 errors (9.46%), English WER 103/424 (24.29%), 253 boundaries inside labelled clips, zero post-cut deadline violations, and worst end P95 1.75 s. On six AliMeeting continuous excerpts, the same settings slightly reduced CER (361/2150 vs 384/2150), but worst per-recording end P95 rose from 1.52/1.63 to 3.76/4.39 s, and on-time correctly matched characters fell from 842/963 to 841/913. It therefore fails the meeting real-time latency gate and is not recommended as a general live policy. A 2-second cap on the same six AliMeeting excerpts reached 2.13/2.28 s worst per-recording end P95 and correctly matched 849/1062 and 956/1088 reference characters by end + 2 s, respectively. It improved deadlines over the 4-second condition but still missed the hard limit and raised CER in the second batch. A 1.6-second cap on the mixed set worsened to 530/3902 errors (13.58%) despite eliminating post-cut overruns. A 3-second cap yielded 411/3902 errors (10.53%) with worst per-run P95 of 1.69 s, just missing the mixed CER target. Automatic final-language decoding under the four-second endpoint policy reduced English errors to 99/424 (23.35%) but raised total CER to 418/3902 (10.71%) and reduced stable openings from 111 to 108. The Chinese-final condition remains better on total errors. Passing an automatic-language setting into the history prompt raised CER to 403/3902 (10.33%) while English WER stayed 104/424 (24.53%), so the Chinese history prompt remains the better measured condition. Removing history entirely under the same 4-second endpoint settings raised CER to 509/3902 (13.04%) and English WER to 124/424 (29.25%), supporting bounded historical context for this development set.

#### Intermediate 1.8-second causal deadline probe (2026-12-19)

To check an intermediate max window against the matching 2-second condition, the 1.8-second setting was tested with the same Chinese prompt, history preview, adaptive endpoint, 32-token fallback and causal pause deadline. The fixed CLI did not expose 1.8 seconds, so a temporary wrapper in ignored `.cache/evaluation/run_deadline18.py` called the same `mlx_live_probe.replay` function without changing the tracked probe. Model SHA-256, source WAV hashes, endpoint schedule and event stream were verified by the existing scorer.

On the 11 ASCEND reconstructed runs, CER was 464/3902 (11.89%), English WER 124/424 (29.25%), worst per-run end-to-final P95 1.72 s, and 3553/3902 reference characters were correctly delivered by end + 2 s. There were no late-at-cut or late-after-cut utterances; 356 boundaries fell inside labelled source utterances. Against the matching 2-second Chinese-history-preview setting, the 1.8-second condition had 56 more character errors (408/3902 vs 464/3902) and 66 more boundaries inside labelled speech, while its worst per-run end P95 fell from 2.43 to 1.72 s. It still missed the ≤10% mixed CER target. The 1.6- and 3-second runs used automatic language without history preview, so they are not direct prompt-controlled comparisons.

The same candidate was paced over the six existing 60-second AliMeeting excerpts. It scored 375/2150 CER errors (17.44%), compared with 389/2150 (18.09%) for the 2-second setting. Its worst per-recording utterance-end P95 was 2.11 s versus 2.28 s at 2 seconds. Correct characters delivered by end + 2 s were 1809/2150 versus 1805/2150, and late utterance counts were 4 versus 10. Two of six recordings still exceeded 2 seconds at end-to-final P95, and maximum onset-to-text P95 was 1.14 s. The 1.8-second cap improved the paired 2-second baseline on these measures, but did not pass the per-recording latency gate or the difficult-meeting accuracy target. These are six short development excerpts, not independent acceptance meetings or real microphone sessions.

A subsequent 1.7-second probe on the same six excerpts scored 368/2150 errors (17.12%), delivered 1823/2150 correct characters by end + 2 s, and had 10 late utterances. The worst end-to-final P95 rose to 2.15 s, with three recordings above 2 seconds; maximum onset-to-text P95 rose to 1.33 s. Relative to 1.8 seconds, utterance count rose from 307 to 316 and skipped stale previews from 37 to 58. Maximum per-recording input-lag P95 rose from 0.46 to 0.50 s, while endpoint-wait P95 fell from 1.78 to 1.71 s. Thus tightening the hard cap did not improve overall delivery latency. Increased decoding cadence and compute lag are plausible contributors, but this single pass does not isolate the cause. It did not meet the latency or accuracy gates. The 1.7- and 1.8-second runs were each performed once per recording without repeated randomized order, so small score and timing differences remain screening evidence.

Stage timing was then captured on a repeat 1.7-second R8007 four-speaker excerpt. The 167 history-preview continuation calls took a median 0.267 s, P95 0.335 s and maximum 0.369 s. The 18 independent `decode_windows` calls took a median 0.137 s and maximum 0.235 s. This supports measuring endpoint wait and accumulated preview lag separately from single-call model time; it does not by itself prove which work dominates across meetings.

To shorten the post-dip wait, a separate six-recording probe changed the causal pause deadline from 16 frames (1.28 s) to 12 frames (0.96 s), with the 1.8-second hard cap and all other settings held constant. Aggregate CER rose from 375/2150 (17.44%) to 388/2150 (18.05%); matching characters delivered by end + 2 s changed from 1809 to 1806, and late utterances remained 4. Worst end-to-final P95 improved only from 2.11 to 2.09 s, leaving one recording over 2 s. The four-speaker R8007 excerpt itself worsened from 1.98 to 2.09 s and from 128 to 132 CER errors, while some other excerpts became faster. The energy-dip deadline did not provide a reliable gate-passing setting and was not adopted.

#### Removing interim history-preview continuation (2026-12-19)

With the max window and final history unchanged, history continuation was disabled for provisional previews. The existing six 60-second AliMeeting excerpts produced identical final text in every recording, with identical aggregate final CER, at both 1.8- and 2-second limits. At 1.8 seconds, worst input-lag P95 fell from 0.46 to 0.39 s, worst onset-to-text P95 from 1.14 to 0.91 s, and stale previews from 37 to 4; worst end-to-final P95 was nearly unchanged at 2.11 vs 2.12 s. At 2 seconds, worst input-lag P95 fell from 0.45 to 0.40 s, worst onset-to-text P95 from 1.12 to 1.02 s, and stale previews from 34 to 7; worst end-to-final P95 was 2.28 vs 2.28 s. Correct characters delivered by end + 2 s remained 1809/2150 at 1.8 seconds and 1805/2150 at 2 seconds. This reduces transient preview lag without changing the final transcript, though it does not by itself meet the sentence-end latency gate.

A final screen combined no history preview with the 2-second hard cap and a 12-frame (0.96 s) causal pause deadline on the three slowest excerpts. It still left the R8007 four-speaker excerpt at 2.12 s end-to-final P95 and 132/369 CER errors. The other two excerpts were below 2 s, but the screen was incomplete and showed no reliable route to passing all recordings. Shortening the pause deadline remains unadopted.

Further hard-cap screening with no history preview was limited to the same R8007 four-speaker excerpt. At 1.7 seconds it reached 2.038 s end-to-final P95, 127/369 CER errors and zero stale previews. At 1.6 seconds the end-to-final P95 fell to 1.907 s, but CER worsened to 138/369 and onset-to-text P95 rose to 1.071 s; six stale previews returned. The shorter cap traded recognition accuracy and first-text latency for a narrowly passing end P95 on this one excerpt. It was not extended to the full six-recording set.

The 2-second no-preview logs show per-recording endpoint-wait P95 values from 1.25 to 1.92 s, input-lag P95 from 0.36 to 0.40 s, and effectively zero finalization time after the endpoint. The four recordings whose end-to-final P95 exceeded 2 s had endpoint-wait P95 values of 1.68–1.92 s. This points to endpoint waiting as the larger latency component in these excerpts, while the 12-frame deadline helps only when a detectable energy dip occurs. P95 components are not additive, so this is a diagnostic direction, not a causal attribution. The next comparison should record whether each delayed reference utterance closed at the causal pause deadline, the hard cap, or the ordinary quiet-frame endpoint, then measure premature-cut errors by cause.

[Silero v6.2](https://github.com/snakers4/silero-vad/blob/v6.2/src/silero_vad/utils_vad.py)
inspired a stateful CPU endpoint screen with 0.50/0.35 hysteresis.
At a 10 s cap and 224 ms silence, 16 clips were already late at cut
vs 20 for adaptive RMS, with 105 vs 89 cuts inside clips. No ASR
benefit is established. The short-history failure at ses1-spk20
13.28–14.56 s generated 141 characters including a long repetition.
A 32-token continuation budget with independent retry recovered
“it makes me” before “really relaxed”. All eleven runs verified. The only exact two-part English split found at adjacent finals within the same reference clip for both guards was “environment” + “al”. This check misses substitutions, omissions, and longer splits.
# 47 段中英混说独立解码提示对照（2026-12-19）

从 ASCEND validation 中 11 组最长的混说实时重建回放，选取全部 47 段被标为 mixed 的源始发言，逐段独立解码，比较 Qwen3-ASR 1.7B 8-bit 的 auto 与 Chinese 语言提示。此探针隔离了提示设置，未保留连续实时上下文，也不代表完整会议表现。

| 提示 | 字符错误/参考字符 | CER | 英文词错误/参考英文词 | 英文 WER |
|---|---:|---:|---:|---:|
| auto | 212/1411 | 15.02% | 60/176 | 34.09% |
| Chinese | 166/1411 | 11.76% | 45/176 | 25.57% |

Chinese 提示在该固定样本中两项指标均较低，但整段独立解码仍明显高于实时混说目标，不能据此直接改线上默认值。不同语言提示会改变中英切换及尾句识别，需在更完整的连续音频和预先冻结的提示策略上复验。样本参考与回放存在截断、源间静音补齐等限制，分层结果仅用于诊断。

逐段配对计数进一步显示，CER 在 7/47 段下降、2/47 段上升、38/47 段不变；英文词错误在 6 段下降、2 段上升、39 段不变。CER 的绝对错误数差为 -46，英文词错误数差为 -15，改善集中在少数片段，例如 00372 和 00432 各减少 16 个字符错误，00957 则增加 7 个。按 11 个会话-说话人组进行探索性 cluster bootstrap，Chinese-auto 的错误率差 95% 区间约为 CER [-7.16, -0.36] 个百分点、英文 WER [-20.0, -1.53] 个百分点。聚类数仅 11，区间不应当作确认性显著性结论；它表示当前样本有方向一致的信号，但需要独立连续音频复验。

错误回看说明差异并非单纯的语言检测问题。00432 的 Chinese 输出保留了 auto 漏掉的“我觉得这个”，但两种提示都没完整识别尾部。00957 的 Chinese 输出把英文 “Hiking” 识成 “Happy”，并把 “Hong Kong” 写成“香港”；该段因此比 auto 多 7 个字符错误。00444 中 auto 将“在这个”译写为“In this”，Chinese 保留中文，整体字符更接近参考。提示选择会改变文本语言呈现和词汇，不能把较低总 CER 当成每段更可靠的保证。

产物：`.cache/evaluation/mixed-clip-manifest-v3.json`、`mixed-clip-run-v4.json`、`mixed-clip-summary-v4.json`。生成脚本为 `tests/evaluation/mixed_clip_probe.py`。模型标识为 `mlx-community/Qwen3-ASR-1.7B-8bit`，权重 SHA-256 `bf304b009cc7eca79283056f787b44c952d24ac22cec787b39732bba3c23c13c`。

#### Endpoint-cause attribution on continuous AliMeeting replays (2026-12-19)

The final intervals in the six 2-second no-history-preview logs were reconstructed from the exact source PCM and logged endpoint settings, then matched by start and end time. The classifier labels a final as audio end, hard cap, causal pause deadline, or ordinary quiet-frame endpoint. All 296 final intervals matched. Eight annotated reference utterances were delivered more than two seconds after their reference end; seven were covered by a final closed at the 2-second hard cap and one by ordinary quiet. No late utterance in this sample was assigned to the causal pause deadline. In the three-recording 12-frame pause-deadline subset, all 169 final intervals matched; five late reference utterances were all covered by hard-cap finals.

This is an association between the late utterance's covering final and the endpoint cause, not a controlled estimate of the latency caused by that endpoint. Reference utterances can cross final boundaries, and the same audio may be segmented differently under another cap. The result makes long uninterrupted speech reaching the hard cap the next targeted latency/accuracy probe. Compare a small set of hard caps with repeated, randomized paired runs and score both transcript errors and end deadlines before considering a policy change. The temporary classifier is `.cache/evaluation/analyze_endpoint_causes.py` and is ignored by Git.

#### Randomized repeat of the 1.8 s vs 2 s cap pair (2026-12-19)

To check repeatability, all six fixed AliMeeting excerpts were replayed once more with a seeded randomized condition order. The Qwen3-ASR 1.7B 8-bit model, Chinese recognition and finals, adaptive endpoint, four quiet frames, 16-frame causal pause deadline, no interim history continuation, three final-history turns, 32-token continuation budget, and 160 ms stale-preview limit were held constant. Only the hard cap changed between 1.8 and 2.0 seconds. The scorer verified the source PCM fingerprints and endpoint coverage for both conditions. Each final transcript was identical to the prior run at the same cap across all six excerpts.

| Hard cap | Character errors / reference characters | Correctly matched characters within end + 2 s | Worst per-recording end-to-final P95 | Worst onset-to-text P95 |
|---|---:|---:|---:|---:|
| 1.8 s | 375/2150 (17.44%) | 1809/2150 | 2.123 s | 0.919 s |
| 2.0 s | 389/2150 (18.09%) | 1805/2150 | 2.277 s | 1.025 s |

Per-recording CER and deadline counts matched the previous run exactly. Timing P95 values shifted only slightly, consistent with the randomized pair results and the prior screening. The 1.8-second cap reduced aggregate transcript errors by 14 and improved the worst end-to-final P95 by about 0.15 s, but R8007 M8011 still exceeded the 2-second end-to-final gate at 2.123 s. The cap is a reproducible improvement on this six-excerpt development set, not a passing live policy. It has not been tested on broader languages, real microphones, or independent meetings. Raw logs, condition order, and scores are under ignored `.cache/evaluation/cap-pair-repeat-20261219/`.

#### Randomized 1.6 s vs 1.8 s hard-cap screen and 1.6 s repeat (2026-12-19)

A seeded randomized six-excerpt paired run compared 1.6 and 1.8 second caps with all other settings held at the preceding 1.8-vs-2-second experiment. Both sets of endpoint intervals and PCM fingerprints passed the scorer. A second fixed-order 1.6-second pass then repeated all six excerpts. Every final transcript was identical between the two 1.6-second passes, with the same per-excerpt character-error counts.

| Hard cap | Character errors / references | Correctly matched characters within end + 2 s | Worst end-to-final P95 | Worst onset-to-text P95 | Stale previews across six excerpts |
|---|---:|---:|---:|---:|---:|
| 1.6 s, first pass | 384/2150 (17.86%) | 1807/2150 | 1.962 s | 1.080 s | 34 |
| 1.6 s, repeat | 384/2150 (17.86%) | 1807/2150 | 1.957 s | 1.075 s | 59 |
| 1.8 s paired pass | 375/2150 (17.44%) | 1809/2150 | 2.128 s | 0.912 s | 7 |

The 1.6-second condition kept every per-recording end-to-final P95 below 2 seconds in both passes, while adding nine final character errors relative to 1.8 seconds, losing two correctly matched characters by the deadline, and worsening worst onset-to-text P95 above the 1-second target. The repeated transcript and timing summary support that this is a stable trade-off on these excerpts. It does not meet the accuracy or first-text gates and should not be adopted as the general policy. Stale previews varied between runs, which makes preview scheduling a potential source of timing variation. The next screen varies the stale-preview threshold.

#### Interim preview scheduling under a 1.6 s hard cap (2026-12-19)

The next two six-excerpt randomized screens kept the 1.6-second hard cap and final history constant. Reducing the stale-preview cutoff from 160 to 80 ms left final transcripts, CER (384/2150), and correctly matched characters within end + 2 seconds (1807/2150) unchanged. It increased skipped stale previews from 69 to 120. Worst per-recording input-lag P95 was effectively unchanged (0.540 vs 0.539 s), and worst onset-to-text P95 improved only 12 ms (1.100 to 1.088 s). The tighter cutoff is not useful on this set.

Error stratification on the 1.6-second paired run located 196 of 384 character errors in reference regions annotated as majority-overlap speech, including 169 deletions. This is 51% of all errors in the six excerpts. Partial-overlap regions contributed 92 errors, and non-overlap regions contributed 50, with remaining errors being insertions. This indicates that another endpoint-only search is unlikely to reach the 15% accuracy target by itself. The next recognition experiment should focus on recovering lexical content in overlapping speech without introducing speaker labels into the live path, and score it jointly with the already measured latency envelope.

#### First provisional update cadence at a 1.6 s cap (2026-12-19)

A seeded randomized pair on all six fixed excerpts compared the first provisional update after three 1280-sample frames (240 ms) with four frames (320 ms). Both conditions kept a three-frame second cadence, 160 ms stale-preview limit, 1.6-second hard cap, and the same final-history and pause settings. All source PCM fingerprints and endpoint intervals passed validation. Every final transcript was identical between the two cadence settings.

The three-frame setting kept CER at 384/2150 and correctly matched deadline characters at 1807/2150. It reduced worst input-lag P95 from 0.532 to 0.453 s and worst end-to-final P95 from 1.971 to 1.902 s. However, stale previews increased from 69 to 86, and worst onset-to-text P95 regressed from 1.089 to 1.145 s. Five excerpts improved in onset P95, while R8001 worsened to 1.145 s. The earlier cadence does not meet the 1-second onset target across this set, so it is not adopted. Logs and scores are in ignored `.cache/evaluation/firstpreview-pair-20261219/`.

#### External overlap-ASR methods reviewed (2026-12-19)

A targeted literature check followed the finding that about half of errors in the recent live excerpts fall in majority-overlap regions. Subramanian et al., *Improving Practical Aspects of End-to-End Multi-Talker Speech Recognition for Online and Offline Scenarios* ([arXiv:2506.14204](https://arxiv.org/abs/2506.14204), Interspeech 2025), report a continuous speech separation (CSS) front end for highly overlapping audio and separate streaming-transducer and offline sequence-to-sequence options. The paper's approach depends on separation, which the current live pipeline explicitly excludes in `docs/03-design/03-target-processing-pipelines.md`; its reported gains therefore motivate a design-level research question but do not justify a live implementation under the present contract.

The public [ESPnet LibriMix SOT recipe](https://github.com/espnet/espnet/tree/master/egs2/librimix/sot_asr1) describes serialized multi-talker ASR and a pretrained English Conformer-WavLM checkpoint. The training mixtures are synthetic LibriMix, and the checkpoint is English, so its published scores are not comparable to Mandarin AliMeeting. The 2025 [SC-SOT paper](https://arxiv.org/abs/2506.12672) adds speaker embeddings and activity conditioning, which also conflicts with the current live no-speaker-analysis boundary. Neither is a direct drop-in model for the pinned Qwen3-ASR live decoder. This review did not change runtime code or acceptance criteria.

#### Explicit overlap instruction in Qwen3-ASR system prompt (2026-12-19)

The MLX Qwen3-ASR model interface accepts an optional system prompt. To test whether a plain-language instruction can recover lexical content without separation or speaker analysis, both the default prompt and an explicit instruction to transcribe every audible speaker were applied to the same 334 final-segment audio crops from the six 1.6-second AliMeeting replays. Each crop used the same 1.7B 8-bit weights, Chinese language selection, deterministic decoding, and segment boundary. The order of the two decodes was randomized per segment. The measured transcript is standalone per crop, without the rolling text history used by the live candidate, so this is a prompt diagnostic and not an end-to-end product comparison.

| Mode | Character errors / 2150 | Insertions | Deletions | Substitutions | Majority-overlap reference errors |
|---|---:|---:|---:|---:|---:|
| Default system prompt | 522 (24.28%) | 100 | 291 | 131 | 195/321 |
| Explicit overlap instruction | 518 (24.09%) | 96 | 290 | 132 | 197/321 |

The pooled four-error reduction was uneven by recording: changes were -1, -1, -9, 0, -5, and +12 errors respectively. For utterances overlapping another voice for at least half their duration, deletions rose from 165 to 166 and substitutions from 30 to 31. The grouping is by utterance, without character-level overlap timing. The lowest-error clip regressed from 29 to 41 errors. A complete second pass with a different randomized decode order produced identical text for every segment and both prompt modes, confirming deterministic repeatability on these inputs. This instruction does not materially improve overlap recognition and should not be adopted. Both conditions remain far above the 15% difficult-meeting CER target, and no paced latency measurement was made. Crops were read from the source WAVs at the logged final boundaries. The prompt is in `.cache/evaluation/run_overlap_prompt_probe.py`. Per-segment results are under ignored `.cache/evaluation/overlap-prompt-probe-20261219/` and `overlap-prompt-probe-repeat-20261219/`.

### Matched offline inputs and finite decoder budgets (2026-12-19)

All six public AliMeeting development excerpts contain 457.93 seconds
of original mono audio and 2,150 reference characters. No speaker
analysis or text cleanup. The first FireRed trial with loudness
normalization and VAD failed the existing completion check at
47.28–71.34 s in M8011. Its third window used all 192 tokens, with
repeated 对. Discard the apparent 621-error total. Short tail windows
also exhausted their budgets in a 12-second attempt. On the 22 longer
normalized VAD windows, the independently decoded Qwen 0.6B and 1.7B
outputs had 386 and 379 errors. Those cuts exclude some audio and
cannot establish an advantage over the full-coverage runs below.

For the complete comparison, divide each original recording into
equal sample ranges of at most 10 s. No VAD or gain changes. The sixth
window of M8010 generated 71 copies of 嗯 in 71 FireRed tokens.
Split that window at its sample midpoint and re-decode **both halves
with all three models**. Keep the other 48 ranges. All 50 now pass
the coverage, per-window PCM digest and token checks. This is a
development comparison conditioned on a decoder failure. The
FireRed encoder, decoder and token file match the project fingerprints.
The two MLX weight hashes match the pinned 8-bit models.

| Decoder | Errors / 2150 | CER | Deleted | Substituted | Inserted | Deletions in majority-overlap utterances | Decode time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| FireRed ASR2 AED int8, sherpa-onnx 1.13.8 CPU | 551 | 25.63% | 428 | 99 | 24 | 191 | 94.58 s |
| Qwen3-ASR 0.6B MLX, Chinese | 409 | 19.02% | 304 | 87 | 18 | 194 | 13.06 s |
| Qwen3-ASR 1.7B MLX, Chinese | 347 | 16.14% | 259 | 67 | 21 | 160 | 29.02 s |

The 1.7B model reduced errors on five excerpts relative to 0.6B and
tied on M8020. Its worst result was M8010 with 128/369 errors (34.69%).
Of the 128 errors, 97 deletions and 18 substitutions were aligned to
utterances with at least half their duration overlapped. These labels
describe whole utterances. The times sum successful decode calls
only and exclude loading, failed attempts and delivery. The runs use
different backends and are unsuitable for live latency claims.
Raw data reside under ignored `.cache/evaluation/equal-pcm-20261219/`
and `equal-pcm-repaired-20261219/`. See the
[reproduction steps](../../04-testing/benchmark/03-context.md#同音频分窗与跨窗复核).

### Small-model preview history and segment selection (2026-12-19)

Two paced passes over the six mono excerpts used Qwen3-ASR 0.6B
8-bit under OS network denial. Pair order was randomized with three
recordings per order. Both conditions used three preceding audio/text
segments for finals, a 32-token continuation budget with independent
retry, Chinese, adaptive four-frame endpoint, causal pause deadline,
1.6 s cap, 320/240 ms first two preview intervals and a 160 ms stale
limit. Only history on interim previews varied. All 334 final intervals
and their text matched across both runs and the earlier 0.6B pilot.
The pilot used library offline flags alone and a temporary model
allowlist override. Its 55 stable openings became 54 on the repeat.
The earlier 1.7B runs below were scored separately, outside the
randomized small-model pair.

| Model / interim history / cap | Errors | Correct by end + 2 s / 2150 | Change ≤1 s / 147 | Stable opening ≤1 s / 147 | Withdrawn chars | Worst change P95 | Worst end P95 | Worst input lag P95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.6B off 1.6 s | 381 | 1800 | 144 | 54 | 1237 | 0.981 s | 1.648 s | 0.206 s |
| 0.6B on 1.6 s | 381 | 1800 | 136 | 57 | 378 | 1.370 s | 1.693 s | 0.240 s |
| 1.7B off 1.6 s | 384 | 1807 | 140 | 51 | 1035 | 1.080 s | 1.962 s | 0.504 s |
| 1.7B off 1.8 s | 375 | 1809 | 144 | 52 | 1016 | 0.912 s | 2.128 s | 0.382 s |

Neither 0.6B pass skipped stale work or missed a two-second end
deadline. Each retried one exhausted final. Both had 224 deletions,
119 substitutions and 38 insertions (17.72% CER). The worst excerpt
was M8010 with 140/369 errors. First-change P95 omits utterances
with no visible change during their labelled interval (2 off, 5 on)
and can count unrelated speech. The stricter retrospective measure
requires the first two reference characters to align to overlapping
final segments and stay unchanged. Of 66 utterances beginning while
another speaker was active, 6 passed with either setting, 53 had
missing or changed openings, 6 were late and 1 aligned outside the
interval. Without another active voice, 48/81 passed with previews
off and 51/81 with them on. Four openings became timely and one
regressed. This small net gain does not establish a reliable advantage.

A literal cross-check of the 53 concurrent openings labelled
missing or changed found the opening string in 11 concatenated
time-overlapping finals, including seven containing the full
normalized reference utterance. This includes the M8020 turn
beginning “我觉得杜甫草草堂” at 58.11 s. Speaker identity cannot be
inferred from a substring. Of the remaining 42, 13 utterances
were at most two characters long. For five of the 42, a streaming
preview ending inside the utterance contained the opening in at
least one condition, and for 37 neither did. A missing opening
does not imply the whole utterance was omitted. Do not adjust
the original stable-opening counts using this retrospective search.
Local details are in `qwen06-preview-pair-20261219/lost-openings.json`.

On the same six logs without interim history, simulating the
`live_display.py` agreement policy reduced withdrawn characters
to 488 but lowered stable openings to 36. The bounded large-edit
delay kept 54 stable openings and reduced withdrawals to 1048,
while delaying 37 final characters by more than 500 ms. This
simulation reuses observed timestamps and does not measure UI cost.

The two models disagreed on 130/334 normalized 1.6 s finals. Picking
the longer result with ties going to 1.7B gave 394 errors, or 398
with ties going to 0.6B. Even selecting the best reference-informed
combination of whole finals gave 335 errors (15.58%), above the 322
allowed on these 2150 characters. M8010 alone still had 124 errors.
The offline 50-window comparison gave a best possible 322 errors
(14.98%), while the longer-output rule with 1.7B ties gave 345.
These bounds apply only to the two frozen streams and their original
histories. They do not cover fresh decoding, altered boundaries or
sub-segment edits. No default change. Artifacts are under ignored
`.cache/evaluation/qwen06-preview-pair-20261219/`. See
[reproduction](../../04-testing/benchmark/03-context.md#小模型历史预览与分段选择).

### Offline boundary re-decoding (2026-12-19)

For each 1.7B window boundary, re-decode four seconds on both sides
as a single clip with the same model and language setting. Propose
only the middle text between two locally unique three-character
anchors in the correct order. Retain original outputs. After seeing
the meeting errors, test a second rule rejecting any shortening of
normalized text. Both rules were then applied to FLEURS Mandarin
and ASCEND mixed development replays. No reference enters decoding
or edit selection. The six excerpts include the starts of both full
meetings, so their scores must remain separate.

| Development audio | Cuts / anchored | Original errors | Reviewed errors | Reject shorter edits | Review decode time |
| --- | ---: | ---: | ---: | ---: | ---: |
| AliMeeting, six starts, balanced windows | 44 / 35 | 347/2150 (16.14%) | 334 (15.53%) | 333 (15.49%) | 22.21 s |
| AliMeeting, M8004 and M8018, 60 s cap | 56 / 38 | 5168/19077 (27.09%) | 5134 (26.91%) | 5137 (26.93%) | 31.78 s |
| FLEURS Mandarin, 18 fixed-window replays | 74 / 37 | 1094/14729 (7.43%) | 1100 (7.47%) | 1100 (7.47%) | 33.41 s |
| ASCEND mixed, 11 fixed-window replays | 12 / 11 | 688/6361 (10.82%) | 686 (10.78%) | 688 (10.82%) | 5.73 s |

In isolation, 8 of the 12 excerpt edits reduced CER, 2 increased it
and 2 were neutral. At 59.306 s in M8020 the proposal added
“我觉得杜甫草” between “这我” and “草堂”, reducing errors by six.
It retains repetitions in the spoken reference. The hardest excerpt
M8010 instead rose from 128 to 129 errors. For the two full meetings
the unfiltered changes reduced errors from 4319 to 4299 in M8004 and
849 to 835 in M8018. Of 20 edits, 18 improved CER and two made it worse,
including “现在流行” becoming “颜” at 930 s in M8004. Rejecting shorter
edits blocked both regressions and four improvements. Even then,
deletions in majority-overlap utterances only fell from 2664 to 2663.
Boundary repair does little for the main source of lost content.

FLEURS had four regressions and two neutral edits. “18” becoming
“十八” costs two raw character errors without establishing a change
of meaning. At the 120 s cut in FLEURS 12, the left window ended
with “一九七。” and the right began with “1988年”. Review recovered
“一九七八年”, consistent with the reference “1978 年” despite zero
net change in raw CER. The length rule rejected this recovery. The only ASCEND change
reduced errors by two and was blocked by the length rule. No automatic
replacement is enabled. All changes here are diagnostic edits on
normalized text, with no claim about punctuation, fact accuracy or
timing. See [method](../../04-testing/benchmark/03-context.md#同音频分窗与跨窗复核).
Local outputs are in `.cache/evaluation/boundary-20261219/` and
`boundary-reading-mixed-20261219/score.json`.

## Overlapping speech and headset controls (2026-12-19)

Of 53 overlapping starts missing or changed in the earlier 0.6B
alignment, 11 had the literal opening somewhere in intersecting finals.
The remaining 42 units contain 319 characters. We used both 8-bit
models offline on three versions of each interval with 160 ms context
on either side, clipped at excerpt boundaries. AliMeeting / Alibaba Speech
Lab, CC BY-SA 4.0. A comparison of all 18 headset TextGrids to the
far-field labels found identical text and times for each speaker. File
lengths differ and waveforms need not be sample-aligned. Only the
control uses annotated cuts and the intended direction, assigned from
isolated speech *after* the excerpt. We scored each target separately,
so other voices can incur insertion errors. These are selected failures
and cannot estimate meeting CER or live latency.

| Model | Signal | Character errors | Correct initial prefix | Entire unit exact |
| --- | --- | ---: | ---: | ---: |
| 0.6B | First microphone | 193 | 7 | 3 |
| 0.6B | Separated direction | 65 | 27 | 16 |
| 0.6B | Headset | 31 | 31 | 26 |
| 1.7B | First microphone | 169 | 11 | 6 |
| 1.7B | Separated direction | 44 | 30 | 22 |
| 1.7B | Headset | 25 | 34 | 29 |

The prefix is the first two normalized characters or the sole character.
Restricting to the 27 units of at least four characters (295 characters)
gave 116, 31 and 23 errors for 1.7B. Both models had more to gain from
isolating the source than from switching size on this selection. Rescoring
the same logs reproduced both reports exactly. Four spot listens included
two separated tracks on rent and traffic, plus two headset tracks with
possible label discrepancies. At M8010 25.74 s the audio sounds like
“新地点，咱准备搬哪儿去” against “新地铁站准备搬哪去啊”. At M8018 28.96 s
it sounds like “三千块钱左右对吧” against “之前过来对吧”. All labels and
scores were retained.

## Cross-recording direction activity (2026-12-19)

Using the same eight-microphone direction estimates, train one shared
binary detector per fold on activity at the midpoints of 64 ms frames.
Only training meetings use isolated labeled speech for the correspondence
between direction and speaker. No headset signal enters this model.
HistGradientBoostingClassifier uses 60 iterations, 15 leaves, at least
128 observations per leaf, learning rate 0.1 and seed 42. Apply a
three-frame median filter to probabilities and threshold at 0.5.
The base inputs include log level relative to the direction's 95th
percentile, difference from the strongest competitor, phase support
and its difference from the maximum, with 5 and 17 frame means and maxima.

Calibration estimates the typical log level difference to other beams
when a direction dominates with phase support above its 90th percentile.
It uses the excess above the strongest predicted leakage, maximum phase
support in place of relative support, and a further 45-frame context.
The experiment changes several features together. Centered context
and whole-file statistics restrict this approach to offline audio.

The paired split exchanges M8004/M8010/M8018 with M8011/M8019/M8020.
The room split holds out all recordings with each R identifier in turn.
All two-person recordings come from R8009. Participant count and room
effects are confounded. We have studied these recordings repeatedly.
Neither split supplies independent acceptance evidence.

| Full timelines, 13016.08 reference speaker seconds | Miss (s) | False alarm (s) | Confusion (s) | DER |
| --- | ---: | ---: | ---: | ---: |
| Previous adaptive rule | 1650.65 | 880.42 | 125.91 | 20.41% |
| Base, paired | 1463.51 | 957.47 | 102.74 | 19.39% |
| Calibrated, paired | 1538.99 | 731.55 | 71.75 | 18.00% |
| Calibrated, room | 1134.02 | 1144.63 | 88.03 | 18.18% |

Scoring includes overlaps and uses zero collar. The exact interval
calculation agreed with pyannote to within 1e-6 for DER and each time
component. The following text comparison uses only six continuous starts
(457.93 s, 2150 characters). All use 1.7B 8-bit with Chinese selected,
the same grouping rules and network denied. Chronological CER orders
groups by start time. cpCER concatenates each direction separately and
optimizes the assignment to speakers. The timed column counts equal
characters under a fixed assignment derived only from temporal overlap,
requiring the source unit to intersect a contributing activity span.
This does not verify precise character timestamps.

| Six starts | Groups | Chronological errors | cp errors | Timed matches |
| --- | ---: | ---: | ---: | ---: |
| Previous adaptive rule | 115 | 300 | 257 | 1969 |
| Base, paired | 127 | 287 | 263 | 1978 |
| Calibrated, paired | 103 | 249 | 216 | 1960 |
| Calibrated, room | 104 | 260 | 188 | 1993 |

Compared with the previous rule, room-held-out CER fell from 13.95%
to 12.09% and cpCER from 11.95% to 8.74%. Chronological errors changed
from 100 to 84 on M8004, 74 to 59 on M8010, 33 to 32 on M8018, 55 to 36
on M8011, 27 to 32 on M8019 and 11 to 17 on M8020. For the 42 selected
units, mean coverage by intersecting nonempty groups on the assigned
direction rose from 69.12% to 78.18%. Uncovered units fell from eight
to five. The opening appeared in 22 then 24 concatenated group texts,
and the full phrase in 13 then 17. These substring checks allow extra
words, unlike the exact control above.

## Full meeting text and timing (2026-12-19)

Replayed M8010 (1856.322 s, four voices) and M8019 (1973.926 s, two)
in full. Reference lengths were 14697 and 8375 characters. Verified each
saved waveform against its decode, and group directions and sample spans
against the original activity masks. Rescoring both old and new logs
reproduced the saved reports. All groups had normalized text. Every
row uses the same ASR model and direction estimates. The protected rows
only change attribution times, retaining the original audio for review.

| Recording | Method | Groups | Chronological CER | cpCER | DER | Timed matches |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| M8010 | Previous adaptive | 958 | 4583 / 31.18% | 2759 / 18.77% | 26.69% | 12045 |
| M8010 | Room | 930 | 3966 / 26.99% | 2213 / 15.06% | 21.78% | 12615 |
| M8010 | Room with protected timing | 930 | 3966 / 26.99% | 2213 / 15.06% | 21.79% | 12615 |
| M8019 | Previous adaptive | 312 | 1535 / 18.33% | 1062 / 12.68% | 13.81% | 7365 |
| M8019 | Room | 306 | 1481 / 17.68% | 676 / 8.07% | 14.69% | 7826 |
| M8019 | Trim then decode | 331 | 1536 / 18.34% | 746 / 8.91% | 10.04% | 7735 |
| M8019 | Room with protected timing | 306 | 1481 / 17.68% | 676 / 8.07% | 10.16% | 7826 |

On M8010, per-direction deletions fell from 1698 to 1211. Of those in
utterances with at least half their time overlapping, 1576 fell to 1127.
The only completely deleted unit of six or more characters disappeared
from the deletion list. At 56.38 and 56.66 s, separate groups now
mention both high rent and traffic. The first adds “真的” relative to
the reference. The two estimates “五十个左右” survived at 233.38 and
238.07 s. At 1326.82 s 停车位 still became 听各位. These are examples,
not a fact retention score. M8019 per-direction deletions fell from 607
to 180, with 367 to 78 in majority-overlap units. Fully deleted units of
six or more characters fell from five to one, “你觉得怎么样？” at 786.69 s.

To isolate ordering, freeze the per-direction character alignment,
retain only timed matches and read their output group indices in
reference order. Subtract the length of a longest nondecreasing
subsequence from the match count. This gives the minimum number of
these particular matches that cannot coexist in chronological group
order. It is neither a count of missing words nor a lower bound on
CER, since a new alignment could match repeated characters differently.
The previous and room variants gave 1036/12045 and 970/12615 conflicts
for M8010, 251/7365 and 412/7826 for M8019. A diagnostic split at
sentence punctuation within 650 ms of an interrupted pause of at least
320 ms, estimating position by character fraction of active duration,
raised M8010 errors from 3966 to 4144. No text edits or reordering are
enabled. Prefer acoustic alignment of words or short clauses next.

### Evidence for retaining audio context

Of 223.97 false alarm seconds on M8019, 190.24 occurred in reference
silence. Ran [Silero v6.2](https://github.com/snakers4/silero-vad/tree/v6.2)
on channel zero with ONNX Runtime 1.28.0 CPU under network denial.
Each direction frame uses the mean of two 32 ms probabilities. The
microphone supports a frame if the maximum in a centered window reaches
0.35. The adaptive rule supports all directions at a frame if it found
any speech. These tests can only remove existing activity. Windows and
combinations were screened on the six development meetings.

| Support required for room predictions | Miss (s) | False alarm (s) | Confusion (s) | Pooled activity DER |
| --- | ---: | ---: | ---: | ---: |
| No extra condition | 1134.02 | 1144.63 | 88.03 | 18.18% |
| Microphone, 9 frames | 1410.58 | 934.27 | 85.55 | 18.67% |
| Adaptive only | 1272.29 | 874.26 | 84.92 | 17.14% |
| Adaptive or microphone, 9 frames | 1162.94 | 971.38 | 87.60 | 17.07% |
| Adaptive or microphone, 5 frames | 1196.74 | 908.15 | 86.73 | 16.84% |

| Full activity DER | Previous | Room | With 5-frame combined support |
| --- | ---: | ---: | ---: |
| M8004 | 29.64% | 23.16% | 23.00% |
| M8010 | 26.69% | 21.78% | 21.79% |
| M8018 | 14.40% | 14.18% | 12.65% |
| M8011 | 21.37% | 17.65% | 17.82% |
| M8019 | 13.81% | 14.69% | 10.04% |
| M8020 | 10.12% | 14.15% | 10.79% |

The microphone alone raised M8004 DER to 32.67%. The combined
five-frame test agreed with pyannote. Trimming before decoding gave
105 groups on the six starts, 247 chronological errors (11.49%), 187
cp errors (8.70%) and 1989 timed matches. M8018 rose from 32 to 39
chronological errors. Among the 42 selected units, coverage was 78.07%,
with 5 uncovered, 24 opening and 17 whole-phrase substring hits.
The full M8019 result reversed the apparent gain on its opening
(32 to 13 errors). Full per-direction deletions rose from 180 to 254.

Instead retain each original group for ASR and replay, intersect its
speaker activity with the five-frame mask and restore the original when
the intersection is empty. Restoring only entirely unsupported groups
kept one 64 ms group but lost time support for “对吧？” at 1786.17 s
(7824 timed matches, 10.04% DER). After observing this, restoring each
otherwise lost span recovered both characters. Ten spans were restored,
158 groups changed on M8019, with 87.76 missed, 103.26 false and 2.93
confused seconds. On M8010 no span needed restoration and 13 groups
changed. Neither recording had a start-order reversal. This diagnostic
does not establish turn onset precision or guarantee safe playback on
new recordings. No changes to product defaults or the live path.

[Reproduction](../../04-testing/benchmark/03-context.md#重叠开头的近讲对照与自动发言检测).
Local outputs in `.cache/evaluation/` include `headset-probe-20261219`,
`detector-20261219`, `leak-paired-20261219`, `leak-room-20261219`,
`mic-vad-20261219` and `trim-room-20261219`. The last includes
`*-protected.json` and the full trimmed M8019 replay.

## Additional meetings and playback starts (2026-12-19)

Applied the same room-held-out detector and protected timing rule to
two additional full development recordings. The original crops and
decoded words are retained for replay. All 441 and 404 groups had
normalized text, with no change in group order after retiming.

| Recording | Length (s) | Chronological CER | cpCER | DER before / protected | Timed before / protected |
| --- | ---: | ---: | ---: | ---: | ---: |
| M8004 | 1573.850 | 2794/10715 (26.08%) | 2295/10715 (21.42%) | 23.16% / 23.06% | 8481 / 8479 |
| M8020 | 1910.444 | 844/8528 (9.90%) | 493/8528 (5.78%) | 14.15% / 10.94% | 8178 / 8178 |

M8004 had 1504 per-direction deletions, 1016 in majority-overlap
units. Seven units of six or more characters were completely deleted,
six in majority overlap. Protecting unsupported spans still lost two
timed matches on “大点儿” at 1115.14–1115.48 s. The recognized “大点”
remained, but its first activity start shifted from 1115.20 to 1115.52 s.
M8020 had no fully deleted units of six or more characters. Comparing
to the same input before retiming isolates the timing change. The old
adaptive pipeline had no paired full transcript in these two cases.

Across these four complete recordings the protected candidate had
9085 errors on 42315 characters (21.47%) and 17.40% pooled DER
(1023.886 missed, 488.250 false and 67.592 confused seconds over
9078.74 reference speaker seconds). Only M8020 individually meets
both numerical difficult-meeting thresholds. All four are development
recordings. These totals differ from the six full activity timelines
and the six opening excerpts above.

### Playback position estimates

Before trying a forced aligner, compare three simple ways to seek
within the original ASR audio. Select normalized reference units of
at least six characters. Under the time-derived speaker assignment,
require four correctly aligned opening characters in a row in the
same group. Keep all other eligible units in the denominator, including
text errors and split prefixes. Do not filter on the resulting time error.
Compare the group start with linear interpolation by normalized character
offset over the whole group or only its active spans. P95 is the nearest
rank of absolute start errors among located units. No new audio model
was used for this comparison.

| Meeting | Located / eligible | Group start P95 (s) | Uniform P95 (s) | Active spans P95 (s) |
| --- | ---: | ---: | ---: | ---: |
| M8004 | 158/302 | 10.172 | 0.749 | 0.569 |
| M8010 | 343/580 | 6.414 | 0.963 | 1.148 |
| M8019 | 441/568 | 11.290 | 1.236 | 1.240 |
| M8020 | 455/537 | 11.734 | 1.185 | 1.185 |
| Pooled | 1397/1987 | 11.144 | 1.128 | 1.154 |

805 matches began inside a group. Of the 1397 matches, the three
methods had 765, 97 and 110 absolute errors above one second.
This proxy does not measure manually marked key statements, and
repeated characters can produce a spurious match. The
[Qwen3-ASR report](https://arxiv.org/abs/2601.21337v2) describes
80 ms timestamp classes and reports average shift in Table 9.
A future forced alignment run must use the same emitted text and
denominators, and be scored on the actual local audio for P95.
[Reproduction](../../04-testing/benchmark/03-context.md#更多整会与回听起点检查).
