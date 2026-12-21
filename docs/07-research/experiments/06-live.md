# 数字格式、说话人状态与实时回放

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Number Formatting Probe

The GitHub `asr-models` release's `itn_zh_number.fst` was tested separately with
`kaldifst==1.8.0`, without modifying models, hypotheses, references, or scoring.
It converts `一百二十三` to `123`, but also changes `大家意见一致` to
`大家意见1致`, `万一没有库存` to `万1没有库存`, and `十分重要` to
`10分重要`. Its unconstrained rewrite is rejected for product use.

The WeTextProcessing `release-graph-v1.0.4.1.zip` Chinese ITN tagger preserves
several of those ordinary words, but still classifies `十分重要` as a measure
with value `10分` followed by `重要`. It is not adopted unchanged either.
That archive requires its token-field reorder stage between tagging and
verbalization; simply chaining two FSTs is not a valid full implementation
(fractions can become empty). This is a rule-compatibility probe, not a score
or a verdict on newer WeTextProcessing releases.

Any later formatting step must preserve the acoustic hypothesis, expose its
changes, and pass ordinary-word, negation, decimal, percentage, date, and
fraction checks. Formatting is separate from acoustic correction: converting
`第一张` to digits cannot recover a misrecognized `第一千张`. Lower CER after
formatting alone would not prove better recognition or number preservation.

## Development comparisons

The initial local meeting implementation used WeSpeaker and estimated token
timing. Its attributed DER was 37.21%, 47.11%, 66.07%, and 61.61% on ES2004c,
TS3003a, IS1009a, and R8002 respectively. The current implementation improves
that metric on all four cases. This is an early development baseline, not a
released version, and several components changed together. It does not isolate
the contribution of the embedding model. Text error rates have not improved:
the initial English WER values were 21.72%, 30.76%, and 31.79%.

Estimated timestamps must not be used to invent a speaker change within an
utterance. Keeping such an utterance intact raised the Chinese attributed DER
to 81.48%; acoustic alignment reduced it to 52.06%. English changes were mixed
(27.82% to 28.70%, 21.12% to 27.40%, and 60.03% to 57.67%). Alignment is retained
to reduce the Chinese timing failure while preserving conservative attribution;
it is not a uniform accuracy improvement. Failed alignment still keeps the
whole utterance and abstains if speaker evidence is inconsistent.

An exploratory default beam-search run worsened all three old English WER values.
It was rejected. The default remains greedy decoding with a local beam retry
only for low-scoring or repetitive windows. Corrections protect numbers and
negation and preserve the original text. The expanded baseline accepted zero
corrections, so correction precision remains unestablished.

A temporary isolated fix for upstream silhouette-confidence distance mutation
was evaluated on both full AMI development recordings. Text and raw DER were
unchanged; attributed DER was unchanged on ES2004b and changed from 33.75% to
33.66% on TS3003b (weighted 34.75%). This is negligible relative to the remaining
error and is not adopted as a production dependency patch.

## Native Sortformer interface validation (2026-10-16)

The excluded `sortformer_candidate` and `sortformer_file_candidate` use the
same v2.1 ONNX weights with the model card's low-latency and file profiles.
The latter uses core/right/FIFO/update/cache lengths 340/40/40/300/188,
all in 80 ms frames. Both use Slaney Mel features and a 0.5 output threshold,
with no minimum-duration removal or gap filling. Raw model speaker channels
are retained, including short interjections.

An initial 96.88% DER diagnostic was invalid as a model comparison: the
adapter padded empty cache tensors, but this export concatenates their
physical lengths and then masks by logical length. Actual speech therefore
fell outside the attention mask. The adapter now supplies unpadded tensors,
refreshes pre-compression cache probabilities, sorts disabled slots last,
and processes shortened first/final chunks. It checks complete output-frame
coverage rather than silently dropping the tail. The earlier failed run is
not a production baseline or a complete fingerprinted report.

The C++ frontend agrees with an independent NumPy centered FFT/Slaney reference:
the 30-second public audio diagnostic has maximum error 8.59e-6. Eight real
CLI boundary checks, over both profiles and 0.37/1.0049/1.51-second signals
plus silence, pass with maximum Mel error 3.23e-5. Silence emits no turns;
frame coverage is exact. Release-mode state tests with ASan/UBSan cover
context exclusion, short tails, rejecting padded output, refreshed cache
labels, disabled-slot ordering, and repeated compression retaining speakers.

| Complete development screen | DER, zero collar/with overlap | Missed / false / confused seconds | Elapsed | Peak sampled RSS |
|---|---:|---:|---:|---:|
| AMI TS3003a, 5 minutes, low-latency | 34.15% | 92.68 / 0.29 / 1.51 | 309.28 s | 1.11 GiB |
| Same AMI interval, file profile | 33.85% | 92.76 / 0.29 / 0.59 | 14.92 s | 1.28 GiB |
| AliMeeting R8001, full 26.23 minutes, file profile | 21.40% | 375.91 / 40.03 / 22.52 | 73.80 s | 1.55 GiB |

Reports are `sortformer-unpadded-dev`, `sortformer-file-dev`, and
`sortformer-file-ali-screen-dev` under `.cache/evaluation`. Inference had
network denied and normal system memory pressure. The file-profile executable
is preserved in its report directory, SHA-256
`c3c2240815edf19379e7bdaad9c3f95e2b2f2b6f9771022c0846f9a4b7f672a0`.
The low-latency diagnostic was compiled without optimization and overlapped
brief auxiliary probes; its runtime is not a controlled profile speed comparison.
Neither profile meets the 15% DER gate. These screens do not establish text,
live, or more-than-four-speaker accuracy, and do not change product defaults.

After restoring the verified sherpa package, the file candidate was rebuilt
against the product-pinned ONNX Runtime 1.28.2. The complete five-minute AMI
regression (`sortformer-ort128-file-dev`) reproduces 33.8503% DER with all
3750 output frames, network denied, and normal memory pressure. It took
15.04 seconds with 1.35 GiB sampled peak RSS. The runtime change does not
resolve this candidate's accuracy limitation.

## Native eight-speaker candidate (2026-10-16)

`nemotron_candidate` uses the official Nemotron-3-Diarization q8_0 GGUF through
NeMo-Speech.cpp's native C ABI and Metal. It supports eight anonymous channels,
not unlimited speakers or real-person identity. Exact source/weight pins and
licenses are in `THIRD_PARTY.md`. No Python inference service is introduced.

The fixed `v3-offline` geometry runs through the streaming state machine,
including long files. `left_context_frames=-1` preserves the preset; zero is
an explicit override in this ABI. The library's default segmentation uses
onset/offset 0.641/0.561, start/end padding 0.229/0.079 seconds, minimum speech
0.511 seconds, and minimum gap 0.296 seconds. The same defaults apply before
and after the runtime's approximately 20-minute probability compaction.

All eight development meetings (256.44 minutes) completed with network denied:

| Full meeting | Previous hybrid DER | Nemotron DER |
|---|---:|---:|
| AliMeeting R8001_M8004 | 25.75% | 14.65% |
| AliMeeting R8007_M8010 | 35.20% | 18.24% |
| AliMeeting R8007_M8011 | 23.44% | 11.75% |
| AliMeeting R8009_M8018 | 14.08% | 12.65% |
| AliMeeting R8009_M8019 | 10.70% | 6.61% |
| AliMeeting R8009_M8020 | 8.27% | 7.77% |
| AMI ES2004b | 16.59% | 19.81% |
| AMI TS3003b | 17.43% | 18.12% |
| Mandarin, weighted by reference speaker-seconds | 21.54% | 12.62% |
| English, same weighting | 16.96% | 19.05% |

These are raw timelines with zero collar and overlap retained. The previous
hybrid is also an unadopted experiment, not the released product. No text or
viewpoint-attribution improvement is established by this comparison.
The report is `.cache/evaluation/nemotron3-metal-full-dev/report.json`;
its executable is retained beside it, SHA-256
`bc5c4376b88d4caadf571f4c3b7d63f1d5267065f5699d9aed44be81b04c47f7`.
Model-directory fingerprints include a `runtime` symlink to all SDK dylibs.
Peak sampled process-tree RSS was 0.356 GiB, excluding GPU driver allocations,
with normal host pressure. The six Chinese runs took 30.43 seconds and the
two English runs 12.69 seconds with a warmed Metal shader cache. These are
observations, not a controlled throughput or live-latency benchmark.

An isolated postprocessing probe uses the pinned upstream C++ segmentation
function over the complete probability timeline, with compaction disabled.
Its default profile reproduces all eight original scores. This avoids the
C ABI's trap where custom settings affect only the retained tail of long files.
Every profile uses the same settings across both languages:

| Segmentation probe | Mandarin DER | English DER |
|---|---:|---:|
| Default, minimum speech reduced to 0.1 s only | 12.48% | 18.98% |
| Threshold 0.5/0.5, pads 0.1/0.1 s, minimum speech/gap 0.1/0.2 s | 11.74% | 20.46% |
| Same, threshold 0.4/0.3 | 11.61% | 20.40% |
| Threshold 0.5/0.5, no padding, merging, or removal | 17.41% | 26.33% |

The short-turn rule has only a small effect, and lower thresholds regress
English. None is adopted. The diagnostic reports and probe source are retained
under `.cache/evaluation/nemotron3-profiles-dev`; they do not alter references.

To build the excluded candidate, prepare the pinned SDK separately, configure
with `-DASR_EVALUATION_NEMO_SDK=$PWD/build/cache/deps/nemo-sdk`, and build target
`nemotron_candidate`. Place the verified GGUF at `MODEL_DIR/model.gguf` and
link `MODEL_DIR/runtime` to the SDK's `lib` directory for complete fingerprints.
Run the existing evaluator with `--candidate diarization`, that binary/model
directory, `--cases '*-full-dev'`, a new label, and `--deny-network`.
The normal build and installer neither fetch nor install this candidate.

The latest adapter checks that every centered 10 ms frame was produced,
including a final padded frame, and records total/retained frame counts.
Missing tails fail the run even when no speech segment is emitted.
The fresh CMake-built adapter completed the same eight meetings under
`nemotron3-metal-checked-full-dev`: every speaker interval and score is identical
to the original run. Its preserved executable has SHA-256
`1ad9e796a90d9b631a89d7b2b0e983e04846ba906afd9e14c4e776f3bec832e0`.
Five real CLI tests cover 1/5920/16000/16078/24160-sample inputs; all frames are
accounted for. Four 60-second silence/noise/tone controls produce no turns.
These controls do not establish real-room noise robustness.

## Native multilingual ASR screen (2026-10-16)

Nemotron 3.5 ASR 0.6B q8_0 was screened with the same native Metal runtime,
automatic language selection, verbatim output, and unchanged baseline audio
windows capped at 26 seconds. The probe consumes only window boundaries;
human transcripts are used exclusively by scoring. All inference had network
denied and normal host memory pressure.

| Development case | Turbo baseline | Nemotron 3.5 |
|---|---:|---:|
| FLEURS Mandarin replay 00, CER | 5.26% (41/779) | 26.83% (209/779) |
| ASCEND speaker 12/session 1, CER | 17.57% (68/387) | 31.52% (122/387) |
| Full AMI ES2004b, WER | 26.75% (1809/6763) | 28.73% (1943/6763) |
| Full AMI TS3003b, WER | 30.67% (1483/4836) | 31.45% (1521/4836) |
| Both English meetings, weighted WER | 28.38% | 29.86% |

The candidate is rejected for default adoption; broader Chinese testing stops
after these regressions. Reports and diagnostic sources are retained in
`.cache/evaluation/nemotron35-text-screen-dev` and
`.cache/evaluation/nemotron35-text-english-dev`. The sampled peak RSS was
1.10 GiB. This screen establishes neither acoustic timestamp accuracy nor
streaming latency; it adds no new product dependency or user-facing setting.

## Local live replay (2026-10-16)

### Live endpoint screening (2026-12-17)

On the M2 Pro, two experimental builds changed only the streaming endpoint
settings. The review model was Whisper large-v3-turbo Q8 and the streaming
model was the existing bilingual Zipformer. Each recording was replayed once
at audio speed with networking denied and memory pressure at level 1. The
replay calls the shared streaming and review pipeline, without a microphone or
the CLI stop deadline. The 10-second baseline for speaker 12 was rerun with
the same evaluator and build; the other baseline scores are the earlier
three-case screen below, using the same model pair.

| Development recording | Baseline final CER | 18-second endpoint final CER | Baseline final WER | 18-second final WER |
| --- | ---: | ---: | ---: | ---: |
| spk12-ses1 | 87/387 (22.48%) | 75/387 (19.38%) | 34/67 (50.75%) | 36/67 (53.73%) |
| spk7-ses2 | 80/354 (22.60%) | 88/354 (24.86%) | 36/62 (58.06%) | 37/62 (59.68%) |
| spk7-ses3 | 57/214 (26.64%) | 57/214 (26.64%) | 13/16 (81.25%) | 13/16 (81.25%) |

The longer endpoint changed rule 3 from 10 to 18 seconds, leaving the 20-second
review queue limit and all other settings intact. The second recording's
provisional CER was 70/354 (19.77%), while accepted reviews brought the final
to 88/354. The review queue peaked at 18.4, 18.4 and 19.12 seconds across the
three recordings. Endpoint-to-final p95 was 1.58, 2.43 and 1.59 seconds,
respectively. These timings exclude waiting for an endpoint. The longer rule
is not adopted because quality regressed on one recording and the samples do
not establish the latency or queue behavior of long continuous speech.

A separate build changed rule 2 trailing silence from 1.6 to 0.8 seconds.
On spk12-ses1 it produced 14 utterances and final CER 118/387 (30.49%),
compared with seven utterances and 87/387 (22.48%) for the paired baseline.
Its final WER was 36/67 (53.73%) and endpoint-to-final p95 was 2.11 seconds,
against 34/67 (50.75%) and 2.10 seconds for the baseline. This setting is not
adopted. Both experiments retain the original references and have not been
tested on independent acceptance data.

Reports, event streams, manifests and resource measurements are retained under
`.cache/evaluation/live-endpoint-silence-08-dev/`,
`live-endpoint-silence-16-paired-dev/`, `live-endpoint-length-18-dev/` and
`live-endpoint-length-18-spk7-dev/`. Experimental source and binaries are in
`live-endpoint-silence-probe/` and `live-endpoint-length-probe/` under the same
directory. The baseline, shorter-silence and longer-endpoint binaries have
SHA-256 `9784973f78f4398479fae6ff230fc1f066bf6a4a06b56aa079bfbdfde9d3be67`,
`400bec84e22e0f34c71e9955112bc22c7104ac68ba8bce0a1763c8d86fdf3918` and
`6aef52cf7c0288835ded258dedc5af37e8e85512c51f4d090c50424503b7a629`.

### Reusing an unchanged translation source (2026-12-17)

The experimental translation adapter now reuses an in-flight or completed
translation when a newer eligible revision has identical source text. The
candidate is associated with the newer revision and its interval. A changed
source invalidates the cached candidate. The in-flight request uses the newer
revision's receipt time for its deadline. Controlled worker tests first exposed
two model requests for an unchanged final, then verified one request for
in-flight, queued and already-completed cases. Existing changed-source, timeout
and worker-failure tests still pass. The translation suite has 25 passing tests
and the complete CTest suite has 17 passing tests.

With network denied and the existing OPUS English-to-Chinese model already
loaded, a single source sentence produced `明天三点开会` in 0.157 seconds.
An unchanged final revision reused that candidate in approximately 0.01 ms.
This is one synthetic text input and excludes model startup, ASR, microphone,
and translation-quality evaluation. The experimental adapter remains outside
the normal product entry points. Script and output are retained in
`.cache/evaluation/translation-reuse-real/`. The adapter SHA-256 is
`42f976a2ef144b66d11f2e81c94176cb6250f06bdab9bb2b6e4757b705adcf57`.

#### Bounded translation reuse cache (2026-12-17)

The reuse cache now retains at most the configured pending limit, 32 by
default, evicting the oldest completed candidate. If its final revision
arrives after eviction, the adapter submits it for translation again. A
controlled-worker regression first reproduced four retained candidates with a
limit of two, then verified eviction and successful final translation. All 26
translation tests and 17 CTest tests passed. The revision index still grows
with utterance count to reject late events, so this does not establish bounded
memory for the complete adapter or 60-minute operation.

The existing OPUS single-sentence probe was rerun with network denied. It
returned the same Chinese candidate for both source revisions, with the model
already loaded. This does not exercise real-time speech or cache eviction with
the real model. The log is in `.cache/evaluation/translation-cache-bound-real/`.
The adapter SHA-256 is
`4a20e6886f035e65f849018dcf844a8f96af9655164258f89433310a4670269c`.

### Text-stability preview screen (2026-12-17)

An offline simulation tested whether an unchanged streaming hypothesis can
trigger an earlier translation candidate without changing ASR endpointing.
For each utterance, the simulation selected the first nonempty provisional
text followed by no newer provisional event for 0.6, 0.8 or 1.0 seconds. If no
such interval occurred before the endpoint, it used the endpoint text. It
compared the selected source text and endpoint source text with the same
reference. The simulation uses captured event timestamps and does not run a
translator or determine when an acoustic phrase actually ended.

On the 30 English development recordings from the integrated English-model
CLI replay, the endpoint source had 102/333 normalized word errors. The 0.6 s
policy selected earlier text in 19 utterances, with 164/333 errors. The 0.8 s
policy selected earlier text in seven utterances, with 104/333 errors. At 1.0 s
it selected three, with 102/333 errors. For the 0.8 s policy, the observed
source-event lead ranged from 0.137 to 3.060 s. In row 563, the preview was
“IT'S NICE WALK THOUGH” while the endpoint continued with trees and a river.
The first preview therefore omitted an audible part of the sentence.

The same simulation on the previously recorded 58.46 s ASCEND mixed-speech
development replay selected earlier text in all seven utterances. At 0.8 s,
the concatenated first previews had 308/387 character errors versus 135/387
for endpoint source text. These are comparisons of complete concatenated
sources, so unfinished partial hypotheses count as omissions. They do not
measure the usefulness of incremental subtitles. In this sample, a lack of
text updates alone cannot reliably identify a complete phrase. This screen does
not justify enabling the policy. Acoustic pause information and sentence-level
meaning require separate measurement on longer, independently annotated audio.

Scripts, per-recording texts and scores are retained in
`.cache/evaluation/translation-preview-screen/`. English summary SHA-256 is
`f3dcdebe5e00f822dff365765c650456f0048ba66d5ca5b606b48df0570e2cc4` and mixed
result SHA-256 is
`488dfca5744f37e6db47f390757f1d8c22c7a5cb611b43b4e1c65673ec370a6c`.

The initial live path was screened with paced replays of three ASCEND
development cases. The replay used the production streaming Zipformer bilingual
model for provisional text and the local `ggml-large-v3-turbo-q8_0.bin` model
for completed-utterance review. It ran with network access denied and did not
use a microphone, private recording, or reference text at runtime.

| Case | Provisional CER | Final CER | Provisional WER | Final WER |
|---|---:|---:|---:|---:|
| `ascend-spk12-ses1` | 35.66% (138/387) | 22.48% (87/387) | 65.67% (44/67) | 50.75% (34/67) |
| `ascend-spk7-ses2` | 22.88% (81/354) | 22.60% (80/354) | 58.06% (36/62) | 58.06% (36/62) |
| `ascend-spk7-ses3` | 23.83% (51/214) | 26.64% (57/214) | 93.75% (15/16) | 81.25% (13/16) |
| Reference-weighted total | 27.96% (270/955) | 23.46% (224/955) | 65.52% (95/145) | 57.24% (83/145) |

The first case improved materially, the second was effectively unchanged, and
the third regressed on CER while improving WER. This mixed result keeps the
live accuracy gate open. Across the three cases, 12 utterances were accepted
as locally reviewed; the remaining candidates were rejected by confidence,
protected-content, or bounded-edit checks. Changes crossed manual boundaries
in the replay metric, so this screen has no scored correction benefit/harm
cases. Reports are under `.cache/evaluation/live-accuracy-20261016-turbo-v3/`
and `.cache/evaluation/live-accuracy-20261016-turbo-v3-spk7/`; the replay
binary SHA-256 is
`7ecd5500ebf86e0e6ad5d84566f99d165dc5eabdc054d102ef440cddb3a8d9f7`.

The p95 input-to-provisional lag was 0.07-0.08 seconds and endpoint-to-final
delay was 2.06-2.22 seconds. Peak sampled process-tree RSS was 1.68 GiB.
Peak pending review audio was 10.4 seconds, below the 20-second bound.

The latency and resource observations meet the current engineering targets,
but the text error remains far above the approved mixed-language quality bar,
and one development case regressed after review.
This is a scheduling and offline behavior validation, not commercial accuracy
acceptance. The full 3.1 GiB Whisper model was not used for this replay because
the host memory-pressure guard stopped it before inference; the Turbo model is
the product default. A subsequent release audit found this replay driver also
rejected `correction_rejected` review reasons, while the microphone entrypoint
rejects low ASR confidence and repetition before the shared correction guard.
Those initial measurements therefore describe the stricter replay, not exact
microphone-policy parity. The RC replay driver was corrected to match the
production entrypoint; that does not change the file recognizer or the original
reports above.
