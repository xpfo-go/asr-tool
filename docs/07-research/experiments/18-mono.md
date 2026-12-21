# 单声道参考、商务电话、金融视频与术语

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Ordinary mono inputs and label uncertainty (2026-12-19)

The [mono plan](../../04-testing/05-mono-research.md) supersedes previous next steps.
The eight-channel continuation probe stopped before decoding. Its 215 M8004
proposals and partial M8010 artifacts remain in continuation-20261219. The
previous six-array score does not measure ordinary microphone performance.

Reproduced four complete development runs from immutable case, output and
manifest hashes. These are the project's original chronological scores using
published references, not official leaderboard results. No transcript edits,
speaker processing or text cleanup. Sample 25 reference units uniformly per
corpus before loading error locations, seed 20261219. Then sample at most five
remaining units per populated error stratum. The 100 random units include 40
with zero aligned errors. The extra 67 units are for diagnosis only.

| Input and baseline run | Units | Original errors / denominator | Random exact / 25 | Extra reviews |
| --- | ---: | ---: | ---: | ---: |
| FLEURS Mandarin, quality-large-mandarin-v2 | 409 | 1094 / 14729 characters | 12 | 20 |
| ASCEND mixed, quality-large-zh | 213 | 688 / 6361 characters | 6 | 20 |
| CoVoST English reading, quality-large-english | 30 | 15 / 333 words | 14 | 2 |
| AliMeeting channel 0, quality-far-large-pair | 1269 | 5168 / 19077 characters | 8 | 25 |

- 409 FLEURS recordings have just 150 prompt IDs and 150 distinct normalized
  texts. 143 IDs span multiple replay files. The random draw contains 24
  distinct texts. No independent text generalization claim is possible by
  splitting replay files. Among 49 units containing Latin parentheticals,
  there were 621 total edits. Within the marked spans themselves 514 deletions
  and 9 substitutions occurred across 671 reference characters. Integer
  inspection found 33 digit matches, 53 candidate spoken forms, 31 unresolved
  contexts and 4 flagged values out of 121. Neither the 198 edits on digit
  positions nor the parenthetical count measures the number of wrong labels.
  The two sets may intersect.
- ASCEND has 22 units containing unknown markers with 180 edits in those
  units. Only 64 edits aligned to the 72 normalized marker characters
  (44 substitutions, 20 deletions). Ambiguous alignment can move edits.
  FireRed AED and Whisper Turbo predictions from the same files were paired
  with Qwen using their audio and reference hashes. A shared alternative to
  the reference on all three systems occurred in 1/25 random and 2/20 extra
  units. CoVoST had 2/25 and 0/2 for Qwen and Whisper. Projected text spans
  can differ from acoustic boundaries. These are review cues only.
- On the two complete AliMeeting mono recordings, utterances with any other
  speaker overlap account for 3866/3979 deletions. This tags whole utterances,
  not the precise missing instant. Keeping the exact output fixed and sorting
  by midpoint instead of onset while preserving within-speaker order changed
  4319 to 4240 errors on M8004 and 849 to 830 on M8018. A 98-edit difference
  (0.51 percentage points) is sensitivity to one plausible convention,
  not an upper bound or a correction. The official project score stays 27.09%.
  No cpCER or DER claim is possible for anonymous ASR-only text.

Verified samples under mono-20261219 include original mono WAV ranges and
50 matching headset ranges from the same release. Qwen3-ASR 1.7B MLX int8
with Chinese hint and FireRed ASR2 AED int8 CPU independently decoded 145
clips each under OS network denial. These use reference boundaries only for
listening triage. Their scores cannot be pooled with full-file ASR. Both
models gave the same nonempty alternative on 4/25 random FLEURS clips and
5/20 extra clips, including two readings of the same phrase differing in
的/地, a parenthetical, and a proper-name discrepancy. Headset annotations
share the far labels. Only the recordings are independent evidence.

FireRed hit a duration-dependent token limit in nine of 100 meeting decodes,
leaving 21/25 random and 23/25 extra fully checkable pairs. On 4/21 random
and 1/23 extra pairs both systems missed on far and matched on headset.
On 1/21 and 1/23 both systems had the same nonempty alternative on both
microphones. Unverified outputs were withheld from agreement counts. Shared
mistakes, pronunciation and label issues remain plausible. All 167 are
pending independent human review. The fraction due to wrong labels is
unknown. No revised score reported. The AMI waveform download was incomplete
and its pinned host timed out. English reading is not a meeting proxy.

Source inventory covers 41 development files including all six channel-zero
meetings. The old October RC and later ASCEND holdouts are excluded from new
independent claims. Meeting IDs, source lists, replay clip IDs, FLEURS prompts,
speaker IDs, files and decoded PCM fingerprints are checked where available.
This requires truthful lineage and cannot find arbitrary near duplicates.
The earlier development reports, including past listening diagnostics,
are retained unchanged. See [reproduction](../../04-testing/04-benchmark.md#普通录音抽样与复核).

## Longer mono context across two domains (2026-12-19)

Question: does reducing the number of cuts help users retain words, especially
English in a Mandarin conversation? The [Qwen3-ASR report](https://arxiv.org/abs/2601.21337),
[upstream implementation](https://github.com/QwenLM/Qwen3-ASR) and installed
[MLX Audio](https://github.com/Blaizzy/mlx-audio) 0.6.12 support long-form
inference. The local qwen3_asr implementation splits near low energy with a
1200 s default upper limit. The 120 s cap here is a bounded local experiment,
not an upstream recommendation. The pinned MLX 1.7B 8-bit model card and
qwen-asr 0.0.6 list Apache-2.0. The local MLX 0.32.5 backend already runs on
Apple Silicon. Distribution review of the full stack remains separate.
FireRed requires an additional CPU runtime, token-limit diagnostics and
checkpoint licensing review. Whisper Turbo is an existing alternative for
cross-checks. None is used to silently change Qwen output.

Identical 16 kHz mono PCM per case, no speakers or cleanup, OS network denial,
temperature zero, 8192 maximum tokens with the same duration-scaled budget.
Only the evaluation entry point allows 120 s. Chinese hint fixed on ASCEND
(1163.08 s), automatic language fixed on FLEURS (5003 s). Reused existing
FLEURS 60 s reports and repeated the ASCEND 60 s fixed baseline, which
reproduced every file's character and English error count. The adapter CLI
changed to admit the 120 s cap. Generation logic and weights did not change.

| Domain and policy | CER | Delete / insert / substitute | English word errors / 839 | Cuts inside clips / all | Worst CER | Seconds / peak sampled tree GiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ASCEND 60 fixed | 688/6361 (10.82%) | 225 / 146 / 317 | 204 | 9 / 12 | 18.22% | 88.38 / 2.62 |
| ASCEND 60 longest pause | 682/6361 (10.72%) | 225 / 148 / 309 | 208 | 0 / 15 | 18.22% | 86.74 / 2.63 |
| ASCEND 120 fixed | 702/6361 (11.04%) | 231 / 151 / 320 | 206 | 2 / 2 | 18.22% | 88.48 / 2.64 |
| FLEURS 60 fixed | 1094/14729 (7.43%) | 603 / 126 / 365 | — | 68 / 74 | 12.41% | 262.28 / 2.63 |
| FLEURS 60 longest pause | 1008/14729 (6.84%) | 576 / 114 / 318 | — | 56 / 80 | 12.21% | 284.11 / 2.63 |
| FLEURS 120 fixed | 1042/14729 (7.07%) | 594 / 118 / 330 | — | 31 / 34 | 12.51% | 281.98 / 2.65 |

The longest-pause policy improved 3, worsened 3 and tied 5 mixed replays.
The total six-character gain relies on one replay saving 15. The 120 s cap
improved 2, worsened 4 and tied 5. On reading it improved 9, worsened 6 and
tied 3 versus fixed 60. All three reading runs retained 523 errors on Latin
parenthetical positions. Digit positions accounted for 198, 159 and 166
deletions or substitutions respectively. An apparent character gain can
reflect spelling. Do not infer factual gains. One-second artificial gaps
and repeated prompts limit transfer to real microphones. Timing is one
pass per configuration, no controlled thermal or load comparison.

Stop increasing the context cap and tuning pause lengths on these replays.
Keep the 60 s fixed baseline and the reading candidate separate. Next compare
the same frozen candidates on continuous single-mic office speech with
independent factual annotations and separate overlap strata. Run the
existing low-latency model separately on the same development audio.
The 10% mixed and 3% clean Mandarin targets remain unmet on these proxies.
Cached identifiers: mono-20261219-fixed, -longest, -extended and -reading120.
[Reproduction](../../04-testing/04-benchmark.md#单声道长窗复现).

## Continuous business calls and factual risk (2026-12-19)

The earlier English control was read speech. To test complete calls with
natural pauses and dense names and figures, use Del Rio et al.,
[Earnings-21](https://arxiv.org/abs/2104.11348), Interspeech 2021.
[Source, metadata and license](https://github.com/revdotcom/speech-datasets/tree/c05ab6fd8b4b627d123c922a22a39e993dd37635/earnings21).
Excluding Eval-10, take the shortest remaining files in three distinct
sectors, chosen by metadata before inference. The files are short relative
to the corpus. Financial calls in English, prepared remarks and analyst
questions do not represent general office meetings, Chinese, nearby
dictation, simultaneous speech or individual devices. These new files are
development data. Their speaker IDs are local to each call. No independent
validation claim. Transcripts and alignment text carry CC BY-SA 4.0.
No redistribution rights inferred for media. The cached MP3 and both text
blobs per call matched the selected revision. Two recordings were native
mono 24 kHz, one joint stereo 16 kHz mixed with equal channel weights.
Preserve all original content, convert once to PCM16 mono 16 kHz.

Compare the existing English control binary Whisper large-v3 Turbo q8 with
the MLX Qwen3-ASR 1.7B 8-bit offline candidate. The test-build executable
first failed dynamic linking before inference. The successful Whisper run
used native-candidate-build/asr-tool, SHA256
613741a5a6f2ef6c8e05aef25e55c38936944c966c30db0627fe0dc77ff36e2d,
matching the previous English benchmark. Both use automatic language, no
prompt, no speaker recognition, no cleanup, local OS network denial. This
compares two systems on identical audio, including their different
segmentation and decoding. Whisper uses the native file pipeline. Qwen
uses 60 s fixed windows. No attribution to model architecture alone.
Original NLP tokens kept in order, using this project's frozen WER.
Five standalone asterisks in 4384683 vanish under that normalization.
Scores are not comparable to the upstream fstalign scores. Timing and
sampled process-tree RSS are indicative single passes on M2 Pro with
uncontrolled load, excluding driver/ANE allocations.

| Input | Reference words | Whisper errors / WER | Qwen errors / WER | Seconds Whisper / Qwen | Peak GiB Whisper / Qwen |
| --- | ---: | ---: | ---: | ---: | ---: |
| 4367318 healthcare mono | 4323 | 475 / 10.99% | 421 / 9.74% | 92.91 / 105.48 | 1.17 / 2.84 |
| 4384683 basic materials mono | 3599 | 319 / 8.86% | 268 / 7.45% | 82.86 / 88.76 | 1.17 / 2.80 |
| Native mono, 3197.544 s | 7922 | 794 / 10.02% | 689 / 8.70% | 175.77 / 194.24 | 1.17 / 2.84 |
| 4386541 services stereo downmix, 1097.1 s | 2715 | 250 / 9.21% | 218 / 8.03% | 60.26 / 69.06 | 1.16 / 2.52 |

The mono total decreased by 105 errors (13.2% relative). Deletions
334 to 264, insertions 136 to 113 and substitutions 324 to 312.
Both systems are below 12% on these proxies. Do not certify office WER,
speaker attribution, overlap, timing or factual fidelity. Untimed
references are explicitly excluded from segment correction and speaker
scoring. The 1239 upstream tags overlap and sometimes label only a unit or
qualifier. Screen individual literal spans and 47 negation cues separately.
Freeze 25 random items per call before running ASR, then add at most two
misses per category per system outside that sample. The combined review
queue contains 75 random and 87 extra items. All 162 audio cuts checked
against their saved hashes. Times come from Whisper output segments,
including neighbours for deletions. There is no reference timing or human
verdict. Report both original scores and review cues without editing them.

| Literal span match | Mono Whisper | Mono Qwen | Downmix Whisper | Downmix Qwen |
| --- | ---: | ---: | ---: | ---: |
| Person | 41/65 | 41/65 | 12/18 | 14/18 |
| Organization | 44/77 | 53/77 | 17/20 | 15/20 |
| Abbreviation | 38/96 | 40/96 | 16/20 | 16/20 |
| Date | 119/129 | 115/129 | 71/80 | 74/80 |
| MONEY tag plus immediately following scale | 64/76 | 45/76 | 0/1 | 1/1 |
| Negation cue | 35/37 | 36/37 | 10/10 | 10/10 |

On the mono calls both systems missed the same 21 person tags and 55
abbreviation tags under the literal rule. Qwen matched nine more
organization tags in aggregate but two fewer on the downmix. Blindly
substituting a second decoder is poorly supported. Next test user-supplied
terminology from independent prior materials, measuring false insertions
and unrelated names on other recordings. Never harvest prompts from the
scoring labels.

A post-run diagnostic counted **45** numeric dollar mentions in the two
mono references, distinct from the 76 MONEY labels. With both adjacent
tokens aligned and explicit currency required, Whisper matched 34
literally, 9 unresolved, 2 different amounts in isolation. Qwen matched
19 literally, 12 more by strict decimal equivalence, 13 unresolved and 1
different in isolation. The 12 include decimal dollars rendered as cents
or a number followed by a scale and "dollars". The differing amounts
occur in ranges that may share a multiplier, e.g. "$186 to $198 million".
Do not score a confirmed fact error on that basis. No explicit dollar
span was available in the downmix under this rule. No human 99% fact
retention assessment has taken place.

The raw Qwen output near 1314 s in 4384683 says "They're expected to
have a material impact" where Whisper says "We don't expect it to have
a material impact" and the reference uses "isn't expected". Treat this
as an unresolved meaning risk. A post-hoc reference-free comparison of
negation cue counts in differing alignment blocks generated three flags
over all calls, including that one. The other two include a repeated
negation and a "not only" construction. Segment ranges overlap, leaving
64.59 s of suggested listening. The same code flagged eight differences
on 11 ASCEND development replays (120.97 s), including whole-language
differences and ambiguous Chinese fragments. Zero flags on six short
CoVoST reading files. These rates measure review load, not recall or
precision. Do not use for automatic edits. Running both decoders
roughly doubles offline work and is unsuitable for a live default.

In the optional Mac correction layer, pre-change tests reproduced
acceptance of lost minus signs, month changes and duration changes,
plus rejection of harmless minus-sign spacing. Extended the shared
guard to compare signs, cents, calendar and duration cues. All 59 Swift
tests passed, including 12 unsafe and six safe controls in OfficeFactTests.
This conservative text check can reject valid paraphrases. It cannot
repair an error already present in raw ASR. All 315 Python tests passed.
See [reproduction](../../04-testing/benchmark/06-office.md#连续英文电话会议与事实复核).

## Prior document vocabulary on native mono calls (2026-12-19)

Could a prior agenda help users with unfamiliar companies and abbreviations?
Followed [Earnings-21 contextual biasing](https://arxiv.org/abs/2209.01250)
and the Qwen3-ASR system context interface via MLX Audio 0.6.12 hotwords.
Both [published list types](https://github.com/revdotcom/speech-datasets/tree/c05ab6fd8b4b627d123c922a22a39e993dd37635/earnings21/bias_lists)
contain reference-derived items. Excluded both. Used independent FY2019
annual reports for [AcelRx](https://www.annualreports.com/HostedData/AnnualReportArchive/a/NASDAQ_ACRX_2019.pdf)
and [ONE Gas](https://www.annualreports.com/HostedData/AnnualReportArchive/o/NYSE_OGS_2019.pdf)
with March 2020 PDF creation dates preceding the calls. Kept extraction
fixed at 20 recurring multi-capital words and ten repeated title-case
phrases per report, including generic words. SHA-256 pins and a fresh
extraction check are in context_compare.py. No manual edits. Only these
public documents were used. Vocabulary support is evaluation-only.

Two native mono calls, Qwen3-ASR 1.7B 8-bit, fixed 60 s, auto language,
network denied, no speakers or cleanup. Ran each document on both calls
in alternating order. Repeated the empty context control with the same
adapter and runner. Both control drafts and window boundaries reproduced
the archived baseline exactly. Each treatment used identical PCM, model,
budgets and boundaries. Measured once per configuration on an active Mac.
RSS covers the sampled process tree and excludes driver allocations.

| Context | AcelRx errors / 4,323 | ONE Gas errors / 3,599 | Pooled WER | D / I / S | Seconds | Max RSS GiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Empty | 421 | 268 | 689 / 7,922 = 8.70% | 264 / 113 / 312 | 196.82 | 2.87 |
| Own report | 418 | 279 | 697 / 7,922 = 8.80% | 247 / 137 / 313 | 205.43 | 2.80 |
| Other company | 425 | 280 | 705 / 7,922 = 8.90% | 249 / 140 / 316 | 203.62 | 2.84 |

| Aligned literal matches | Empty | Own report (gained / lost) | Other company |
| --- | ---: | ---: | ---: |
| Abbreviation / 96 | 40 | 47 (+7 / 0) | 38 |
| Person / 65 | 41 | 41 (+1 / −1) | 40 |
| Organization / 77 | 53 | 53 (0 / 0) | 49 |
| Product / 17 | 9 | 8 (0 / −1) | 7 |
| Date / 129 | 115 | 118 (+4 / −1) | 119 |
| MONEY tag / 76 | 45 | 33 (0 / −12) | 33 |
| Negation cue / 37 | 36 | 36 (0 / 0) | 36 |

Only 45 spans explicitly contain numeric dollar amounts. With adjacent
context and decimal equivalence, matches were 31, 29 and 32 respectively,
unresolved 13, 15 and 12, and one isolated difference in each run.
Literal tag losses include changes in formatting. Human fact accuracy,
meaning and hallucinations remain unmeasured. Among prompted strings,
the own report restored eight missing occurrences by count (six DSUVIA,
one AcelRx and one OF), adding five over-counts (ONE, AND and OF).
Crossed documents restored one by count with no new excess. These are
case-insensitive token counts, with no position or semantic requirement.

Cross-domain stress test using the AcelRx list without any change to
the audio, language settings or baseline decoder. All 17 empty-context
replays reproduced the historical text and boundaries exactly.

| Development replay | Empty | Unrelated | Change by file | Seconds | Max RSS GiB |
| --- | ---: | ---: | --- | ---: | ---: |
| ASCEND mixed CER, Chinese hint | 688/6,361 = 10.82% | 717/6,361 = 11.27% | 2 better, 5 equal, 4 worse | 86.37 → 91.57 | 2.57 → 2.57 |
| CoVoST English WER, auto | 15/333 = 4.50% | 15/333 = 4.50% | 1 better, 4 equal, 1 worse | 24.21 → 24.84 | 2.52 → 2.54 |

Mixed deletions increased from 225 to 253, insertions fell from 146 to
144, English word errors rose from 204 to 207/839. One replay contributed
+31 character errors, all others together −2. Repeated "swimming pool"
became "swim pool" in one aligned region with unknown reference tokens.
Neither domain showed an increase in excess occurrences of a prompted
term. Prompt effects extend beyond inserting listed words. Mixed speech
remains above the 10% ordinary target. The two business calls alone
cannot establish reliable benefit, real-time suitability or 99% fact
preservation. Stop whole-report vocabulary injection here and leave
product defaults unchanged. Revisit only with a new source of short,
user-selected context, on other recordings with false-trigger controls.
[Reproduction](../../04-testing/benchmark/06-office.md#独立资料词表对照).

## Mandarin financial video replays (2026-12-19)

For a Mac user transcribing ordinary Chinese speech from video, does the
longest-pause cut that helped FLEURS reading preserve more of the raw draft?
[SpeechColab](https://github.com/SpeechColab/Leaderboard) describes its
public ZH00000 debugging set as financial conference and forum speech.
The separate Speechio-Formal card lists ZH00020 and ZH00021 as meetings,
while upstream lists basketball documentary and car reviews. Excluded
that artifact and its written-style targets. Used the [pinned verbatim
packaging](https://huggingface.co/datasets/yuekai/speechio_test/tree/bdba6aa3daeddb2996eaa31c44bbdf633a07a31f/SPEECHIO_ASR_ZH00000)
via hf-mirror with LFS SHA-256 verification. Local research only.
Kept the package's test designation in metadata. All three sources
are development-only here. No inference on reserved project data.

The inventory gave 879 distinct mono PCM16 16 kHz WAV files, with
5,768.62 s summed clip duration versus 1.0 h in the upstream overview.
No assumption that all of that is unique speech. Five adjacent pairs
had an exact prefix/suffix match of at least 256 samples (0.676 s total,
possibly including silence). Kept labels, audio and all scores unchanged.
The packaged speaker field truncates one video ID at an underscore.
Group by full video ID and leave speaker identity unknown. No near mic.

Before reading the text, froze a seeded contiguous block of 32 clips
from each half of each source and a random draw of 25 review units.
Six development replays, 192 clips, 1,227.35 s of source audio, 1,413.35 s
including synthetic one-second gaps. One selected pair shared 0.102 s.
Unknown original channel layout and microphone. Results cannot establish
natural timing, full-file delivery, independent generalization, ordinary
meeting accuracy, diarization or fact preservation. Added six replays
to the prior source ledger (50 entries). Used OS network denial without
speaker processing, contextual vocabulary or text cleanup.

| System | Mo78NorEv-A / 1,743 | gIvg5f_U7PE / 1,729 | rFV7wdEX-Mo / 1,585 | CER | D / I / S | Exact units / 192 | Seconds | Max RSS GiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen 1.7B q8, fixed 60 s | 61 | 45 | 10 | 116/5,057 = 2.29% | 21 / 12 / 83 | 133 | 87.08 | 2.57 |
| Same, longest pause | 59 | 49 | 11 | 119/5,057 = 2.35% | 24 / 7 / 88 | 133 | 87.34 | 2.58 |
| Whisper Turbo q8 | 357 | 125 | 12 | 494/5,057 = 9.77% | 330 / 5 / 159 | 85 | 80.70 | 1.15 |

Both MLX runs used the Chinese language hint. The native Whisper path
used automatic language and its own VAD and segmentation. Compare whole
systems only. One timing per configuration with uncontrolled host load,
sampled process tree RSS. Fixed cuts fell inside clips 19/20 times versus
2/22 with the pause rule. The latter still deleted three more characters,
increased errors in two of three sources and matched seven fewer Latin
characters. The synthetic gaps make pause detection unusually easy.
Fixed 60 s remains the offline starting point. The worst fixed source
was 3.50%, 0.50 points above the 3% clean Mandarin reference target.

With one whole-file alignment per replay, source-side deletions plus
substitutions in fixed / pause / Whisper order were 0 / 0 / 0 for 85
negation-marker characters, 5 / 5 / 60 for 179 numeral characters,
29 / 30 / 95 for 106 filler characters and 11 / 18 / 26 for 58 Latin
letters. These broad screens include word fragments and miss insertions.
No conclusion on meaning, negation scope or 99% facts follows. An added
post-run check reversed the integer spelling diagnostic on the unchanged
drafts. Both MLX systems emitted one eligible Arabic integer, 2008, with
matching spoken-form reference. Whisper emitted 17, with six matching
spoken spellings in context and 11 unresolved. Preserve raw errors,
including spelling conventions and speech disfluencies.

The random 25 included 17 perfect fixed-window units. The 19 disjoint
additional units came from 4/4 deletion-only, 5/5 insertion-only, 5/31
substitution-only and 5/11 multi-error remaining units. Re-decoded all
44 isolated source clips with Qwen 1.7B q8 and FireRedASR2 AED int8
without reference input. All completed. Qwen and FireRed matched the
reference in 17 and 16 random clips respectively. In 5/25 random and
7/19 stratified clips they shared the same nonempty normalized alternative.
The five random cases included two filler differences, two 儿 spellings
and one 比如 versus 例如. Model agreement cannot establish a labeling error.
Keep all 44 pending independent listening. No revised scores.

No evidence to tune pause thresholds or remove fillers from scoring.
Retain fixed MLX as an offline candidate. Require real phone and laptop
recordings, natural code switching and controlled live preview tests next.
All 326 Python evaluation tests passed.
[Reproduction](../../04-testing/benchmark/06-office.md#中文金融视频片段回放).

## Mono phone drafts and Mac file tasks (2026-12-19)

The development roster is frozen at 53 inputs. No independent validation
or final acceptance sources were opened. Future work uses these recordings
to improve the product. Prior data acquisition plans are superseded.

## Frozen phone comparison

[MagicData-RAMC](https://openslr.org/123/) is spontaneous two-person
indoor phone audio ([Yang et al.](https://arxiv.org/abs/2203.16844)).
Use only for local noncommercial diagnostics under CC BY-NC-ND 4.0.
No training or redistribution. Before reading the transcripts, take the
first three complete WAV members in archive order from the
[dev archive](https://huggingface.co/datasets/EaseZh/magicdata_ramc/tree/79d508c3c3de40a0db55135f78113a7dfe6066d2).
The download stopped after collecting the needed members. The six member
hashes are pinned locally. The full archive checksum was not verified.
See `.cache/evaluation/ramc-20261219/` for `protocol.md`, `freeze.py`,
`selection.json`, `development.json`, `compare_app.py`, per-recording
`{big,small}-report.json` and `review-roster.json`. No audio in Git.

Original 16 kHz mono PCM16, 5,669.95 s in total, six participant IDs.
No labeled simultaneous speech. Use the product adapter
`adapters/asr/qwen_mlx.py` with local 8-bit weights and
`--language Chinese`, 60 s fixed windows, OS network denial, no speaker
analysis, prompts, alignment or cleanup. Each model covered every PCM
sample in 97 windows with no retries. Verify recording SHA-256 before
and after decoding. Big then small once on each recording. Host load
uncontrolled. The denominator uses supplied labels with the project's
normalization, including letters in nonlexical tags.

| Conversation | Reference chars | 1.7B errors / CER | 0.6B errors / CER |
| --- | ---: | ---: | ---: |
| 1434 | 7,882 | 483 / 6.13% | 559 / 7.09% |
| 1447 | 6,926 | 437 / 6.31% | 456 / 6.58% |
| 1422 | 7,409 | 303 / 4.09% | 343 / 4.63% |
| Pooled | 22,217 | 1,223 / 5.50% | 1,358 / 6.11% |

1.7B D/I/S 302/358/563, 327.38 s, peak sampled process-tree RSS
2.89 GiB. 0.6B 378/343/637, 159.00 s, 1.72 GiB. RSS excludes driver
allocations. The larger model reduced deletions by 76 with 15 more
insertions. Prefer it for offline text when memory permits. Keep 0.6B
as a lower-cost option. No change to the default engine.

Separate sensitivity check excluding bracket metadata (8 LAUGHTER,
1 SONANT, 39 star and 57 plus markers) yields 1,153/22,147 (5.21%)
and 1,289/22,147 (5.82%). Keep the original scores above. The seeded
random sample of 25 (seed 20261219, 17 zero-error 1.7B units) and 25
disjoint stratified units await human review. Two model sizes share
an architecture. These results cannot establish a labeling error rate,
office CER acceptance, attribution, overlap recovery or fact accuracy.

## Mac delivery and replay

Use [the local worker](../../05-usage/cli.md#可选的中英混说离线原稿) with
Qwen3-ASR 1.7B 8-bit, Chinese hint, and the optional Qwen3-ForcedAligner
0.6B 8-bit. The worker runs with OS network denial. The separate
desktop test bundle, task database, linked models, copied adapters,
per-run logs and drafts live under `.cache/evaluation/draft-20261219/`.
No replacement of the installed application. The task keeps its original
model output and windows, checks the source file's SHA-256 again, and
exposes paragraphs to the Mac window, CLI and MCP. Recovery from one
failed alignment retains other windows. No smoothing or correction.

The first 1434 file task was stopped by the harness after 3.10 s when
host memory pressure reached level 2. Once normal, reran from scratch.
The aligned task completed in 147.43 s. To reduce cached memory, tested
MLX's `set_cache_limit(256 * 1024**2)` versus the default in separate
network-denied Python processes. Use the same single-model adapter and
arguments, including the alignment step. One pair per input, default
first, no host load controls. Text, ASR windows, token times, paragraphs
and source all matched exactly for each pair.

| Input | Default → 256 MiB cache, wall seconds | macOS time -l peak footprint in bytes |
| --- | --- | --- |
| ASCEND M4A, 58.46 s | 8.15 → 7.77 | 4,686,356,480 → 4,027,146,112 |
| SpeechIO WAV, 258.648 s | 20.86 → 20.56 | 4,732,772,416 → 4,343,569,792 |

Adopt the cache limit for the dedicated task process. No speed claim.
Cache size does not bound active memory. The 1,869.225 s phone file
task rerun with the cache limit and clause splitting took 144.38 s
(RTF 0.077). Sampled tree RSS peak fell from 3,102,244,864 to
2,033,860,608 bytes. MLX active peak remained 4,173,551,908 bytes.
These measure different allocations. The successful runs do not
establish reliability under memory pressure.

Replay intervals originally spanned a complete window without alignment.
With validated alignment, use sentence boundaries first. For sentences
over 15 s only, split near the midpoint at a supported comma between
aligned tokens, retaining at least 3 s each side. Both durations are
usability heuristics. Leave the original interval if uncertain. Compare
the same frozen text, windows and token times before and after grouping.

| Source | Windows | Sentence paragraphs → with clauses | Replay P95 seconds | Longest seconds |
| --- | ---: | ---: | ---: | ---: |
| 1434 phone conversation | 32 | 316 → 347 | 16.32 → 12.80 | 59.52 → 14.88 |
| SpeechIO financial video replay | 5 | 31 → 32 | 13.20 → 12.00 | 15.12 → 13.20 |
| ASCEND mixed M4A | 1 | 7 → 7 | 13.28 → 13.28 | 13.28 → 13.28 |

No gaps, duplicated intervals or changes to non-whitespace text in
these three recordings. Raw text remained byte-identical. The new full
1434 task matched the offline regrouping, including all 347 paragraphs.
Exported source-verified WAVs for first, middle and last paragraphs.
The 58.46 s M4A contains 58.496 s of decoded PCM. Keep that ASR timeline
and bound paragraph playback to the declared audio duration for small
AAC padding on a single zero-based track. More convenient intervals do
not prove that speech onset error meets the 1 s P95 target.

Rebuilt the local CLI and desktop test bundle. Used
`ASRDictation --file-replay recording.m4a --qwen` and
`--meeting-replay` to save and reopen the 7-paragraph archive, compare
it to the task JSON and reopen the 347-paragraph file. Verified missing
configuration and invalid model weights fail with `qwen_unavailable`.
Ran `uv run --offline --with 'mcp==1.26.0' python tests/qwen_file_task.py
"$(tools/dev path)/asr-tool" datasets/recording.m4a` for MCP submission, CLI
cancellation without publication, MCP retry, identical first page,
subtitles and verified paragraph audio. 18 CTest, 60 Swift and 331
Python tests passed. Keep this path optional. Speaker association,
independent office accuracy, factual recall and live performance remain
open. The next optimization uses existing mixed-language and Mandarin
inputs without further collection.

## Language preservation and incremental dictation (2026-12-19)

All experiments reuse the frozen development roster or previous development
event logs. No new audio sources or holdouts. Local run directory
`.cache/evaluation/language-preserve-20261219/`. No text cleanup. Independent
acceptance and bilingual semantic review remain open.

## Which words go missing?

Project one complete chronological character alignment onto reference units
with the existing `mono_audit.align`. Label the whole unit as crossing when
its annotated start and end strictly straddle a 60 s ASR cut. Kept all tags
and the existing reference order. Use the previous 1.7B Chinese-hint runs.

| Recording group | Deleted / characters in crossing units | Deleted / other characters |
| --- | ---: | ---: |
| ASCEND mixed | 8 / 381 | 217 / 5,980 |
| SpeechIO finance | 4 / 520 | 17 / 4,537 |
| RAMC phone | 14 / 1,627 | 288 / 20,590 |

Unit spans are coarse, and alignments may assign edits across a cut.
These are associations, not causal counts. With most deletions elsewhere
and limited existing gains from boundary repair, stop tuning these cuts.

## Language and prompt controls

Use [MLX Audio](https://github.com/Blaizzy/mlx-audio) 0.6.12
`system_prompt` and `language` independently with Qwen3-ASR 1.7B 8-bit,
temperature zero, fixed 60 s windows, 256 MiB allocator cache, OS network
denial. No speaker hints. Prompt text was “请按原话转写中英文混合语音，保留每种语言的原文，不翻译。”
Rotate run order by recording in `compare.py`. The inference process reads
audio and recording IDs. Separate scoring in `score.py` verifies source
hashes, baseline transcripts and identical ASR intervals. One pass per
condition. No relabeling or selective removal.

| Development group | Original setting | Same language plus instruction | Auto plus instruction |
| --- | ---: | ---: | ---: |
| ASCEND 11 mixed, CER errors / 6,361 | Chinese 688 | 681 | 1,481 |
| ASCEND English words / 839 | Chinese 204 | 204 | 425 |
| SpeechIO 6 finance replays, CER errors / 5,057 | Chinese 116 | 116 | 117 |
| CoVoST 6 English replays, WER errors / 333 | Auto 15 | Chinese plus instruction 16 | 14 |

Unprompted Chinese also gave 15/333 on CoVoST. On ASCEND the Chinese
instruction improved four recordings, hurt three and tied four. The
original 10.82% and prompted 10.71% both miss 10%. No English word gain.
Auto without instruction had 1,186 errors. Do not ship this prompt.

For a continuous speech control, reran all 73 windows of three Earnings21
calls with the Chinese hint (`calls.py`). Compared to frozen auto output
on identical waveforms, including the downmix as its own group. The
counterfactual applies every flagged alternative without human review.
Keep it separate from both raw scores.

| English recording | Auto WER errors | Chinese hint | If all alternatives applied | Flags |
| --- | ---: | ---: | ---: | ---: |
| Mono 4367318 | 421 / 4,323 | 843 | 552 | 1 / 29 |
| Mono 4384683 | 268 / 3,599 | 703 | 408 | 1 / 25 |
| Downmix 4386541 | 218 / 2,715 | 480 | 481 | 2 / 19 |

Chinese conditioning sometimes translates long English passages and retains
English names. Short English reading alone missed this risk. Offer automatic
language separately for English calls in the desktop Qwen menu. Replayed
4384683 via `--file-replay ... --qwen-auto` in an isolated app. Verified
source fingerprint, identical auto text and all 25 raw windows, aligned
paragraph text, export and reopening of 222 paragraphs. This is a development
reproduction, not a new English acceptance group.

## Auditable alternatives without overwriting speech

A single-model run of `adapters/asr/mixed_qwen.py` without `--backup`
keeps the model and PCM in memory. Only re-decode automatically tagged
English windows with Latin text and no Han, using Chinese conditioning.
Reuse the prior mixed-script heuristic (at least 12 Han and 3 Latin runs)
only to surface disagreements. Retain the original, timing, both candidates
and any optional retry failure. Existing explicit two-model mode is separate.

Ran all 11 ASCEND development files with this entry under network denial,
93.85 s total including per-file startup and 6.46 s in the review step.
All auto drafts matched their originals at 1,186/6,361 characters and
312/839 English words. Two windows raised flags. Taking both alternates
hypothetically changes 398 to 92 and 223 to 36 errors on those files,
693/6,361 overall and 199/839 English words. This is not delivered CER.
The four English false positives above rule out unconditional substitution.
The marked ASCEND JSON reopened in the desktop reader and a source-verified
60 s original range was extracted. See `real.log`, `controls.log` and
`mixed/`. No default engine change.

## Mac dictation writes and failure handling

Replay stored JSONL events through the compiled Swift `Transcript` and
`InsertionAnchor` using `main.swift` in the local run directory. Compare
full replacement with trimming identical leading and trailing extended
grapheme clusters. Validate the entire document and UTF-16 caret after each
change in an in-memory document with an existing selection, emoji and
surrounding text. Repeat for native line breaks and flattened web input.
No accessibility events sent to user applications.

| Web input simulation | Updates | Written UTF-16 units before → after | Selected units before → after |
| --- | ---: | ---: | ---: |
| 3 ASCEND MLX streams from quality-live-prefix | 261 | 53,710 → 2,633 | 52,566 → 1,489 |
| 3 AliMeeting native streams from live-natural-native | 358 | 41,773 → 1,000 | 41,104 → 331 |
| Overall | 619 | 95,483 → 3,633 | 93,670 → 1,820 |

All simulated states agreed with full replacement. A 96.2% reduction
in written units is not an ASR quality or latency result. Keep real
AX targets and 400 microphone turns as open acceptance items. The Mac
adapter still verifies the complete value, selection and focus. Abort
if even a canonically equivalent external edit alters UTF-16 offsets.

The previous reader skipped malformed records and could present truncated
speech as successfully delivered. The new reader delivers complete records
in order, stops on a malformed or oversized line and reports EOF after the
last complete record. The app stops correction and automatic copy on
interruption. A repeated helper-exit test exposed SIGPIPE (signal 13) on a
control write. Set F_SETNOSIGPIPE on this descriptor, handle a closed
channel, and avoid QUIT on immediate shutdown. Tested invalid JSON, missing
text, oversized line, abrupt partial EOF, closed stdin, process replacement
and a damaged replay with a subsequent false run_end. The isolated app
exited 1 without a success transcript. A normal network-denied replay used
the rebuilt native engine, no target app, no correction requests and no
microphone. Accelerated playback dropped reviews at its deadline, so its
117/387 errors on spk12-ses1 are a smoke test only.

## Paced desktop baseline

Replayed the three existing ASCEND development files at original speed
through the rebuilt desktop service with `--replay-realtime`, OS network
denial, no terminology, no text cleanup, no speakers. Each recording started
after the engine indicated readiness. Compare the streaming endpoint text to
its final on the same input. The offline column uses the existing Chinese-hint
1.7B run and has no real-time deadline. Counts include all reference text.

| Case | Initial / final / offline character errors | First nonempty event after reference onset | Capture stopped to run end |
| --- | ---: | ---: | ---: |
| spk12-ses1 | 117 / 110 / 52 of 387 | 0.958 s | 1.005 s |
| spk7-ses2 | 67 / 78 / 36 of 354 | 0.319 s | 0.801 s |
| spk7-ses3 | 52 / 53 / 39 of 214 | 0.309 s | 0.864 s |
| Total | 236 / 241 / 127 of 955 | — | — |

19 endpoints, 19 unique finals. Eleven local reviews accepted, four
rejected, three low confidence, one deadline. Initial / final / offline
deletions 112 / 117 / 40, English errors 66 / 67 / 35 of 144. Timing from
the host reader includes the effect of delivering a 160 ms packet at its
start. First nonempty text can be wrong. No first-correct or microphone
P95 claim. Local scripts `paced.py` and `score_live.py`, logs
`*-native.jsonl`. Replaying these additional events through the Swift
edit logic preserved every state for 324 changes. Web write volume was
57,388 → 1,522 UTF-16 units. Do not add more review rules on these three
files. Compare a different acoustic reviewer at identical endpoints, with
English retention, deletions and the same deadline as joint criteria.
