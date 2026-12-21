# 编码复用、重试与性能对照

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Apple Silicon speaker analysis threads (2026-12-17)

On M2 Pro, 16 GB and macOS 15.4.1, a network-denied probe exercised the native
Pyannote segmentation and ERes2Net embedding adapter and existing speaker
refinement. The reference was AliMeeting `R8001_M8004_MS801-full-dev`, with a
180 s prefix for screening and the full 26 min 13.85 s recording for the pair.
The model files, clustering parameters, and refinement threads were fixed.

| Input and requested backend | Segmentation and embedding | Speaker analysis | Raw and refined DER |
| --- | --- | ---: | ---: |
| 180 s, CPU before and after screen | 2 + 2 threads | 8.81 and 8.86 s | 63.29% |
| 180 s, CPU | 4 + 4 threads | 5.92 s | 63.29% |
| 180 s, CPU | 1 + 2 threads | 9.37 s | 63.29% |
| 180 s, CoreML segmentation request | 2 + 2 threads | 9.02 s | 63.29% |
| 180 s, CoreML embedding request | 2 + 2 threads | Stopped at 1,300,398,080 B RSS | — |
| 26 min, CPU | 2 + 2 threads | 73.20 s | 35.20% |
| 26 min, CPU | 4 + 4 threads | 52.92 s | 35.20% |

The full 4-thread pair processed 461 turns with identical start times, end
times and speaker IDs. The largest raw confidence difference was 1.57e-7.
Sampled tree RSS was 423,854,080 B with two threads and 456,491,008 B with four.
Including preparation and refinement, the probe wall time fell from 76.39 to
56.52 s. CoreML node assignment was not inspected. The CoreML request with
the embedding model exceeded the probe's 1,200 MiB cap.

The native adapter now uses four threads for both stages on arm64 macOS. Full
audio SHA-256 is `7312be8c5c34e2cfc5b53812010449023a8c5648565e1908080d481216710c9e`
and reference SHA-256 is `0a9e926d680341ac3cb517b59431c29cdc8c672613bcd4ed60d38a218725bdec`.
Probes and logs are under `.cache/evaluation/native-acceleration-20261217/`.

## Encoder-only Flash Attention paired Q5 screen (2026-12-17)

The earlier initialization screen's encoder-only change was applied to the
pinned Whisper source in a local test build. Both native CLI builds used
Whisper Turbo Q5, Pyannote and ERes2Net with two CPU threads per model, and
acoustic DTW timing. The offline file task ran with observed memory pressure
level 1. The AliMeeting reference included all annotated words or utterances
ending within the 180 s prefix.

| Input | Baseline / encoder Flash wall time | Baseline / encoder Flash CER |
| --- | ---: | ---: |
| ASCEND mixed, 75.48 s | 16.86 / 14.28 s | 146/419 (34.84%) / 142/419 (33.89%) |
| AliMeeting prefix, 180 s | 41.27 / 35.86 s | 375/925 (40.54%) / 356/925 (38.49%) |

The logged encoder compute allocation was 216.15 MB in baseline and 67.31 MB
in the experiment. Sampled tree RSS moved from 954.4 to 1,084.0 MB on ASCEND
and from 1,124.1 to 1,112.8 MB on AliMeeting. ASCEND delivered paragraph DER
moved from 21.153% to 21.186%. Decoder text and timing differed, so this is a
candidate for broader paired quality and timing verification. It is currently
an evaluation build. The build patch, transcripts, and scores are under
`.cache/evaluation/native-acceleration-20261217/`.

## Reusing Whisper's language-detection encoding (2026-12-17)

During automatic language selection, Whisper computes the log-Mel features,
encodes the first window and decodes the language token. The adapter then calls
the full transcription API, which normally computes those features again and
encodes at the same offset. The isolated prototype reuses the current features
and cross-attention cache for that first window. It still passes PCM to the
full decoder for token timing, checks cancellation, and encodes subsequent
offsets through the ordinary path. Explicit language selection continues to
use the existing full call. Both builds used the same pinned Whisper source,
Turbo Q5 weights, four-thread speaker models and DTW settings.

| Offline file task | Baseline | Reuse | Delivered JSON |
| --- | ---: | ---: | --- |
| ASCEND mixed, 75.48 s | 16.87 s | 11.70 s | Byte-identical |
| AliMeeting prefix, 180 s | 40.51 s | 38.45 s | Byte-identical |

Observed pressure levels were 1 and 2 for the ASCEND baseline, and 2 for the
ASCEND candidate and both AliMeeting runs. The observed time reductions were
31% and 5%. These are single pairs, and the ASCEND baseline and candidate ran
under different observed pressure. The result proves exact JSON parity on these
two inputs. Broader paired verification, repeated timing and stale-cache and
cancellation checks are needed for product integration. This experiment
reuses only the encode done for language detection. The completed hour-long
baseline incurred 98 retries in total, comprising 69 immediate retries and 29
deferred review windows.

The build script, source diffs, timings and both pairs of transcripts are in
`.cache/evaluation/whisper-reuse-encoder-20261217/`.

Six additional network-denied file tasks compared the same binaries. The run
order alternated by input. The new set includes near-field English, mixed
speech, a held-out ASCEND recording and a Mandarin prefix with explicit
language selection.

| Input and language request | Baseline | Reuse |
| --- | ---: | ---: |
| English CoVoST 2 clip 681, auto | 3.20 s | 2.02 s |
| English CoVoST 2 clip 563, explicit English | 1.50 s | 2.05 s |
| ASCEND spk12 session 1, auto | 13.58 s | 10.26 s |
| ASCEND spk20 session 1, auto | 14.73 s | 10.58 s |
| ASCEND spk17 session 1, auto | 18.52 s | 14.06 s |
| AliMeeting prefix, explicit Mandarin | 36.26 s | 32.00 s |

All eight pairs, including the initial screen, delivered byte-identical JSON.
The explicit-language paths do not reuse the encoding. Their timing spread
shows the variation of single-run comparisons on this host. The three added
ASCEND auto-language pairs observed pressure level 2 throughout.

An additional real-model probe reused one Whisper context and one PCM buffer
for mixed and English recordings. It interleaved automatic and explicit
language selection with three cancellations, at the checkpoints after
Mel computation, after language detection, and at the first encoder handoff.
All cancellations propagated. Recorded text, language, confidence and token
timings agreed exactly after cancellation and buffer replacement. Both probe
outputs have SHA-256 `c31f2d30ffc49a00b01ef24c7eae4345a03a1dda0dfcd232f8f0b90f76a5c80a`.
The runner and logs are `pair-expanded.py`, `context-probe.cpp`,
`context-baseline.txt` and `context-reuse.txt` in the same experiment directory.

The Apple Silicon build now applies the tested patch to a private CMake copy
of the pinned Whisper translation unit. The production CLI and desktop helper
linked successfully. A network-denied CoVoST 2 file task produced the same
JSON as the baseline with automatic language selection. The integration tests
cover automatic dispatch, explicit-language dispatch, and cancellation or
failure during language preparation. [Build patch](../../../tools/cmake/whisper-reuse-language-encoder.patch)

## Reusing Whisper encoding for immediate retries (2026-12-17)

The prototype requests the encoded window only for an immediate retry of a
successful first decode of the same file PCM. If the decoder advanced to
another internal seek offset, the retry computes fresh features and encoding.
Deferred reviews and retries after failed first decodes use the full path.
This adds to the existing language detection reuse. All runs used the same
Turbo Q5 weights, four-thread speaker analysis, and DTW settings.

| Offline file task | Language encoder reuse | Immediate retry reuse | Reused retries |
| --- | ---: | ---: | ---: |
| ASCEND spk12 session 1, auto | 11.27 s | 9.59 s | 1 |
| ASCEND spk20 session 1, auto | 10.51 s | 10.43 s | 0 |
| ASCEND spk17 session 1, auto | 13.90 s | 12.71 s | 1 |
| AliMeeting prefix, auto | 33.06 s | 30.38 s | 1 |
| AliMeeting prefix, explicit Mandarin | 34.83 s | 30.43 s | 1 |

All five pairs delivered byte-identical JSON. The host remained at memory
pressure level 2 at the recorded checks. Each pair ran once. The four tests
with a reuse opportunity were 8% to 15% faster. A direct decoder probe forced
retries of a 3.936 s English clip and a 75.48 s mixed clip. It observed the
reuse path on the short clip and a fresh encode after the longer clip moved
past offset zero. Both probe outputs were byte-identical with SHA-256
`6b11ada7b2b4e511abad6c37929297391aae991c14e6d55f4461495818ec879c`.

The Apple Silicon file decoder now uses this path for an immediate retry of
the same window. A failed initial decode, deferred review, and live decode
retain their existing dispatch. A normal CLI build reproduced the ASCEND
spk12 session 1 baseline byte for byte with external networking disabled.
The source diffs, raw outputs and reproduction scripts are under
`.cache/evaluation/whisper-reuse-retry-20261217/`.

## File retry policy timing and quality screen (2026-12-17)

The network-denied file replay compared the current five-beam policy, a
three-beam candidate, and a five-beam candidate that skipped deferred review.
All builds used the same Turbo Q5 model, four-thread speaker analysis, and
both existing encoder reuse paths. The three ASCEND development recordings
were spk12 session 1, spk20 session 1, and spk7 session 1. Run order rotated
between recordings. The probes logged cumulative time inside retries and
the duration of the deferred review phase.

| Policy | Combined wall time | Inside retry calls | Deferred review phase | Paragraph CER | English WER |
| --- | ---: | ---: | ---: | ---: | ---: |
| Existing five beams | 32.37 s | 5.74 s | 4.61 s | 353/1,072 | 82/168 |
| Three beams | 28.43 s | 5.20 s | 4.25 s | 353/1,072 | 82/168 |
| Five beams without deferred review | 27.72 s | 1.13 s | 0.00 s | 353/1,072 | 82/168 |

Each variant delivered identical paragraphs and paragraph DER for each input.
The three baseline runs accepted zero retries, so this screen covers unchanged
output under rejected retries. The previous 60-minute replay accepted 3 of 69
immediate retries and 2 of 29 deferred reviews. Baseline artifacts for ASCEND
spk17 session 1 and the AliMeeting prefix each contained one accepted deferred
edit. Their review windows cross annotated utterance boundaries and the per-edit
scorer returned `unscored_boundary`. The current defaults are retained pending
a whole-recording comparison that includes accepted edits. Observed memory
pressure ranged from 1 to 2, and each combination ran once.

The build, paired runner, accepted-edit audit and raw results are under
`.cache/evaluation/retry-policy-20261217/`.

#### Full-hour timing breakdown

The instrumented build retained the existing five-beam policy and processed
the same 60-minute ASCEND concatenation offline. It delivered the same JSON
byte for byte as the previous 525.88 s replay. The new wall-clock observation
was 503.29 s with memory pressure at levels 1 and 2. The difference between
the two runs reflects run-to-run variation under the same decoding policy.

| Stage | Wall time |
| --- | ---: |
| Preparation and other overhead outside the two passes | 142.99 s |
| First pass, excluding immediate retry calls | 273.19 s |
| 69 immediate retry calls | 38.21 s |
| Deferred review phase, including 29 retry calls | 48.90 s |
| Submit to complete draft | 503.29 s |

The first row is the difference between total wall time and the two timed
passes. It includes FFmpeg, VAD, speaker analysis, model loading, output and
task overhead. Silero reported 8.18 and 16.41 s for the two VAD passes.
The measured time inside all retry calls was 87.04 s. Subtracting that from
this run leaves 416.25 s, 56.25 s above the six-minute target. The next work
needs to reduce first-pass decoding or preparation time as well as retry cost.

The candidate SHA-256 is `5d8517e14bac88e90bcd807416084c9718cb63249b7e06d1ff8c718386249180`.
The transcript SHA-256 is `ae091c40a02c63f72978e45fe5dfb38af4439145bf03e211c99779e54a6475c0`.
See `replay-hour.py`, `speaker.log`, `speaker-summary.json` and
`speaker-result.json` in the experiment directory.

#### Follow-up with accepted reviews

The same three binaries replayed spk17 session 1, spk7 session 2 and spk20
session 2 offline. Each variant ran once per recording with memory pressure
level 2. The figures below combine both screens across six recordings.
The acceptance-tagged spk17 recording was used for this diagnostic, so this
comparison cannot serve as independent release evidence.

| Policy | Combined wall time | Inside retry calls | Paragraph CER | English WER |
| --- | ---: | ---: | ---: | ---: |
| Existing five beams | 68.69 s | 15.80 s | 727/2,075 | 174/294 |
| Three beams | 60.53 s | 13.47 s | 709/2,075 | 166/294 |
| Five beams without deferred review | 56.55 s | 1.73 s | 724/2,075 | 173/294 |

On spk17 session 1 the existing accepted edit crossed annotation boundaries.
At whole-recording level both candidates reduced paragraph character errors
from 123 to 120 and English word errors from 30 to 29. On spk7 session 2,
three beams accepted a review that reduced errors in its scored interval from
47 to 33. Whole-recording character errors went from 174 to 159, English word
errors from 52 to 45 and paragraph DER from 16.85% to 16.20%. Skipping deferred
review matched the five-beam baseline on that recording. The three configurations
scored identically on spk20 session 2. The next three-beam comparison needs
multiple annotated meetings and longer inputs before a default change.

#### Whisper temperature fallback step

Three ASCEND development recordings from the initial screen were replayed
offline with a 0.2 step, a 0.4 step and temperature increases disabled. All
used five-beam retry and the current encoder reuse. The order was rotated
and each combination ran once with observed memory pressure level 2.

| Temperature step | Combined wall time | First pass | Inside retry calls |
| --- | ---: | ---: | ---: |
| Existing 0.2 | 29.19 s | 15.45 s | 5.66 s |
| 0.4 | 30.01 s | 15.44 s | 5.77 s |
| No increase | 29.52 s | 15.07 s | 5.66 s |

Paragraphs and accepted corrections matched the baseline per recording.
Paragraph CER was 353/1,072 and English WER was 82/168 for each policy.
These results leave the 0.2 default in place. The experiment directory
contains `paired-followup.py`, `build-temperature.py`, `temperature.py`,
and the results and logs named by recording and policy.

## Encoder Flash Attention with both reuse paths (2026-12-17)

Seven ASCEND development recordings were replayed through the file-task CLI
with networking denied and observed memory pressure level 2. Both builds
used Turbo Q5, the current language detection and immediate retry reuse,
five-beam retries, and four-thread speaker analysis. The candidate changes
only the Metal encoder attention graph and keeps decoder DTW timing active.
Each pair ran once and the order alternated by recording.

| Encoder | Total wall time | First pass | Deferred review | Paragraph CER | English WER |
| --- | ---: | ---: | ---: | ---: | ---: |
| Existing | 102.91 s | 50.55 s | 21.20 s | 1,245/3,556 | 303/504 |
| Flash Attention | 105.64 s | 46.94 s | 26.87 s | 939/3,556 | 205/504 |

The candidate improved character scores on five files and increased errors
by 8 and 2 on the other two. On the longest input, spk12 session 2, wall time
rose from 39.90 to 49.01 s and character errors fell from 570 to 358. The
remaining six files were each faster in their single observed pair. Paragraph
DER improved on five files, stayed within 0.01 percentage points on one and
increased from 21.15% to 21.19% on another. The aggregate speed result includes
the effect of decisions made by the existing retry policy after each decode.
Keep the candidate experimental pending full-meeting measurements.

The patched source, link recipe, `flash.py`, logs, binary hashes and scores
are under `.cache/evaluation/retry-policy-20261217/`.

## Silero CPU thread count on one hour of PCM (2026-12-17)

The isolated Whisper VAD probe ran twice each with one, two and four CPU
threads on the same 60-minute ASCEND concatenation. The probe used mapped
original PCM, a fresh model context per run, the production threshold and
padding, and denied networking. The order was 2, 1, 4, 4, 1, 2. Pressure
level 2 was observed before and after each run.

| Threads | Paired wall time | Speech ranges |
| --- | ---: | ---: |
| 1 | 8.14 s and 8.20 s | 632 |
| 2 | 9.34 s and 8.72 s | 632 |
| 4 | 12.23 s and 12.21 s | 632 |

All six ordered range lists had SHA-256
`a2a57f0a5c7c7ca5d3b448d6d01f0b28345e2d11cdf1d291ce126fb650a2ede1`.
The single-thread difference is small relative to full-file delivery.
The result covers the original PCM and one VAD pass. The two-pass file
pipeline and audio with different recording conditions remain unmeasured.
Sources and paired logs are retained with `vad-threads-60m-summary.json`
in `.cache/evaluation/retry-policy-20261217/`.

## Flash Attention and three-beam retry on a complete meeting (2026-12-17)

Two network-denied file tasks processed the complete 26-minute, 13.85-second
far-field Mandarin meeting `R8001_M8004_MS801-full-dev`. The pair used the
same Turbo Q5 model, speaker analysis, source audio and reference. The
candidate enabled encoder-only Flash Attention and used three instead of
five beams during retries. Memory pressure remained at level 2.

| Build | Complete draft | First pass | Deferred review | Paragraph CER | Paragraph DER |
| --- | ---: | ---: | ---: | ---: | ---: |
| Current | 280.82 s | 133.91 s | 71.94 s | 5,871/10,715 | 63.79% |
| Encoder Flash and three beams | 240.97 s | 105.79 s | 57.07 s | 5,856/10,715 | 64.63% |

Both runs analyzed 68 windows, accepted no text corrections and scored
35.16% raw diarization DER. The final paragraphs had 61.53% missed speaker
time on the baseline and 62.47% on the candidate. This pair traded 0.84
percentage points of paragraph DER for 39.85 seconds of wall time and 15
fewer character errors. The difficult-meeting targets are CER at most 15%
and DER at most 20%. The combined candidate stays experimental. Separate
branches of the same probe compare the encoder and beam changes in isolation.

The input SHA-256 is `7312be8c5c34e2cfc5b53812010449023a8c5648565e1908080d481216710c9e`.
The candidate SHA-256 is `a915fadf828af753530477337f84d46fb9d0bb6ddf57a4273af8e14f1533850f`.
See `meeting.py` and the two `ali-R8001_M8004_MS801-full-dev-meeting-*-summary.json`
files in `.cache/evaluation/retry-policy-20261217/`.

## HY-MT1.5-1.8B bilingual translation screen (2026-12-17)

The official Q4_K_M GGUF was downloaded from ModelScope through the local
port 7890 proxy. Its 1,133,080,512 bytes matched the published SHA-256
`4383ac0c3c8e476de98ff979c2a3f069f8c4fb385e7860cf2d28da896cc477c7`.
Hugging Face failed at TLS negotiation through the same proxy. The local
Ollama 0.11.8 runtime imported the GGUF and loaded all 33 layers onto Metal.
Inference was isolated to loopback, with external outbound networking denied.

The ten previously used bilingual controls contained five items in each
direction. The probe used the model card's Chinese translation prompt, the
GGUF chat delimiters and the recommended sampling settings. Each input ran
once with a recorded seed. The first request, including model loading, took
2.215 s. The following nine requests took 0.220–0.374 s with a 0.343 s median.
Every response ended at a stop token. Sampled peak process-tree RSS was
1,314,390,016 B and macOS memory pressure stayed at level 2 at the recorded
checks.

The budget sentence preserved five and six million yuan and pending approval.
The delivery date, order-quantity instruction, weekday contrast and explicit
dollar values survived. The vehicle-load sentence lost the empty versus loaded
distinction in its reference. The translation of “per unit” specified “每个产品”.
The timings cover text requests. A paced audio replay with concurrent ASR and
translation, and the representative long-meeting quality benchmark, are still
required. The Tencent HY Community License restricts use and redistribution
by territory. This checkpoint is retained for local model research.

The model card, license, prompts, results and resource logs are under
`.cache/evaluation/hunyuan-translation-20261217/`.
[Official weights](https://modelscope.cn/models/Tencent-Hunyuan/HY-MT1.5-1.8B-GGUF)

#### Hunyuan with paced audio and the live translation queue

A research worker used the existing translation queue, an isolated local
Ollama instance and the public 3.936-second English CoVoST 2 capture replay.
An outbound sandbox allowed only loopback. The ASR, endpoint detection and
local audio review were real. Audio came from a paced file through the
capture substitute. The cold attempt loaded the translation model during
ASR startup. The final source event survived and the translation missed its
2.5-second queue deadline. The Ollama request was cancelled during loading,
and the original harness needed its 150-second process timeout to exit.

A separate run preloaded the translation model before starting ASR and
bounded server shutdown. The endpoint revision yielded a first translation
in 0.813 s from receipt. Its text added “来解决问题”. The final source
revision yielded a stable translation in 0.208 s from receipt, without the
addition. Both translation events referenced the source revision they used.
The replay emitted `run_end` with status `completed`. Sampled process-tree
peak RSS was 2,842,951,680 B, with system memory pressure level 1 before and
after. The latency values exclude capture and ASR endpoint delay. This single
utterance exposes an early translation quality problem and the need to account
for cold model load in the realtime path. See `live.jsonl`, `live-warm.jsonl`,
`probe-warm-resources.json` and `live-probe.py` in the experiment directory.

## Whisper duration-bucketed encoder context (2026-12-17)

An isolated build set the pinned Whisper audio context to the smallest
five-second bucket covering the active window plus three seconds, with a
15-second minimum and the existing 30-second maximum. Automatic language
detection used the same context as transcription. The immediate retry kept
the current encoder reuse path, and DTW remained active.

Five ASCEND mixed development recordings ran in alternating order with
networking denied and memory pressure level 1. The baseline took 48.01 s
combined versus 48.07 s with the bucketed context. First-pass time changed
from 23.73 to 23.16 s. Each pair delivered identical parsed JSON, including
segments, paragraphs and review diagnostics. Paragraph CER was 604/1,735 and
English WER was 144/249. The measured full-task latency does not support a
default change. Sources, the five pairs and `audio-context.py` are retained
under `.cache/evaluation/retry-policy-20261217/`.

## Single-thread Whisper beam token processing (2026-12-17)

The probe ran Whisper's two per-token beam candidate and logits loops on one
CPU thread instead of creating worker threads for each token. Model compute
threads, five-beam search and encoder reuse were fixed. On five offline ASCEND
recordings, delivery took 45.10 s in the baseline and 46.71 s in the probe.
Time inside retry calls rose from 9.99 to 10.76 s. Each pair delivered
byte-identical JSON, and observed memory pressure stayed at level 1. The
measured candidate did not improve delivery time. The source, `serial-beam.py`
and raw results are under `.cache/evaluation/retry-policy-20261217/`.

## ERes2Net embedding thread count on M2 Pro (2026-12-17)

The offline CPU diarization probe compared four and six threads per stage on
a 180-second AliMeeting prefix. Pyannote and ERes2Net use separate thread
settings. Each configuration ran twice in mirrored order. Median speaker
analysis time was 6.09 s at 4/4 threads, 6.10 s at 6/4, 5.45 s at 4/6, and
5.40 s at 6/6. The 4/6 configuration then ran once against 4/4 on each of two
complete annotated development meetings, with opposite execution orders.

| Recording | 4/4 analysis | 4/6 analysis | Turns in each run | Refined DER |
| --- | ---: | ---: | ---: | ---: |
| R8001_M8004_MS801 | 50.10 s | 45.33 s | 461 | 35.20% |
| R8007_M8010_MS803 | 43.58 s | 40.79 s | 649 | 41.36% |

The two full pairs agreed on every raw and refined speaker ID, original
speaker ID and time boundary. The largest absolute confidence difference
was 1.35e-7. Peak sampled process-tree RSS was below 472 MB for both full
pairs. System memory pressure was level 1 at each sampled boundary.

In the public file-task CLI, changing only embedding threads from four to
six produced byte-identical JSON on the 58.46-second mixed-language ASCEND
recording and the 180-second AliMeeting prefix. Full delivery took 9.16 s
and 9.37 s for the ASCEND pair, and 30.45 s and 30.67 s for the AliMeeting
pair. These short pairs did not show a reduction in end-to-end latency.
The six-thread configuration remains an evaluation candidate. The two-hour
file-task replay on the previous development input encountered repeated macOS
sleep. It completed all 334 transcription windows and reached 16 of 61 review
windows before the 1,800-second harness timeout, with no published draft. The
session cannot support a delivery time or transcript parity comparison. The
macOS power log and failure output are retained alongside the replay log.

The file-delivery benchmark now reports both continuous monotonic time and
awake time on macOS. A difference of at least one second invalidates the
delivery-limit verdict while retaining any completed transcript. A test with
57 seconds of simulated sleep verified elapsed times and the missing verdict.
The full evaluation suite passed 79 tests. A real 58.46-second replay with
the new harness produced byte-identical JSON and no reported sleep. The first
paragraph reference extracted 155,200 samples from the original 16 kHz audio,
matching the published 1,630–11,330 ms interval.

Sources, identities, speaker timelines and CLI reports are under
`.cache/evaluation/speaker-thread-screen-20261217/`.

## Final translations under queue saturation (2026-12-17)

A controlled worker held a translation in flight while the queue contained a
final source and a candidate. The previous adapter reported
`translation_queue_full` for the next final source. The adapter now expires
overdue entries before checking capacity and uses the oldest waiting candidate
slot for that final source. It reports the displaced source revision and
retains both source texts. If every waiting item is final, overflow is
reported for the new request.

The regression reproduced the wrong overload event before the change and
verified delivery of all three final translations after it. A final revision
of the displaced candidate also translated successfully. The live translation
suite passed all 31 tests. This test exercises queue admission and source
revision handling with controlled worker responses.

## Source interruption in the translation pipe (2026-12-17)

The translation CLI now emits a failed `run_end` with `source_interrupted`
if stdin closes before the recognizer's end event. It drains pending work
before the terminal event. A recognizer's explicit failed end event is
forwarded with its existing fields. Both paths exit 1.

Two process-level tests reproduced the previous exit code 0. The corrected
command delivered the last final translation before a synthesized failure in
the controlled worker test. An offline invocation of the actual translation
CLI verified that an incomplete input stream forwards `run_start`, reports the
failed end event and exits 1. The latter invocation submitted no text for
inference. All 18 CTest entries passed. Logs are under
`.cache/evaluation/translation-source-shutdown-20261217/`.

## Scoring a published file-task transcript (2026-12-17)

The `score-delivery` command scores the JSON returned by the public file-task
CLI against a human reference using the existing segment and paragraph
metrics. It records the SHA-256 of the delivered transcript, delivery report
and reference together with their shared audio fingerprint.

An offline scoring run reused the published 58.46-second ASCEND
`spk12-ses1` development transcript without running inference again. It
contained 14 paragraphs with 155 character errors over 387 reference
characters (40.05% paragraph CER). The segment text contained 34 English
word errors over 65 reference words. The reference marks this case ineligible
for speaker scoring. Supplying a different meeting's reference exited with
a diagnostic and produced no scores. All 80 evaluation tests passed,
including replaced-transcript and mismatched-source cases. The original
report, transcript and new scores are under
`.cache/evaluation/speaker-thread-screen-20261217/cli-validated-delivery/`.

## Single-speaker paragraph DER bound on two far-field meetings (2026-12-17)

An offline diagnostic reused the delivered R8001 and R8007 development
transcripts and their human timelines. It leaves text and paragraph
boundaries fixed. For each non-overlapping paragraph, it computes the
reference time shared with each speaker and the time outside all reference
speech. It assigns the speaker with the largest overlap when that overlap
exceeds the false-alarm time, and leaves the paragraph unlabeled otherwise.
The sum of those improvements gives the exact minimum DER for these fixed
intervals and one label per paragraph. The normal overlap-inclusive,
zero-collar scorer independently reproduced the calculation.

| Meeting | Delivered DER | Best single label at existing boundaries | Lower bound with perfect boundaries and one active speaker |
| --- | ---: | ---: | ---: |
| R8001_M8004_MS801 | 63.87% | 37.43% | 27.21% |
| R8007_M8010_MS803 | 79.84% | 49.18% | 43.97% |

The last column divides the speaker time lost when only one speaker can be
represented at each instant by the total annotated speaker time. Both lower
bounds exceed the 20% difficult-meeting target. The final draft needs
independently supported, overlapping utterances on these recordings.
Separate model comparisons should measure the text and attribution of each
recovered speaker, including three-way overlap and insertions on single-speaker
controls. The oracle uses the reference directly, so its results are a
diagnostic and do not measure candidate model accuracy.

The R8007 input lasted 30 minutes 56.32 seconds. Its Turbo Q5, five-beam,
4/6-thread speaker configuration delivered 689 paragraphs in 789.58 seconds
with no system sleep. Paragraph CER was 8,037/14,697 (54.68%), and raw diarization
DER was 41.36%. The two transcript/reference identities and the full DER
breakdown are in `.cache/evaluation/paragraph-attribution-bound-20261217/report.json`
(SHA-256 `7fcca65d2670686efc17cff307bffe9a60d08864c990516081376ec2b841c029`).
The diagnostic source is `probe.py` in the same directory. R8007 delivery
and scoring reports are under
`.cache/evaluation/beam3-embedding6-20261217/meeting-beam5-embedding6/`.

The local port 7890 proxy reached ModelScope but returned HTTP 404 for the
queried Nemotron-3-Diarization repository. Hugging Face and GitHub codeload
each failed at the TLS handshake through that proxy. The retained Nemotron
reports contain aggregate scores without the predicted turns, so they cannot
supply the alternative timeline for this diagnostic.

#### Capacity of a two- or three-speaker overlap path

An event sweep used the same two human timelines and the current acoustic
speaker predictions. It allowed one speaker at each instant outside
predicted overlap and varied the maximum inside regions with at least two
predicted speakers. For each instant, the lower bound counts every reference
speaker beyond that capacity as missed. It assumes perfect recovery up to
the capacity, with zero false alarms and confusion.

| Meeting | Predicted overlap precision / recall | Up to 2 in predicted overlap | Up to 3 in predicted overlap | Unlimited in predicted overlap |
| --- | ---: | ---: | ---: | ---: |
| R8001_M8004_MS801 | 82.97% / 71.12% | 11.38% | 7.30% | 6.77% |
| R8007_M8010_MS803 | 92.66% / 77.85% | 18.91% | 9.26% | 8.08% |

On R8007, the two-speaker path leaves only 1.09 percentage points for all
other errors against the 20% target. Allowing two speakers everywhere still
leaves 11.78% missed speaker time on that recording because three or more
people speak at once. A 1 ms occupancy-grid calculation agreed with the event
sweep within 0.01 percentage points for every condition. The data and scripts
are in `.cache/evaluation/paragraph-attribution-bound-20261217/` as
`overlap-capacity.json`, `overlap_capacity.py`, and `check_capacity.py`.
The report SHA-256 is
`9747c0b5b6b59875a17798cd0419a1b6386787a48456187c44cd3e1baf1cb76b`.

## Three- versus five-beam retry on the complete R8007 meeting (2026-12-17)

Two offline file tasks processed the same 30:56.32 far-field development
recording on the M2 Pro. Both used the same Turbo Q5 weights, Metal, acoustic
timestamps, and four Pyannote plus six ERes2Net threads. The candidate changed
only the retry beam size. The five-beam task ran first. System sleep was below
one millisecond, and memory pressure was level 1 at both measured boundaries
for each task.

| Retry beams | Complete draft | Paragraphs | Paragraph CER | Paragraph DER | Raw DER |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 5 | 789.58 s | 689 | 8,037/14,697 (54.68%) | 79.84% | 41.36% |
| 3 | 734.71 s | 695 | 7,982/14,697 (54.31%) | 79.49% | 41.36% |

The three-beam draft arrived 54.87 seconds earlier in this pair. The tasks
accepted three and two review edits respectively, and their drafts differ.
Observed peak process-tree RSS was below 1.25 GB in both runs. Both paragraph
quality measures remain above the difficult-meeting limits. This sequential
pair uses a development recording and supplies no independent acceptance
result. The build script, reports and JSON are in
`.cache/evaluation/beam3-embedding6-20261217/`. The paired scoring report
SHA-256 is `0abc7d78000fe3b4902a748660de38e7e299e9de35c40f9edd926bad6d91cf83`.

The three-beam candidate then processed the 60-minute ASCEND concatenation
with audio SHA-256 `95bb756bded5f20233f5ea07f5b8fd82cb1bb9c37b4e7f1cd19747c5ef88c9dd`.
The task delivered 928 paragraphs in 781.93 seconds with no measured sleep,
above the 360-second limit. Peak sampled process-tree RSS was 1,162,625,024
bytes. The earlier 503.29-second result used the same recording in a separate
session with a five-beam build, a different speaker-thread count and different
host conditions. See `hour-beam3-embedding6/report.json` beside the meeting pair.

On December 18 the five-beam build ran the same 60-minute input with the same
Turbo Q5 model, Metal and 4/6 speaker threads. It delivered 929 paragraphs in
504.41 seconds, 144.41 seconds beyond the 360-second limit. The corresponding
three-beam run took 781.93 seconds. Neither measured system sleep. Both
reported memory pressure level 1 at the start and end. The runs were sequential
and host activity was not controlled. The speaker timelines agree exactly.
The draft texts and paragraphs differ, and the concatenation has no independent
acceptance reference. One full-hour run per build cannot establish why the
time differed. The preferred retry width remains open. See `hour-pair.json`
(SHA-256 `871d8ee8e1291451527b01f90956725fd47a503a8634451cc725be9fa6119aa8`)
and the individual reports under `.cache/evaluation/beam3-embedding6-20261217/`.

## Real-model translation queue saturation check (2026-12-17)

A network-denied probe used two existing English ASR events and the local
OPUS English-to-Chinese model. The same worker held its ready message until
both events had reached a queue limited to one pending slot. The baseline
reported overflow on the final source and translated the earlier candidate.
The current scheduler reported overflow on the displaced candidate and
produced the final translation for the second source in 0.277 seconds from
receipt. Both runs kept both source events available. The events were fed
directly and model readiness was controlled. The timing covers queue admission
and inference under this setup. The probe and outputs are under
`.cache/evaluation/translation-final-queue-20261217/`.

## SepFormer WSJ0-3Mix on short far-field Mandarin clips (2026-12-17)

The ModelScope mirror for `speechbrain/sepformer-wsj03mix` identified the
model as Apache-2.0 and published SHA-256 fingerprints. The local 7890 proxy
downloaded the three checkpoint files and the supplied example. All matched
their recorded fingerprints. The 113,371,626-byte mask network matched
`7c11786f74723c8e7021f6c9769057724c5e6833d1ed0f09fc935adfcb8a0078`.
The offline probe used SpeechBrain 1.0.3 with PyTorch and torchaudio 2.6.0.
It instantiated the published geometry and loaded checkpoint tensors only.

The official example and three frozen AliMeeting clips produced three finite,
length-preserving 8 kHz outputs each. Separation on four CPU threads took
0.79–4.43 seconds per clip after a 0.14-second load. Each separated track was
peak-normalized before applying the same Whisper Turbo Q5 build to mixture
and track audio. The reference-permuted character scores include false
insertions on extra tracks.

| Clip | Three-way overlap | Mixture errors | Separated errors |
| --- | ---: | ---: | ---: |
| R8001, 1.97 s | 0.13 s | 12/12 | 13/12 |
| R8007, 11.93 s | 0.83 s | 77/105 | 79/105 |
| R8007 single-speaker control, 8.59 s | 0 s | 3/51 | 84/51 |

The tested English-mixture checkpoint regressed on all three clips and was
kept outside the product. This small development screen uses complete
reference utterances to select excerpts and permits the scorer to choose the
speaker permutation. The scripts, pinned checksums and outputs are under
`.cache/evaluation/sepformer-three-speaker-20261217/`. The manifest and score
SHA-256 values are `40d7920229ca5a9a022ec0e8d1ac614dcd2daec5bfe3d6994761f5775d846c5a`
and `4cfc98fc403720570c5c75713e79db5eb644975e971f8f14dc1375e4b34b9342`.
[Model card](https://modelscope.cn/models/speechbrain/sepformer-wsj03mix)

## Linking separated tracks to meeting speakers (2026-12-17)

The six earlier MossFormer2 clips were replayed from their saved tracks.
The probe took up to four nearby predicted single-speaker intervals per
label from the full-recording diarization, outside the test clip. It
compared track and anchor embeddings with ERes2Net and assigned tracks to
distinct predicted labels active in the clip. The full meeting reference
was used only to map anonymous labels for scoring.

The three overlap cases scored 47/40, 4/30 and 12/25 character errors,
respectively. In the first case the predicted labels available for assignment
omitted a reference speaker, and one track was assigned to a different
speaker. Total errors were 63/95, versus 29/95 when the scorer could choose
the best permutation for each isolated clip. Single-speaker clips were
forced through the same two-track comparison as diagnostic controls. At
most one track received a label in each control. Unmatched track text still
counts as insertions. The results do not support using this linking rule
without stronger evidence. The scripts, score and timing inputs are under
`.cache/evaluation/separation-speaker-link-20261217/`. Report SHA-256 is
`9be44ce178f732ead5100d4908fb946d0635c434e9e0c3ff190e376e814fd372`.

## Paused Qwen3-ASR MLX quantization comparison (2026-12-18)

The 4-bit and 8-bit Qwen3-ASR 0.6B pair is prepared for the ASCEND mixed
development recording and two R8007 controlled excerpts. ModelScope supplied
the 8-bit file manifest through the local port 7890 proxy. The download and
queued comparison were stopped before inference. The cache preserves
267,874,304 of 1,006,229,426 model bytes in `q8/model.safetensors.part`.
The expected complete SHA-256 is
`b5bfe4abc1b4c6e58b633096682ec2b6297298add1527119936107d211adf0e8`.
When work resumes, `download.sh` resumes and verifies the files. Then
`compare.py` runs both candidates offline under the existing memory guard.
Both scripts and the file manifest are under
`.cache/evaluation/qwen3-asr-mlx-quant-20261218/`.
