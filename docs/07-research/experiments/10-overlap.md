# 重叠定位、弱发言与翻译复核

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Far-field overlap and text errors by minute (2026-12-17)

A diagnostic reused the current full R8001 reference and CLI result without
running a model. It assigned each reference utterance and output segment to a
60-second interval by midpoint, calculated chronological character errors in
each interval with the existing normalization, and measured time with at least
two distinct reference speakers active. The final interval contains no
reference text and is excluded from the following comparison.

| Reference overlap per minute | Intervals | Character errors / reference characters | Deletions |
|---|---:|---:|---:|
| Less than 15 seconds | 12 | 2035 / 4181 (48.67%) | 1484 |
| At least 15 seconds | 14 | 3988 / 6534 (61.03%) | 3168 |

Across the 26 nonempty intervals the unweighted Pearson correlation between
reference overlap seconds and interval CER is 0.704. The 15-second split was
chosen for exploration after viewing the intervals. Reference text has
utterance-level timing, and utterances and output segments can cross interval
boundaries. The sum of per-interval errors is 6023, versus 5812 when scoring the
entire recording, because each interval is aligned independently. This is one
previously used development meeting, with speech density, speaker distance and
other factors uncontrolled. The correlation does not establish that overlap
caused the errors or predict a gain from separation.

An initial stricter attempt required a reference utterance to have no overlap
with any other reference utterance and every intersecting output segment to fit
inside its boundaries. Only nine utterances from one speaker qualified, too few
for a speaker comparison. Both probes and their outputs are retained under
`.cache/evaluation/r8001-speaker-asr-diagnostic/`. The minute-probe script
SHA-256 is `3e02efda75572bff2d0b08ddbc90ae3422bc73b54b30a5b0af801dd9703f15bc`
and its result SHA-256 is
`df9302b535d2ca2d41ad1a776c451649f172d15e0c4658355a0e480927917537`.
The reference SHA-256 is
`0a9e926d680341ac3cb517b59431c29cdc8c672613bcd4ed60d38a218725bdec`
and the CLI result SHA-256 is
`596d97683f8b18519ccb16530b5073fb8654a454da264ea922f25db107f106b6`.
Run the script using `.cache/evaluation/venv/bin/python` from the repository
root. No speech-separation model was found in the inspected project cache or
Whisper model directory. A fresh proxy connection to Hugging Face failed during
TLS handshake, so no separation model was downloaded or evaluated here.

## Attribution coverage and brief competing turns (2026-12-17)

An offline diagnostic partitions the existing full R8001 reference speaker time
at every reference turn, output segment and raw diarization boundary. Reference
overlap contributes one second for each active speaker. Of 2,049.24 reference
speaker-seconds, 849.32 fall inside an output segment marked as overlap without
a speaker label. This includes 683.48 seconds with multiple reference speakers
and 165.83 with one reference speaker. Another 305.70 speaker-seconds have no
output segment, and 79.66 have an unlabeled segment without the overlap flag.
These categories describe timing coverage, not individual DER error causes.
Reference utterance boundaries and output token times are estimates. The raw
diarizer has a labeled turn during 99.0% of reference speaker time without an
output segment, but this does not establish that its label is correct or that
the missing words can be recovered.

A separate segment-level screen assigned a speaker to previously unlabeled
overlap segments when supported turns covered at least 80% of the segment and
all competing or uncertain turns covered at most 5%, 10%, or 20%. It retained
the overlap flag and all text and timestamps. The limits are exploratory.

| Maximum competing coverage | Changed segments | Segment timeline DER | Speaker-text CER including unattributed |
|---|---:|---:|---:|
| Baseline | 0 | 65.82% | 92.50% |
| 5% | 3 | 65.69% | 92.33% |
| 10% | 5 | 65.22% | 91.70% |
| 20% | 15 | 64.83% | 90.96% |

At 20%, missed speaker time decreased from 1309.90 to 1287.42 seconds, while
confusion increased from 20.27 to 22.12 seconds and false alarms from 18.57 to
19.05 seconds. The output is an offline relabeling of already merged segments,
not a replay of token-level assignment or paragraph generation. It uses one
previously examined development meeting and does not establish precision for
individual labels or improvement on other recordings. The small coverage and
increased confusion do not support enabling this rule. Overlapping-speech
recognition and attribution remain open.

Scripts and results are retained in `.cache/evaluation/r8001-attribution-coverage/`.
Run `python3 .cache/evaluation/r8001-attribution-coverage/screen.py` and
`.cache/evaluation/venv/bin/python .cache/evaluation/r8001-attribution-coverage/dominant.py`
from the repository root. The scripts have SHA-256 values
`2940273d72a740e37fb1e0f0575099d035d29c4573efd23fa831702139aca826` and
`8ab5cb098e885058b7e31a4ebfa0a72d98addb252dfd1367efa1b9c80aa47c44`.
The summary files have SHA-256 values
`9429736a833e40c60af86512c622d1c1e6c620eef87d0127996852a6508eb843` and
`808a186f4b2d0f0da77c19032028d86a988f0d298b213d8b80ebefc8415646c3`.
The reference and hypothesis fingerprints match the full meeting baseline above.

## Overlap localization across development meetings (2026-12-17)

To assess whether existing diarization can select regions for separation, a
zero-collar timeline comparison counts an overlap whenever at least two distinct
speaker labels are active. Unknown labels are excluded. The reference uses
AliMeeting utterance boundaries. The R8001 timeline is from the current full
CLI result, including speaker refinement. The other four timelines use the
standalone default diarizer without refinement, with the same segmentation and
embedding models. These are development recordings and the two pipelines are
not directly interchangeable.

| Recording | Duration | Reference overlap | At least three speakers | Precision | Recall |
|---|---:|---:|---:|---:|---:|
| R8001_M8004 | 1573.85 s | 456.34 s | 90.35 s | 82.97% | 71.12% |
| R8007_M8011 | 1861.55 s | 442.78 s | 76.39 s | 80.07% | 79.86% |
| R8009_M8018 | 1654.66 s | 116.30 s | 0 s | 58.35% | 51.84% |
| R8009_M8019 | 1973.93 s | 187.34 s | 0 s | 70.79% | 66.64% |
| R8009_M8020 | 1910.44 s | 125.30 s | 0 s | 77.08% | 58.50% |

The pooled wall-clock counts are 936.58 seconds true positive, 270.98 seconds
false positive and 391.48 seconds false negative, yielding 77.56% precision and
70.52% recall. Restricting predictions to nonnegative confidence or the -2
sentinel gives 78.08% precision and 63.83% recall. Speaker labels need not match
the reference for this binary test, so it does not establish correct identity.
A separate 10 ms sample-grid calculation agrees with every timeline count to
within 0.1 seconds per cell. The four standalone inference runs were network
denied, with normal sampled host pressure and at most 508,411,904 bytes of
sampled process-tree RSS. The 8018 run was repeated and produced the same
timeline hash. R8001 is the earlier complete product run.

The six previously selected short separation clips were compared with these
full-recording predictions. Each of the three overlap clips contained predicted
overlap, and the three single-speaker clips did not. The clips were selected
using reference boundaries and this retrospective observation cannot estimate
continuous trigger behavior. Earlier separation scores include a regression on
one overlap clip and weak-speaker loss. A two-output separator also cannot
fully separate the 166.74 seconds of three-or-more-speaker overlap in the two
high-overlap recordings. No automatic separation rule is adopted.

Input identities, full output timelines, logs, model and binary fingerprints,
and resource samples are in `.cache/evaluation/overlap-gate-8011-dev/`,
`overlap-gate-8018-dev/`, and `overlap-gate-remaining-dev/`. Calculators,
per-recording reports, grid cross-checks and clip analysis are in
`.cache/evaluation/r8001-overlap-detector/`. The five report SHA-256 values in
table order are `37990857ba2579907ab25ebb3c8181a682186e3dee71d9aebe2fb2871a47c571`,
`1111aca737606dd03ad029215280e1a26b6d8f4fd45a7a65bd805fed77cbf2d9`,
`af6fe92ed6b28ea0a73abc909871c3678a7f67d19142946181e26fcf8f1e2003`,
`7efcbca540c9c7946963f8908aabe80e678da020f870b710c7e68ce9f9f7b93f`, and
`00a0ac60e880aba0120ee33390acf03ce8b8496a1e9bb907aae69d154a5434c2`.
Clip analysis SHA-256 is `af9b8b66591705c33ba999830345532821f5e3b95fab3c50e9f99b47699a42c8`.

## MossFormer2 two-speaker separation smoke test (2026-12-17)

ModelScope's MossFormer2 checkpoint describes an 8 kHz mono input and two
separated outputs. Its model card states Apache-2.0 and describes training on
mixed clean, noisy and reverberant speech. The card's published benchmark table
describes models trained on the respective datasets, not this checkpoint's own
test result. The two-output constraint and 8 kHz bandwidth require evaluation
against real meetings before integration. [Model card](https://modelscope.cn/models/damo/speech_mossformer2_separation_temporal_8k)

The pinned model revision `294484d0afe48027764a1f59740cf6e68d8f89de` was
downloaded through the local proxy. The 223,483,621-byte checkpoint SHA-256 is
`4f238ff0ae1409eff9f6caf76502576976bd45188cd73eba19124688bc442b19`, matching
the repository file listing. In an isolated Python 3.12 environment with
ModelScope 1.30.0 and PyTorch 2.9.1, the upstream model class loaded all weights
strictly. A local driver uses the upstream pipeline's per-output peak scaling,
with a zero-peak guard. Network-denied CPU inference returned two finite,
length-preserving signals for the official 2.55-second example and for a real
6.5-second R8001 excerpt. The latter took 10.34 seconds including model creation
and loading, with four CPU threads. This single observation is not a throughput
benchmark or a real-time measurement.

The exploratory 44.5–51.0 second excerpt contains two complete reference
utterances with overlapping speech. The same CLI and Whisper model transcribed
the 8 kHz mixture and each separated stream with Chinese selected and speakers
disabled. Using the existing permutation-invariant speaker-text CER, the one
mixture stream produced 22 errors in 37 reference characters and the two
separated streams produced 17 in 37. The permutation mapped each separated
stream to a different reference speaker. Both separated outputs contain errors,
including substitutions and deletions. The mixture was treated as one labeled
stream for this diagnostic, and the separated streams were assigned by the
scorer using the reference. That assignment is unavailable to a product.
This selected six-second excerpt does not measure general meeting quality,
speaker continuity between windows, more-than-two-speaker overlap, silent or
single-speaker behavior, or the additional cost of two ASR passes. No default
or product adapter was changed.

The model, isolated environment, input, outputs, logs, driver and scoring script
are retained under `.cache/evaluation/mossformer2-modelscope/` and
`.cache/evaluation/mossformer2-venv/`. Driver SHA-256 is
`eb206cc2e613e2f0a9c6c35b89199544968045bfb60249911770d7138568fcc4`, score
script SHA-256 is `895adb4778531c850c01fdce8402ff5d3cecfc0221fa2285975d1c792fc7e737`,
and score SHA-256 is `23bcd8ad359eaeb71a9e93b5c44e8b6c4908c3408c7b9793b08f4cfc4bec81bf`.
The excerpt SHA-256 is `f2e76ebd4323b289bb0dab880d0fdbd378a86001f52a4f65985e18f64e0a020e`.
Further development screening needs fixed, diverse overlapping and
single-speaker samples and a reference-independent stream assignment.

## Fixed short meeting separation screen (2026-12-17)

A follow-up froze six development excerpts before inference, using three
two-speaker overlapping groups and three single-speaker groups from five
AliMeeting recordings. Groups were selected in recording order from complete
manual utterances separated from adjacent groups by at least 0.3 seconds, with
0.2 seconds of context at each end. The overlap cases contain two reference
speakers and at least 0.4 seconds of overlapping utterance time. Clips range
from 3.52 to 6.52 seconds. Reference boundaries are utterance-level and the
selection is conditioned on those boundaries, so these are controlled
development excerpts rather than a continuous meeting pipeline.

Each 8 kHz mixture was transcribed once and separated into two independently
peak-normalized signals, each transcribed by the same CLI and model as the
preceding smoke test. All inference ran with network denied. The existing
speaker-permutation CER assigns the mixture to one stream and optimally matches
the separated streams against the reference. It counts the extra stream's
words as insertions. The matching uses the reference and does not solve
speaker identity across windows.

| Group | Mixture errors / characters | Two separated streams |
|---|---:|---:|
| Three overlap clips | 50 / 95 (52.63%) | 29 / 95 (30.53%) |
| Three single-speaker clips | 19 / 56 (33.93%) | 45 / 56 (80.36%) |

The three overlap cases changed from 27 to 13, 2 to 4, and 21 to 12 errors.
The single-speaker cases changed from 12 to 17, 3 to 12, and 4 to 16 errors.
The weak second output generated additional text, including a repeated phrase.
Separation process times, including model startup, ranged from 7.55 to
17.82 seconds per clip. Each run was sequential and no process-tree memory
sampling was collected, so these timings do not establish a latency or resource
gate.

An exploratory post-hoc filter kept outputs whose raw peak was at least 10% of
the larger peak, before the pipeline's per-stream normalization. It retained
both outputs on all three overlap clips and dropped one on each single-speaker
clip. The single-speaker total then became 18 / 56 errors. The threshold was
chosen after inspecting these six cases. A quiet or distant second speaker could
also have a small peak, so this screen does not establish a safe filter or
justify enabling separation. The observations support testing a larger fixed
set with weak overlapping speakers, sound controls, independent speaker linking,
and resource measurements.

The manifest, audio, model outputs, per-process logs, timings and scripts are
retained under `.cache/evaluation/mossformer2-fixed-screen/`. Manifest SHA-256
is `3ba150af2d221b2d84d83f80dc6afc7c3a78fa624398788da37395b3c8ee8850`,
runner SHA-256 is `f05e3f637bca93f9067998ccd729c825df8c8d9b2c961f66e1825a44a8f85159`,
scorer SHA-256 is `295ee9a7f250ee16ac1a8a9cd71e90e2ea2f40626c2ee0db1f782e0bbfbc2bda`,
score SHA-256 is `5ee754d3038e1e21b0c55762227c9955792f804522425ab71ff313da216963ce`,
and the peak-filter script and result hashes are
`22bb21e8d1fad276f6b8a98938ad1af857993962b2816131fa5b7b43eb4e0858` and
`28c9679eb50c1e4ca9824747e8c351d8d3383f64251e25aebbe968744d91ac1c`.

## Weak-speaker mixture probe (2026-12-17)

Two single-speaker development excerpts from the preceding screen were
RMS-normalized over each complete clip, aligned at their starts, and summed.
The second source was set to 0, -10, and -20 dB relative to the first. This is
a synthetic mixture of different meetings, with no simulation of room acoustics.
The same 8 kHz separation and CLI transcription ran offline. The table uses
reference-permuted speaker-text CER and the earlier post-hoc 10% peak filter.

| Relative source level | Raw output peaks | Mixture errors | Both outputs | Peak-filtered outputs |
|---|---|---:|---:|---:|
| 0 dB | 20.71 / 14.06 | 21 / 39 | 16 / 39 | 16 / 39 |
| -10 dB | 4.93 / 20.88 | 19 / 39 | 20 / 39 | 20 / 39 |
| -20 dB | 1.37 / 20.73 | 18 / 39 | 19 / 39 | 20 / 39 |

At -20 dB the peak filter discarded the weaker output. That output's recognized
text also contained an unrelated phrase, so this experiment does not establish
that separation recovered the quiet speaker. At -10 dB both tracks survived,
but their combined score was worse than the mixture. The short source material,
reference-based assignment, synthetic mix and unmeasured memory limit the
conclusion. This counterexample rules out relying on the observed six-clip peak
threshold as a sufficient criterion for retaining speech.

The scripts, source fingerprints, constructed mixtures, model outputs, logs and
scores are retained in `.cache/evaluation/mossformer2-weak-mix/`. Runner,
manifest, scorer and score SHA-256 values respectively are
`319da00c4571e1984e9f77fa82308f0afe419c46151b0492328f11a0faba5354`,
`25c6d278bc843547cdee4a1bb5c83a588676d2c33a2cec3a1e00229875835aca`,
`59db39a845fb8121e0f52f0937c41b14be581ca775b5cde370ec8917b3feb9f1`, and
`fff981a1024ae5db3c3188271cd50cb39a55e9046547a43a9fd3fc54857df1a2`.

## Language context across long pauses (2026-12-17)

An experimental file transcriber cleared its previous confident language when a gap
between planned windows exceeded five seconds, using the existing boundary for
clearing text history. At exactly five seconds and across continuous windows,
previous language remains available to the decoder. This threshold is a design
choice inherited from text-history handling, not an empirically optimized
language-switch threshold. The decoder still decides language from each window.
A controlled decoder test reproduced the prior carryover across a nine-second
gap and verifies reset, the five-second boundary, and continuous-window
continuity. The previous implementation failed the reset test.

A network-denied paired CLI replay used Whisper large-v3-turbo Q8 with Metal,
no speakers, and the same constructed 58.472-second audio for both versions.
It joins a 13.3-second ASCEND mixed-language development excerpt and a
3.936-second CoVoST English development recording, repeating both with
8-second silent gaps. Both runs produced byte-identical JSON and identified the
recording as mixed. This sample did not expose a changed language decision. It
cannot establish a recognition gain or rule out regressions after long pauses
in a single-language conversation. The model outputs themselves contain errors.
Observed elapsed times were 16.49 and 7.77 seconds in sequential runs, with
sampled process-tree RSS peaks of 1,040,154,624 and 1,066,483,712 bytes and
normal macOS pressure. These are not a controlled performance comparison.

The script, both CLI outputs, logs, resource measurements and constructed audio
are retained under `.cache/evaluation/language-gap-regression/`. The audio
SHA-256 is `8f30883e475346f24da432bb301b49e793f17f60f49b13bf0cc817054741a2fa`,
the script SHA-256 is
`d57d31c022b4013efa2e889b45dd5d95efd72f6b18d5ae7d05742dad15ae9324`,
and each output SHA-256 is
`b3fd217e12e3bf8fc74c6c6cfb52e46e45da99ea4fd5a5a5865517ea9d2127e8`.
The baseline and experimental executable SHA-256 values are
`a8d8af37438a643184251e567bea61b4ab14e734e5469d7667d3ba78fe657461` and
`45fdf739528f36d1b8d35ea1b81c4e1b2f53a083686aec32cbf44245005a8497`.

## Expanded language context screen (2026-12-17)

A second network-denied paired replay compared the original language-context
policy with the five-second reset experiment. Ten English CoVoST development
recordings were each preceded by the same 7.1-second ASCEND Chinese excerpt and
followed by a repeat of that English recording. Every excerpt was separated by
eight seconds of silence. The resulting 427.512-second audio contains ten
Chinese-to-English transitions and ten repeated-English transitions. This is a
constructed development screen, not a natural conversation.

Both complete JSON outputs are byte-identical. Assigning output segments to
input excerpts by midpoint, the first English appearances had 22 word errors
in 111 reference words, and the repeated appearances had 20 in 111, under both
policies. No English result was empty or crossed its input interval. Thirteen
Chinese output segments crossed an excerpt boundary in each run, so the
per-excerpt Chinese comparison is approximate. No output segment midpoint fell
in the inserted silence. The differing first and repeated English error counts
reflect changes in recognition context or execution, not a comparison of the
two policies.

These two screens provide no observed recognition gain from the proposed
reset. They do not show how often a previous confident language was available,
or whether the rule would help or harm weak language evidence in other audio.
The five-second language boundary was borrowed from the text-history boundary
without independent validation. The experiment has therefore been removed from
the default implementation while its research and tests in the earlier commit
remain available in Git. After restoration, all 16 CTest entries passed and the
rebuilt executable SHA-256 matched the original baseline byte for byte.

Before and experimental inference took 47.00 and 46.92 seconds, with sampled
process-tree RSS peaks of 1,237,745,664 and 1,251,065,856 bytes and normal
macOS pressure. The sequential runs are not a controlled performance study.
The scripts, manifest, replay, outputs, scores, logs and resource measurements
are retained in `.cache/evaluation/language-gap-expanded/`. The replay SHA-256
is `74d0a51c53e96f45431df4685837e335b16fdfe9c56f0fe21d653094e1c3a1d4`,
the manifest SHA-256 is
`24d0e48d30209aed506336dd9b84788c30d1369c75f725bfe4165a55ef3f9e6b`,
the scoring script SHA-256 is
`858fadf9fe1adf3b245efb35f63cd0cd279a6f3b11a5effd1b73e861ff28f4c7`,
and each CLI output SHA-256 is
`e4b6f30ccb6096cdd09bdcce24ab1f309c318680661b316bf65289ba8e0f3c9f`.

## Restart window policy on ASCEND under host memory pressure (2026-12-17)

The greedy FireRed AED restart-window candidate was selected for a paired screen
on the four `ascend-spk12` development recordings. The candidate uses the same
model and decoding profile as the earlier greedy gap experiment. The planned
comparison tests whether the long-pause window improvement observed on FLEURS
also transfers to mixed Mandarin and English speech. It is a development screen,
not an acceptance run.

The first launch failed before inference because the freshly built binary had
no runtime search path for `libsherpa-onnx-c-api.dylib`. Adding the local library
path to the binary allowed a network-denied run to start. During the first
recording, after the first of three windows, the resource guard stopped the
process at macOS memory pressure level 2. The sampled process-tree peak was
1,860,550,656 bytes and elapsed time was 14.37 seconds. No complete transcript
or accuracy score was produced. The partially written JSON is not a result.
The screen provides no evidence for or against the window policy on ASCEND.

The failed startup and interrupted run are retained respectively in
`.cache/evaluation/ascend-firered-restart-spk12-screen-20261217/` and
`.cache/evaluation/ascend-firered-restart-spk12-rpath-screen-20261217/`.
The corrected binary SHA-256 is
`e3346f6b071e1fc4f24e6e6216707aa33f18deab724ee83d20e6ccbc1df01280`,
the interrupted log SHA-256 is
`b6c984d322847317444cf157125fe2f30042c3d3b43b52088cfca76733f88400`,
and the manifest SHA-256 is
`ec351f36a775e111c2887400725747cbdd0a8904027dba60134335574df40ae4`.
The evaluation must be repeated with sufficient host memory before comparing
complete transcripts. The existing memory guard remains enabled.

## Explicit RMB and mixed-currency translation screen (2026-12-17)

A network-denied OPUS-MT Chinese-to-English screen used 20 constructed short
sentences, all explicitly mentioning RMB. Seven contain only RMB and thirteen
also mention another currency, a conversion, or a currency symbol. The fixed
sentences are in the retained probe. The model used the existing local zh-en
weights, four CPU threads and a 128-token generation limit. All 20 outputs ended
with EOS. The run took 9.12 seconds including model loading and peaked at
776,667,136 bytes of sampled process-tree RSS, with memory pressure level 1.
These sentences are constructed development probes, not a representative
meeting set or an end-to-end latency measurement.

The seven RMB-only examples retained the RMB identity in their translations.
Two mixed-currency examples exposed attribution errors. “人民币预算五百元，另付
二十澳元” became “The yuan budget is $500 and an additional $20.” “人民币价格
一百元，美元价格十五元” became “The RMB is worth 100 yuan and the dollar is
worth 15 yuan.” Other mixed-currency sentences legitimately produced dollar
terms or symbols, including an RMB amount followed by a USD freight charge,
and a conversion to Canadian dollars. A rule that merely flags a dollar symbol
whenever the source mentions RMB would therefore reject valid translations.
Matching currency words globally also cannot establish which amount they qualify.
No automatic currency rule was enabled. Evaluating a candidate requires
amount-to-currency association and diverse manually reviewed examples, including
multi-currency statements and conversion contexts.

The sentences, exact outputs, probe and resource record are retained in
`.cache/evaluation/opus-explicit-currency-screen-20261217/`. Probe SHA-256 is
`76c03f0c78cca90e8aec29f5b7ed5539b649cbd3ddd3dd3842fa8cd1812bd800`,
runner SHA-256 is
`e0fde900281c1786c8466e2cb404486ef5e1f719bf4026a8cf2c150af27d8b5e`, and
results SHA-256 is
`cca00dd014d836fd011632a5e59748a1ac0c3af9a33b329d920aafc6dc00dd83`.
The model weights SHA-256 is
`9d8ceb91d103ef89400c9d9d62328b4858743cf8924878aee3b8afc594242ce0`.
The earlier budget source said “元”; its reference specified yuan. That example
alone does not establish that the source explicitly said RMB.

## Translation pipe interrupt drain (2026-12-17)

The documented live CLI pipeline places the recognizer and translation process
in the terminal's foreground process group. Previously, Ctrl-C also raised
`KeyboardInterrupt` in the translation process, so it could exit before the
recognizer sent its final source and `run_end`. A process-level regression first
reproduced that exit with a controlled worker. The translation command now
ignores SIGINT when its input is non-interactive and drains pending work when `run_end`
or EOF arrives. Interactive terminal input retains normal Ctrl-C handling.
SIGTERM still stops the command and its model worker.

The regression sends SIGINT to the entire translation process group, then sends
a final source and `run_end`. It verifies the source, final translation and end
event in order. A pseudo-terminal regression checks interactive Ctrl-C. All 30
translation tests passed, including the existing SIGTERM worker cleanup test.

A separate network-denied probe used the real local OPUS English-to-Chinese
model and sent SIGINT to the translation process and model worker group. After
one warm-up translation, a second source and `run_end` were sent. Both final
translations and the end event were emitted in order, and the process exited 0.
The second translation took 0.150 seconds from source receipt. Process-tree peak
RSS was 703,889,408 bytes and sampled host pressure remained level 1. The probe
uses text events as a stand-in for the upstream recognizer and does not measure
microphone capture or end-to-end speech latency. Its first cold-start attempt
expired the first request after 2.55 seconds, before the signal test could run.
The successful attempt waited five seconds before submitting the first source.
The cold-start log is retained alongside the successful probe.

Artifacts are in `.cache/evaluation/translation-sigint-drain-real-20261217/`.
The probe SHA-256 is
`ccc04fe7d5f52c07f2b7aa23930c67b78b101787a88fd1f5bd0eef9bc0eb8ec1`,
the successful log SHA-256 is
`e8d444db219ba8b0b63a7c6ed5f3db0a53bb4c85582bf8dced2aef9cd22635ea`,
and the translation script SHA-256 is
`4e143b970142c561fea714cfd98a82125f718641a4dae7f256b4d617f167f80b`.

## Real-audio translation pipeline interrupt replay (2026-12-17)

The Ctrl-C drain change was followed by a network-denied pipeline replay using
an actual 3.936-second CoVoST 2 development clip, the current CLI build with a
file-fed capture substitute, the local bilingual streaming ASR and Whisper
review models, and the local OPUS English-to-Chinese translator. The test
started both CLI and translator in the same process group. After observing a
provisional source event, it sent SIGINT to the whole group. Both processes
exited 0, the final source and a final translation with the same source revision
were emitted, and the last event reported `run_end.status=completed`.

The capture substitute continued feeding the rest of the fixed clip after the
signal and then requested stop itself. This checks signal delivery and pipeline
publication with real models and audio, but it does not demonstrate that real
microphone capture stops immediately on Ctrl-C. The final source was “SHE GAVE
THEM EACH A HALF TO MAKE THEM WORK TOGETHER”. The translation added “时间”,
which is unsupported by the source. The final translation reused the earlier
candidate, so its recorded near-zero latency is cache reuse and is not
speech-to-translation latency. The reviewer hit its deadline and retained the
streaming source. The run took 7.66 seconds including loading and paced audio,
with sampled process-tree peak RSS of 1,880,801,280 bytes and peak host memory
pressure level 1. This single development replay does not establish the
60-minute quality or latency targets.

The first candidate build lacked a runtime library search path and exited
before inference. The corrected binary and both logs are retained under
`.cache/evaluation/live-translation-group-sigint-20261217/`, along with the
probe, outputs and resource record. Probe SHA-256 is
`1a962c766a917da332cbeb096f5f632f2c17e263f93b0cadc1154f4f0919e4c7`,
capture substitute SHA-256 is
`ad4bb66e0bd8479483aafee4c26f24ee96cbc4447bf782a2fd13433d780e4837`,
binary SHA-256 is
`de743b8a0f11d470061574717b071fb25c35b847066c6d278a7e7960abbc9248`,
and JSONL SHA-256 is
`451e4c671ae9f0cefcb6ff50c51d8ec4fb4cf4509a7716ce1238d7c0b3316a10`.

## Back-translation screen on streaming ASR output (2026-12-17)

A network-denied development probe fed saved OPUS English-to-Chinese output
from 30 CoVoST clips through the local OPUS Chinese-to-English model. The input
contained 32 ASR utterances. Two with empty source and one rejected by the
existing repetition check were excluded, leaving 29. The model generated an EOS
for all 29. Four CPU threads were used. This is a diagnostic comparison against
ASR output, which itself contains recognition errors, rather than a measurement
against an independently annotated translation reference.

The added “时间” in row 681 survived back-translation as “time”. However, the
word alignment counted this example as three substitutions and two deletions,
with no insertion. In row 7549, “REFUSED TO GO ANY FURTHER” became “Give up any
further”, yielding three word differences despite a substantially similar meaning.
Row 5969 changed “injured” to “killed” in the Chinese output and retained that
change on back-translation. Row 4396 changed Lumberton to London, while row
2228 changed “using” to “share”. These examples show both consequential errors
and paraphrases in the differences. A lexical threshold cannot establish whether
the Chinese translation introduced a particular semantic error, and the
reverse model can itself change meaning. No automatic rejection rule was added.
A useful detector needs independently annotated source and translation pairs,
including paraphrases and names, with measured false positives and misses.

The 29 individual reverse generations, including tokenization and decoding,
took a median 0.264 seconds and a range of 0.110–0.398 seconds after model
loading. The process took 10.59 seconds including startup, with sampled peak
process-tree RSS 773,816,320 bytes and host memory pressure level 1. These
measurements exclude concurrent ASR and forward translation, and cannot establish
end-to-end live latency or memory use. The first run failed before inference
because the translation environment lacked `jiwer`. Word comparison was then
performed separately in the evaluation environment.

Inputs, probe, first failure log, complete outputs and resource record are in
`.cache/evaluation/opus-backtranslation-asr-screen-20261217/`. Probe SHA-256 is
`9ae4336ac91f9655f6eff2b2ea56e3c6014bbce4f358c83646914fb68e71ba8c`, runner
SHA-256 is `85d1f2f0cb1f37c74466c21411f630b3a5d012b04d28cfaa6e4e5015fa9bfca5`,
output SHA-256 is `656a97ab7f1816f04defeae6689da7f99c9f916fe4aecd06f06ab7413bad6e14`,
and input SHA-256 is `08140b8be423534059cfe1696feadc8d8875631fbb5469b14d99c2300bdb4546`.
The reverse model weights SHA-256 is
`9d8ceb91d103ef89400c9d9d62328b4858743cf8924878aee3b8afc594242ce0`.
