# 普通话、中英混说与 FireRed

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Mandarin Read-Speech Comparison

All three models completed the same 409 official FLEURS Mandarin validation
clips in 18 fixed development replay groups, with network denied, no speaker
claims, unchanged human references, no terminology prompt, and baseline VAD.
Scores are weighted by all 14,729 normalized reference characters, retaining
numbers, repetitions, negation, foreign names, and parenthetical English text.
No reference edits were made to improve a candidate's score.

| Model | CER | Worst replay CER | Runtime | Peak sampled RSS |
|---|---:|---:|---:|---:|
| Whisper Turbo | 8.10% | 13.41% | 396.98 s | 1.10 GiB |
| Full Whisper large-v3 | 9.33% | 15.82% | Timing inconsistent | 3.42 GiB |
| SenseVoice 2024 int8 | 9.80% | 13.76% | 184.65 s | 0.73 GiB |

Reports: `.cache/evaluation/fleurs-turbo-dev/`, `fleurs-full-whisper-dev/`,
and `fleurs-sensevoice-dev/`. Error counts are 1193, 1374, and 1444 respectively.
Full Whisper's binary SHA-256 is
`3870bbaed54787ac55e92941e96ad9c58ce31a8f60a6233d3eb1fef324ac66be`;
SenseVoice's is
`d4fcf08e4e5701226841409def1e2939df5cf2c85ec54afb866aafe822d06026`.
Both alternatives regress overall text accuracy and are rejected as defaults.
None meets the initial <=5% clear-Mandarin target. The word-space-based
`chronological_wer` in these reports is not a meaningful Chinese word-error
benchmark; CER is the text selection metric here.

A later clock audit found that full Whisper group 00 logged 259.46 seconds in
`/usr/bin/time` but 134.07 seconds in the outer timer. The original report's
1168.21-second total is not reliable wall-clock performance evidence; system
logs total 1292.76 seconds. Original artifacts are preserved. The accuracy
result and rejection as a default are unchanged.

Replay groups are not continuous meetings, the official clip-by-clip protocol,
or independent acceptance data. These runs do not prove diarization accuracy,
real-time performance, correction precision, or peak driver/ANE memory.

### Nano Reliability and Segmentation

The original 26-second Nano screen exhausted the pinned export's 512-token
context capacity: one window used 462 context tokens and generated 50 tokens.
The SDK returned success, but the evaluator rejected the potentially truncated
output (`fleurs-nano-screen-dev`). Hard 12-second splitting then failed on
replay group 02: an artificial 425 ms tail returned empty text/tokens without
the required generation diagnostic (`fleurs-nano-short-dev`). The failed
comparisons have no ranked aggregate CER. Missing diagnostics are not ignored,
and empty windows are not silently removed.

The pause-aware Nano candidate completed all 18 FLEURS replays with the same
human references and network denied:

| Pipeline | CER | Worst replay CER | Runtime | Peak sampled RSS |
|---|---:|---:|---:|---:|
| Whisper Turbo baseline | 8.10% | 13.41% | 396.98 s | 1.10 GiB |
| Nano, pause-aware 12 s | 8.68% | 12.21% | 767.40 s | 2.66 GiB |

Nano made 1279 errors over 14729 reference characters, versus Turbo's 1193.
Report: `.cache/evaluation/fleurs-nano-pause-dev/`. Binary SHA-256:
`e823d7d6654597ea4ba5aa9b9fa2c74e27f62a9a6eb2fe044cf43d9019923967`.
The improved worst group does not offset the worse aggregate CER. Segmentation
also differs, so this compares pipelines rather than isolating model weights.
Other local work overlapped portions of this run; timing is not an isolated
performance benchmark. Nano is not adopted as the default.

## Mixed-Language Development

Turbo completed all 213 original human-labelled ASCEND development clips in
11 speaker/session replays, with network denied, no terminology prompt, and no
speaker scoring. The same fixtures were rerun after the correction guard fix:

| Replay group | Turbo CER | CER after guard fix |
|---|---:|---:|
| spk12-ses1 | 17.57% | 17.57% |
| spk12-ses2 | 16.98% | 16.98% |
| spk12-ses3 | 15.73% | 15.73% |
| spk12-ses4 | 32.20% | 32.20% |
| spk20-ses1 | 22.18% | 22.18% |
| spk20-ses2 | 22.65% | 22.65% |
| spk20-ses3 | 17.66% | 17.66% |
| spk20-ses4 | 5.90% | 5.90% |
| spk7-ses1 | 45.35% | 45.35% |
| spk7-ses2 | 53.95% | 53.95% |
| spk7-ses3 | 41.12% | 41.12% |
| Reference-weighted total | 24.34% | 24.34% |

Both runs have 1548 errors over 6361 normalized reference characters, and all
11 output JSON hashes match. Original speech totals 15.65 minutes; replay
duration including gaps is 1163.08 seconds. Reports are in
`.cache/evaluation/ascend-turbo-dev/` and `ascend-guard-dev/`. The baseline took
95.32 seconds with 1.18 GiB sampled peak RSS; the rebuilt product took 96.19
seconds with 1.15 GiB. The latter binary SHA-256 is
`5d6a5660b4d49a7a2e2765c900deaffc554cf6ddbae06b58b8099053a124003b`.
The word-space-based `chronological_wer` is not used to rank mixed Chinese text.

One accepted correction in spk12-ses2 reduced errors from 62 to 37 over 161
reference characters in both runs. Zero harmful accepted corrections were
observed, but one example cannot establish correction precision. The guard
now protects common English number words, additional English negation terms,
curly-apostrophe contractions, and Chinese financial numerals. Focused native
tests first reproduced missing protection before the fix. This is conservative
lexical protection, not a guarantee of semantic equivalence or correct numbers.

### Alternate-Language Review Screen

One held-in-development-group experiment replaced a low-confidence Whisper beam
retry with the other of English or Chinese when both language probabilities
were plausible. The screen uses `ascend-spk7-ses2-mixed-dev`, the pinned
large-v3-turbo Q8 model, Metal, network denied, and the existing final delivery
guard. A log entry confirms one actual English-to-Chinese retry on the
43.67–55.98 second review window. The baseline selected an English retry for
that window, while the alternate-language candidate did not select its
replacement. Final CER increased from 157/354 (44.35%) to 172/354 (48.59%).
The English retry it displaced reduced that window from 77 to 62 errors. No
product behavior changed.

The development output also confirms two accepted changes in this case
reduced their local errors from 124 to 95, but the complete recording worsened
because the alternate retry replaced one useful candidate. This single
non-independent screen rejects adopting the rule as implemented. No wider
language-probability sweep was run. Source, binary, report, input and model
fingerprints are retained under
`.cache/evaluation/macos-ascend-alternate-language-wide/` and
`.cache/evaluation/macos-ascend-alternate-language-wide-spk7-ses2-v2/`.

A separate reference-backed audit of the 32 already-produced development
review candidates scored three selected and 29 rejected candidates. Of the
24 scored rejected candidates, nine would improve character errors in
isolation, seven would worsen them, and eight tie. The accepted scored changes
reduced errors from 183 to 154 over 341 reference characters. Five rejected
candidates cross utterance boundaries and remain unscored. This is an audit of
triggered retries, not an estimate of product-wide correction benefit.

The pause-aware Nano candidate failed on spk12-ses4 after three completed
groups (`ascend-nano-pause-dev`). A window with 201 context tokens repeatedly
generated the same phrase until the configured 256-token output limit. The
strict evaluator rejected the run rather than ranking partial output or
removing repetitions. Its successful FLEURS run therefore does not establish
reliability on spontaneous mixed speech. No aggregate Nano ASCEND CER or
speaker improvement is claimed.

### Automatic History Prompt

Manual inspection of the existing mixed-language development outputs found
Chinese speech rendered in English and a repeated previous sentence in an
English-led window. This motivated an isolated no-history experiment, without
changing references or forcing a source language. The complete 11-group
comparison rejected globally disabling history:

| Pipeline | CER | Errors / reference characters | Worst group CER |
|---|---:|---:|---:|
| Turbo, default history | 24.34% | 1548 / 6361 | 53.95% |
| Turbo, no automatic text history | 28.42% | 1808 / 6361 | 50.00% |

Five groups improved and six regressed. The better worst group does not justify
the worse aggregate. Report: `.cache/evaluation/ascend-no-history-dev/`; binary
SHA-256 `1db184f9300443258f64a9e5c971dc0ec1413b8f616059e12f86388168754d1b`.
Runtime was 126.45 seconds and sampled peak RSS 2.89 GiB; other build/install
work overlapped this run, so these are not isolated performance measurements.
One correction reduced errors from 42 to 40 over 120 reference characters;
it does not establish safe automatic correction. The default retains history.

The final product rebuild was rerun on all 11 ASCEND development groups with
network denied (`ascend-final-dev`). Removing only the new `history_prompt`
metadata field makes every output JSON identical to `ascend-guard-dev`;
text, timing, corrections, and review signals are unchanged. CER remains
24.34%, runtime is 97.22 seconds, and sampled peak RSS is 1.15 GiB. Final binary
SHA-256: `2d19fa490d31b52415a5d0fa7417db7c532b995bfa281fc4e89dab0cb2851a00`.
Both native tests, 45 Python evaluation tests, shell syntax checks, and the
temporary-directory build/install check pass. Linux, Windows, and NVIDIA
runtime behavior have not been tested on this Mac.

## FireRedASR2 Comparison

The pinned CTC and AED int8 exports completed all 11 ASCEND development replays with
network denied, the same audio and human references, baseline VAD/window
planning, no terminology prompt, and no speaker claims:

| Replay group | Turbo CER | FireRed CTC CER | FireRed AED CER |
|---|---:|---:|---:|
| spk12-ses1 | 17.57% | 24.29% | 16.28% |
| spk12-ses2 | 16.98% | 20.40% | 10.41% |
| spk12-ses3 | 15.73% | 23.17% | 16.85% |
| spk12-ses4 | 32.20% | 27.50% | 21.21% |
| spk20-ses1 | 22.18% | 22.56% | 10.53% |
| spk20-ses2 | 22.65% | 15.86% | 2.91% |
| spk20-ses3 | 17.66% | 13.60% | 11.22% |
| spk20-ses4 | 5.90% | 14.67% | 6.80% |
| spk7-ses1 | 45.35% | 18.62% | 15.27% |
| spk7-ses2 | 53.95% | 20.06% | 9.60% |
| spk7-ses3 | 41.12% | 22.90% | 16.36% |
| Reference-weighted total | 24.34% | 21.29% | 13.58% |

CTC made 1354 errors over 6361 reference characters, versus Turbo's 1548.
Six groups improved and five regressed; the worst group improved from 53.95%
to 27.50%. This is useful development evidence, not a universal model win or
commercial acceptance. Manual inspection of spk7-ses2 showed preserved Chinese
where Turbo emitted English, but English phonetic/spelling errors remain.

Report: `.cache/evaluation/ascend-firered-ctc-dev/`. Binary SHA-256:
`03e37b91936a5d39ecc8a5750bc595c9a099d9ed1b7c235a5c863ab04be01f70`.
Complete-process elapsed time was 318.51 seconds for 1163.08 seconds of replay;
peak sampled process-tree RSS was 1.40 GiB. Across 59 windows, median decode
time was 5.11 seconds, nearest-rank p95 6.61 seconds, and maximum 6.75 seconds.
These windows can contain up to 26 seconds of audio. This is not a low-latency
streaming result; model-loading, audio availability, and concurrent-review
costs cannot be inferred from the window throughput. Model downloads overlapped
parts of the run, so this is not an isolated hardware performance benchmark.
CTC has no verified terminology bias or speaker attribution in this adapter.
The product default is unchanged pending broader accuracy and product checks.

The first fixed FLEURS replay, containing 24 official validation clips, scored
8.99% CER (70/779 characters), versus Turbo's 5.26% (41/779). It took 54.80
seconds for 308.18 seconds of replay (`fleurs-firered-ctc-screen-dev`). This
single-group screen is not an aggregate FLEURS score and does not establish a
clear-Mandarin improvement. It reinforces the need to check multiple domains
before changing the default for all files.

CTC also completed the full 31.84-minute AliMeeting R8009_M8020 recording with
network denied (`ali-firered-ctc-screen-dev`). CER was 11.21% (956/8528
characters), versus Turbo's 14.52% (1238/8528). Runtime was 505.33 seconds and
sampled peak RSS 1.38 GiB. This recording has only 6.56% union overlap; one
lower-overlap meeting does not represent the six-meeting development set.
The <=10% Mandarin-meeting target is still unmet on this screen. The CTC run
has no speaker scoring, so this result does not establish better attribution
or viewpoint separation.

AED made 864 errors over the same 6361 reference characters, 44.19% fewer
errors than Turbo. Nine groups improved and two regressed; the worst group
scored 21.21%. All 59 windows passed the known decoder-budget/Unicode checks
with verified native `max_len=1024`. This is the strongest mixed-language
development result so far, but it is not an independent acceptance result.
Report: `.cache/evaluation/ascend-firered-aed-dev/`. Binary SHA-256:
`43326a04e337bee3aa05e4544c7a9f2e64863473cd63b3a85127762d23564df5`.

AED took 434.67 seconds for the 1163.08-second replay and peaked at 2.13 GiB
sampled process-tree RSS. Median window decode time was 6.73 seconds,
nearest-rank p95 9.06 seconds, and maximum 10.23 seconds. Windows extend to
26 seconds, and these measurements exclude live audio collection and a second
concurrent recognizer. The result motivates an accurate local file/review
candidate; it does not meet or prove the live provisional/finalization gates.
No correction precision, terminology-bias support, acoustic alignment, or
speaker-attribution improvement follows from this text-only comparison.

The unchanged-window AED failed the first FLEURS screen: CER 16.94% (132/779),
versus Turbo 5.26% (`fleurs-firered-aed-screen-dev`). Inspection found whole
sentences omitted after long pauses inside otherwise covered audio windows.
Splitting at detected gaps reduced the same screen to 6.29% (49/779), with
unchanged 200.96 seconds of total window coverage and 69.30 seconds runtime
(`fleurs-firered-aed-gap-screen-dev`). Previously omitted sentences returned;
no reference or scoring changes were made. This is a diagnosis and development
fix, not a full FLEURS score. The gap candidate binary SHA-256 is
`68902df7b7b30b63f67738aa8977157b5c2b11139180ec40d1dc85bb99da956b`.
Residual errors include an incorrect ordinal and foreign names, alongside
spoken-number versus digit formatting differences. Normalizing formatting
alone would not establish preservation of numbers or correct content.

The gap candidate subsequently completed all 11 ASCEND development groups
(`ascend-firered-aed-gap-dev`): CER 13.65% (868/6361), worst group 21.21%,
447.52 seconds runtime, and 1.95 GiB sampled peak RSS. Ten groups retained the
same errors as unchanged-window AED; spk20-ses1 increased from 28 to 32 errors
(10.53% to 12.03%). The 60 decoded windows had p95 9.28 seconds and maximum
10.53 seconds. This preserves most of the mixed-language gain while repairing
the diagnosed read-speech omission, but it is not uniformly better.

The fixed gap candidate then completed all 18 FLEURS development groups
(`fleurs-firered-aed-gap-dev`): CER **8.91% (1312/14729)** versus Turbo's
8.10% (1193/14729). Seven groups improved, nine regressed, and two tied;
the worst group was 08 at 18.12%. Sampled peak RSS was 2.09 GiB. All 429
windows passed the generation guards, but this is not a clear-Mandarin win.
No scoring normalization or reference text was changed.

Group 00 has inconsistent timing: the outer timer recorded 97.48 seconds,
`/usr/bin/time` recorded 1823.54, and native decode durations sum to 1819.53.
The precise cause is unverified; the run cannot establish processing speed
or live latency. The original outer total is 1330.38 seconds, while system
logs total 3055.75 seconds. Reports remain unmodified for traceability, and
new runs explicitly cross-check these clocks. The other audited FireRed CTC,
AED, and gap ASCEND runs had no material clock disagreement.

Inspection of group 08 found a baseline cut at 168.20 seconds splitting one
sentence after a long pause at 153.885 seconds. The restart candidate keeps
that sentence's audio together through 170.24 seconds. It reduced this group's
errors from 181 to 166 (18.12% to 16.62%) while retaining exactly 247.34 seconds
of decoded coverage; windows decreased from 25 to 24. Report:
`fleurs-firered-aed-restart-screen-dev`, binary SHA-256
`04ba8aeea0c1ddb87be4c633c8ffac36f4b439a3e92c3a077125f9709c1f0cb9`.
Its system duration was 87.37 seconds, consistent with the outer timer, and
sampled peak RSS was 1.92 GiB. This is a targeted development screen, not a
full FLEURS score or an accepted replacement. Complete restart regressions and
Mandarin-meeting comparisons remain open; no reserved acceptance case was run.

The width-three restart screen on the same group 08 also improved over its
width-three gap control: **14.21% (142/999)** versus **15.22% (152/999)**.
Coverage stayed at 247.34 seconds and windows decreased from 25 to 24.
Report: `fleurs-firered-aed-beam3-restart-screen-dev`, binary SHA-256
`cb2b567f4adbad1f064e5c4dcb6b48242ced2d1e04dceb8119fd0ce973229ba7`.
Both clocks agreed at 162.47 seconds, with 1.82 GiB sampled peak RSS. This
screen overlapped the complete width-three FLEURS run, so it cannot establish
isolated speed. It remains a targeted segmentation result, not an aggregate
clear-Mandarin or speaker-attribution improvement.

Upstream `FireRedTeam/FireRedASR2S` at commit
`4e7d9aaf4482a47cec1724807026b9b151926eb5` uses beam search and, optionally,
CTC forced alignment of the AED token sequence via `torchaudio.functional.forced_align`.
The pinned native AED API currently supports only greedy decoding and does
not expose that alignment. These are specific remaining capability gaps;
transferring timestamps from a separately decoded CTC transcript would not
reproduce forced alignment or justify speaker attribution.

The unchanged gap candidate completed the full 31.84-minute AliMeeting
R8009_M8020 screen (`ali-firered-aed-gap-screen-dev`) with network denied:

| Pipeline | CER | Substitutions | Deletions | Insertions |
|---|---:|---:|---:|---:|
| Turbo baseline | 14.52% | 348 | 844 | 46 |
| FireRed CTC | 11.21% | 215 | 696 | 45 |
| FireRed AED gap | 10.23% | 126 | 687 | 59 |

AED made 872 errors over 8528 reference characters, 29.56% fewer than Turbo.
Substitutions improved substantially, but insertions increased and deletions
remain 78.78% of its errors. It still misses the <=10% meeting target on this
single, lower-overlap recording; no full six-meeting result is implied.
The text-only run does not score speaker identity or correction precision.
All 91 windows passed generation checks. System and outer durations agreed
at 736.60 seconds (RTF 0.386), with 2.28 GiB sampled peak RSS. Native window
p95 decoding was 10.84 seconds and maximum 11.48 seconds, on up to 26 seconds
of audio, excluding ingestion and a simultaneous first-pass recognizer.
These are file-mode measurements and do not establish live finalization latency.

The attempted full six-meeting AED gap comparison (`ali-firered-aed-gap-dev`)
failed on the first recording, R8001_M8004, after all 88 windows were decoded.
Eight windows exhausted their duration-derived generation budget, with repeated
fillers or phrases. The first was 95.935-121.935 seconds, generating 207 tokens
against a budget of 207; further failures began at 493.94, 536.575, 590.20,
706.43, 1011.38, 1169.885, and 1333.65 seconds. The evaluator rejected the run.
There is no ranked CER for this failure, and the remaining five meetings were
not run in that invocation. Successful easier screens do not establish broad
meeting reliability. Raw output and failure logs remain available for diagnosis.

The native width-one implementation reproduced all 26 complete result objects,
token arrays, sample counts, and boundaries on FLEURS group 00 exactly
(`fleurs-firered-aed-beam1-parity-dev`). Its SHA-256 is
`a2ef23061d2bb82fbc5130c60fc3350c3955464a4db5240ff0b7c749483fd905`.
This validates this integration screen, not parity on every language or model.
The width-three profile also returned identical text/tokens on this group
(`fleurs-firered-aed-beam3-screen-dev`), at 6.29% CER (49/779). System duration
increased from 70.49 to 93.88 seconds, with both outer clocks consistent.
Width-three sampled peak RSS was 1.88 GiB; no speed or accuracy advantage follows
from this screen. Its SHA-256 is
`1e60c962b09e2c1c4e810422316ead404f1df697fd70b759938eff4f0fdbdf72`.

The same width-three binary completed all 88 windows of the difficult full
R8001_M8004 recording (`ali-firered-aed-beam3-screen-dev`). All eight previously
exhausted windows now terminated with content, although finite repeated words
remain and have not been removed. CER was **50.81% (5444/10715)** versus Turbo's
63.47% (6801/10715), a 19.95% relative error reduction. This comparison changes
both recognizer and search; the failed greedy AED run is not ranked.

| Pipeline | Substitutions | Deletions | Insertions |
|---|---:|---:|---:|
| Turbo baseline | 1363 | 5390 | 48 |
| AED width three | 547 | 4823 | 74 |

Deletions are still 88.59% of the new errors. Runtime was 767.76 seconds for
1573.85 seconds of audio, with consistent clocks and 2.26 GiB sampled peak RSS.
Window decoding p95 was 17.37 seconds and maximum 20.75 seconds. These are
file-mode measurements, not live latency or a speaker-attribution result.
The <=10% meeting target is still far from met.

An amplitude/coverage audit found early human-annotated speech at roughly
-46 to -49 dBFS RMS following a much louder opening sound. Seventy-three
complete reference utterances, containing 646 normalized characters, have no
intersection with the decoded windows. This establishes a coverage problem,
not an exact attribution of all deletions: the references have utterance timing,
and overlapping speakers also contribute substantial errors. The separate
leveling experiment tests this observed failure without changing VAD thresholds
or using reference boundaries to cut input audio.

Width three also completed the full 213-clip ASCEND development selection
(`ascend-firered-aed-beam3-dev`), keeping all 60 window boundaries/sample counts
identical to greedy AED gap:

| Pipeline | CER | Errors / reference characters | Worst group CER |
|---|---:|---:|---:|
| Turbo baseline | 24.34% | 1548 / 6361 | 53.95% |
| AED gap greedy | 13.65% | 868 / 6361 | 21.21% |
| AED gap width three | 12.64% | 804 / 6361 | 18.18% |

Relative to greedy gap, six groups improved, three regressed, and two tied;
relative to Turbo, nine improved and two regressed. All generation checks
passed. Runtime was 648.70 seconds (versus greedy gap 447.52), with consistent
clocks and 2.29 GiB sampled peak RSS. Some building/coverage checks overlapped
this run, so timing is not an isolated throughput measurement. Window decoding
p95 was 15.39 seconds and maximum 17.40 seconds. Neither speaker attribution,
terminology bias, correction precision, nor concurrent live latency is verified.

#### Cross-model recording oracle

The four complete development reports were aligned by recording ID and the
same 6,361 reference characters. Whisper made 1,524 errors, FireRed CTC 1,354,
FireRed AED gap-greedy 868, and FireRed AED gap beam-three 804. Taking the
lowest-error model separately for each recording yields 787 errors, or 12.37%
CER, only 17 fewer than using beam-three for every recording. Beam-three is
uniquely best on five groups, AED greedy on two, and Whisper on one. Three
groups tie between Whisper/AED greedy or AED greedy/beam-three. CTC is not the
unique best on any complete group.

This is a reference-informed upper bound, not a deployable router or an
independent evaluation. It suggests that recording-level model choice has
little remaining headroom in this set, while beam-three is slower and consumes
more memory. No automatic model selection was implemented. Any useful routing
candidate must choose from runtime-available evidence and improve a separate
development set without increasing errors on other scenarios.

#### FireRed AED CPU thread count screen (2026-12-16)

On the M2 Pro host, paired the complete 11-recording ASCEND mixed-language
development set with the same FireRed AED int8 weights, 60 window boundaries,
VAD, decoding parameters, and scorer. The only intended change was ONNX Runtime
CPU threads, from one to four. Both runs denied network access. Audio and
reference hashes, window boundaries/sample counts, per-recording CER and WER,
and every decoded window text matched.

| ORT CPU threads | CER | Total inference time | Peak sampled process-tree RSS | Host memory pressure |
|---:|---:|---:|---:|---:|
| 1 | 13.65% (868 / 6361) | 463.52 s | 2,451,996,672 bytes | 1 |
| 4 | 13.65% (868 / 6361) | 299.49 s | 2,427,486,208 bytes | 1 |

Four threads reduced total elapsed time by 35.4% and measured peak RSS by
about 1.0%. This is one sequential paired screen, not a repeated variance
study. Process-tree RSS excludes driver and ANE allocations. The score remains
above the 10% product CER target, with a worst recording at 21.21%, so the
thread-count result is a resource/throughput finding rather than an acceptance
pass. Detailed manifests, logs, and per-recording outputs remain under
`.cache/evaluation/macos-firered-sdk-ort116-threads1-ascend-dev/` and
`.cache/evaluation/macos-firered-sdk-ort116-threads4-ascend-dev/`. The output
JSON hashes differ because they contain run-specific timings, while decoded
text matches at every window.

#### Qwen3-ASR MLX adapter screen (2026-12-16)

Added a developer-only candidate adapter for `mlx-audio` Qwen3-ASR so the same
fixture validator, scorer, network-denial sandbox, and resource monitor can be
used for an Apple Silicon model comparison. The model was downloaded from
ModelScope through the authorized `127.0.0.1:7890` proxy. The pinned repository
revision is `70ccd0ba0c24b0c78efc313ce81c1c78c64a3dd7`. Its Apache-2.0 4-bit
`model.safetensors` file is 708,236,945 bytes with SHA-256
`70c7e67e588062adce4f10796e47ad42ead51c6671eda61a0987eae38ca95ddf`.
The `mlx-audio==0.6.12` wheel SHA-256 is
`9de18c5223cd2ee0aa37c57f7e4cbee0bb856fe0f259ce66fc04a55e406ca310`, and the
isolated environment uses MLX 0.32.5 on the M2 Pro, macOS 15.4.1.

The complete `ascend-spk12-ses1-mixed-dev` recording ran with network denied.
The scored CER is 21.96% (85 / 387), WER is 56.72% (38 / 67), model load was
1.01 seconds, inference was 1.46 seconds, sampled process-tree peak RSS was
981,712,896 bytes, and host memory pressure stayed at level 1. The paired
FireRed AED run on the same recording scored 16.28% (63 / 387). This first
development sample therefore does not show a quality advantage for the MLX
candidate. It is too small to decide model selection. This earlier run did not
record generation-token count, so it cannot establish whether generation reached
the model's token limit.

The candidate now records the 8,192-token limit and generated-token count,
and rejects a result that reaches the limit or contains multiple internal chunks.
The library reports an aggregate token count across chunks, so the latter cannot
establish whether an individual chunk reached its limit. A guarded repeat of
the single recording stopped at host memory pressure level 2 after 2.07 seconds,
with a sampled process-tree peak of 959,234,048 bytes. It produced no score.
Evidence is retained under `.cache/evaluation/mlx-qwen-generation-guard-spk12-ses1/`.

#### Qwen3-ASR MLX fixed-window experiment (2026-12-16)

On 2026-12-17 the fixed-window single-recording run was retried with the same
network denial and host-pressure guard. It stopped during model loading at
pressure level 2 after 2.03 seconds, with sampled process-tree RSS peaking at
890,454,016 bytes. No hypothesis or score was produced. The manifest and log
are retained in `.cache/evaluation/mlx-qwen-fixed20-spk12-ses1-20261217/`.

The development candidate now divides audio into consecutive, non-overlapping
20-second windows and records generation-token count for each window. Each
generation is checked independently against the token limit before any result
is published. The full waveform is covered, including a short final window.
This fixed-boundary policy can split a word or sentence, so its recognition
quality needs a paired evaluation before adoption. The 67 evaluation-tool
tests include a simulated model covering window boundaries, the short tail,
and rejection at the token limit.

A network-denied run on `ascend-spk12-ses1-mixed-dev` stopped while loading
the model, before producing a hypothesis, when host memory pressure reached
level 2. It ran for 2.13 seconds with a sampled process-tree peak of
914,538,496 bytes. This gives no quality or inference-resource measurement
for the window policy. The manifest and log are retained under
`.cache/evaluation/mlx-qwen-fixed20-spk12-ses1-v1/`. The earlier full-recording
screen used a different candidate and its score is not a fixed-window result.

An initial single-recording attempt and two complete-set attempts used the normal
resource monitor. Each stopped before producing a scored recording when host
memory pressure reached level 2. The single-recording attempt stopped after
4.12 seconds at a sampled process-tree peak of 654,721,024 bytes. The complete-set
attempts stopped after 2.13 and 2.11 seconds at peaks of 703,905,792 and
970,014,720 bytes. They are recorded as incomplete runs, not model scores. The separate single-recording screen
completed at pressure level 1. Re-run the complete paired comparison when the
host can sustain the MLX model load without crossing the resource guard. The adapter is tracked at `tests/evaluation/mlx_qwen_candidate.py`. The checkpoint,
isolated runtimes, run logs, and manifests are under the ignored `.cache/evaluation/`
directory. Product defaults are unchanged.

#### FireRed CoreML provider and resource probe (2026-12-16)

The sherpa-onnx Python wheel cached on this host resolves ONNX Runtime 1.16.3,
while the FireRed wrapper requests ORT API 28. The first CoreML-provider
diagnostic terminated with a segmentation fault during initialization. A
separate ONNX Runtime 1.28.0 macOS arm64 wheel was downloaded through the
authorized local proxy from the Tsinghua PyPI mirror and placed in an ignored
evaluation directory. The corrected diagnostic loaded the FireRed AED int8
model and requested `provider=coreml` for one 26-second ASCEND development
window. The host-pressure guard stopped it after 11.42 seconds at pressure
level 2; peak sampled process-tree RSS was 5,113,151,488 bytes. No hypothesis
or accuracy score was produced.

A separate six-second prefix screen completed under the same provider request
and a CPU control, both with memory pressure at level 1. The texts were
identical. The CoreML-requested run took 12.81 seconds and peaked at
3,852,451,840 bytes process-tree RSS; CPU took 3.80 seconds and peaked at
1,856,438,272 bytes. Both measurements include model startup and cover one
window. The debug logs do not confirm which provider executed the graph, so
this does not establish CoreML node coverage, accuracy, or a steady-state
speed comparison. The probe gives no evidence to continue this CoreML route on
the current host. Scripts, logs, and runtime wheel hash are retained under
`.cache/evaluation/macos-firered-coreml-screen/` and
`.cache/evaluation/onnxruntime-1.28.2/`.

The complete width-three FLEURS comparison subsequently finished all 409 clips
in 18 development replays (`fleurs-firered-aed-beam3-dev`). All 429 windows and
sample counts exactly match greedy gap, and every generation guard passed:

| Pipeline | CER | Substitutions | Deletions | Insertions | Worst group CER |
|---|---:|---:|---:|---:|---:|
| Turbo baseline | 8.10% | 499 | 620 | 74 | 13.41% |
| AED gap greedy | 8.91% | 548 | 624 | 140 | 18.12% |
| AED gap width three | 8.67% | 538 | 604 | 135 | 15.22% |

Width three reduced greedy gap's errors from 1312 to 1277 / 14729 characters;
nine groups improved, two regressed, and seven tied. Against Turbo, eight
improved, nine regressed, and one tied. It therefore remains unsuitable as a
universal replacement despite the mixed-language improvement. Runtime was
1781.84 seconds for 5003 seconds of replay, with consistent clocks in all
groups and 2.20 GiB sampled peak RSS. Some builds, downloads, and the restart
screen overlapped this run, so it is not isolated throughput. References and
normalization are unchanged; numeric expressions and foreign proper names
remain scored. This result does not establish speaker or live accuracy.

The first unquantized width-three screen completed FLEURS group 00 with all
26 windows/sample counts identical to int8 (`fleurs-firered-aed-beam3-fp32-screen-dev`).
CER was **6.55% (51/779)** versus int8 **6.29% (49/779)** and Turbo **5.26%**.
Only one window's text changed, substituting a different foreign proper name;
deletions and insertions stayed at 15 and 7. This is no accuracy win. Runtime
was 100.83 seconds with consistent clocks, load time 4.39 seconds, and peak
sampled RSS 4.90 GiB, below the new 8 GiB sampled budget. The binary SHA-256 is
`aca42ea1a8543875f488dd75db5577a8ee0433ab32f104e6914a75c526ea265d`.

No other ASR was run concurrently with this FP32 screen. Point-in-time macOS
pressure checks stayed normal (level 1); system swap increased from 2953.56
to 3576.88 MiB during the run, which cannot be attributed exclusively to this
process. An intrusive `vmmap` inspection reported a 4.4 GiB physical footprint
and 326.1 MiB swapped regions; that inspection can affect elapsed time. These
are limited host observations, not a sustained live/concurrent-model memory
qualification.

The subsequent FP32 ASCEND run (`ascend-firered-aed-beam3-fp32-dev`) completed
only the first group: 16.28% CER (63/387), 45.10 seconds, 4.91 GiB sampled RSS.
During the second group, host memory pressure reached warning level 2 and
system swap reached 4418.50 MiB. The run was manually interrupted; the runner
killed its process group and pressure returned to level 1. The partial second
output is not scored, and the one-case summary is not an ASCEND aggregate.
The automatic host-pressure guard above was added after this observation.
FP32 is not adopted on the 16 GiB host; these results do not justify its extra
resource cost. No accuracy conclusion is drawn for the uncompleted selection.

The leveling coverage screen (`vad-level-ali-screen-dev`) raised R8001 planned
speech recall from 84.50% to 94.60%, while non-speech included in windows rose
from 28.10 to 58.21 seconds. The five other development meetings completed in
`vad-level-ali-remainder-dev`: three stayed at essentially 100% recall,
R8009_M8019 improved from 99.26% to 99.81%, and R8009_M8020 stayed at 99.99%.
The four fixed non-speech controls produced no speech windows
(`vad-level-controls-dev`). All fixture durations were retained. These are
coverage checks only; actual transcription is required to measure whether
additional speech outweighs noise hallucinations or changed segmentation.

The leveled width-three candidate then completed all 93 windows of full R8001
with inference network denied (`ali-firered-aed-beam3-level-screen-dev`):

| Pipeline | CER | Substitutions | Deletions | Insertions |
|---|---:|---:|---:|---:|
| Turbo baseline | 63.47% | 1363 | 5390 | 48 |
| AED width three | 50.81% | 547 | 4823 | 74 |
| AED width three, leveled | 43.24% | 644 | 3851 | 138 |

Leveling reduced total errors from 5444 to 4633 (14.90% relative to the same
decoder, 31.88% relative to Turbo), but increased substitutions by 97 and
insertions by 64. It is not a uniformly beneficial correction. Because the
filter precedes both VAD and ASR, coverage, segmentation, and model input all
change; this screen does not isolate which accounts for the gain. All original
audio/reference identities are retained. No reference-dependent cuts or
post-hoc text deletions are used.

System and outer durations agreed at 947.02 seconds for 1573.85 seconds of
audio; sampled peak process-tree RSS was 2.22 GiB. Native window p95 decoding
was 19.64 seconds and maximum 21.85 seconds. A point-in-time macOS pressure
reading was normal, but this is not sustained concurrent-model verification.
The candidate SHA-256 is
`e3abb7d8427dcb580b08aa879ff7d85de110f7830fa2e792989d26674ef80e44`.
All four non-speech controls subsequently returned zero text/insertions under
the same candidate (`nonspeech-firered-beam3-level-dev`), with new FFmpeg
fingerprinting enabled. VAD controls reproduced the same windows under the
updated runner (`vad-level-controls-fingerprint-dev`). These deterministic
controls do not prove robustness to real-room noises. Complete cross-recording
regressions and the <=10% meeting gate remain open; no product default changed.

### Leveling follow-up and resource interruption

At the start of this follow-up, the retained cache contained the earlier meeting
reports but lacked their fixtures, detailed hypotheses, manifests, and beam executables. The
official checksum-pinned AliMeeting archive was downloaded again and all eight
selected fixtures were reconstructed. The R8001 reference hash matches the
earlier report. The beam experiment still needs its ONNX Runtime and sherpa
internal headers restored. Missing detailed hypotheses and manifests limit
independent reinspection of the earlier runs.

A separately rebuilt FireRed AED greedy gap candidate with the same offline
leveling filter was screened on ASCEND development audio. The first recording,
`ascend-spk12-ses1-mixed-dev`, produced 59 errors / 387 characters (15.25%),
against 63 / 387 (16.28%) in the earlier greedy gap report. Audio and reference
SHA-256 values match. The filtered result includes 29 English word errors / 65
reference English words. This single recording does not establish a general
accuracy improvement or support a product default change.

The following recording was interrupted when the macOS memory-pressure guard
observed level 2. A later isolated retry was also interrupted at level 2 during
model loading. The tested process trees had sampled peaks of 1.93 GiB and
1.83 GiB respectively. Partial output was not scored. At the time, an existing
Docker backend process had approximately 5.6 GiB RSS. Other processes and
system memory accounting also affect pressure, so no single cause is established.
The first completed result, run manifests, logs, and interrupted output are in
`.cache/evaluation/ascend-firered-greedy-level-rpath-dev/` and
`.cache/evaluation/ascend-firered-greedy-level-ses2-dev/`. The separately rebuilt
binary SHA-256 is `bc4e3a69fd17893c7a3306c7b86e0a54b63bc8b8c5734960f5fdce34112447d6`.

After restoring the fixtures, the filtered greedy candidate was run on the full
R8007_M8010 development recording. It stopped after 52.16 seconds when memory
pressure reached level 2, with a sampled process-tree peak of 2.20 GiB. No
complete transcript or score was produced. The log and manifest are retained in
`.cache/evaluation/ali-firered-greedy-level-r8007-dev/`. The required paired
meeting comparison remains open.

A later retry started with normal reported system pressure and approximately
1.5 GiB Docker backend RSS. It stopped at 51.34 seconds on pressure level 2,
with a 2.35 GiB sampled process-tree peak. Docker backend RSS at the subsequent
inspection was approximately 6.1 GiB. No score was produced. The retry manifest
and log are retained in `.cache/evaluation/ali-firered-greedy-level-r8007-retry-dev/`.
