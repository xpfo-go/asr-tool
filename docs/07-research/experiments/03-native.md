# 原生识别候选

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Native Candidate Comparison

The developer-only `qwen_candidate` target uses sherpa-onnx Qwen3-ASR 0.6B int8
on CPU. It reuses the production Silero VAD parameters and speech-window planner,
without adding a Python service or downloading models during inference. Build
it explicitly; it is excluded from normal builds and installation:

```bash
cmake --build build-meeting --target qwen_candidate -j 6
.cache/evaluation/venv/bin/python tests/evaluation/evaluate.py run \
  --binary build-meeting/qwen_candidate --candidate qwen --no-speakers \
  --model-dir /absolute/path/to/local/qwen-model-directory \
  --label qwen-public-dev --cases 'ali-*-full-dev' --deny-network
```

The model directory must contain the ONNX frontend, int8 encoder/decoder,
tokenizer, and the same `ggml-silero-v6.2.0.bin` as the Whisper baseline.
The candidate saves the SDK's original JSON per audio window. Since native
Qwen acoustic token timing is not verified, the adapter marks window timing
approximate and emits no speaker claims. Speaker scoring is explicitly
inapplicable for `--no-speakers`; it is not interpreted as a diarization gain.
An ordinary speaker-enabled run still scores missing/uncertain labels as errors.
This target is an experiment, not an adopted product model.
Runs that report audio-placeholder truncation, output truncation, repetition-loop
termination, or a prompt leaving no audio space are rejected rather than ranked
as complete comparisons. The current upstream API does not expose every decoder
termination reason; model context limits also need verification before adoption.

`sensevoice_candidate` uses the original 2024 multilingual SenseVoice int8
export, not the separately distributed 2025 Cantonese model. Its model directory
requires `model.int8.onnx`, `tokens.txt`, and the baseline GGML VAD. Run it with
`--candidate sensevoice --no-speakers`. It does not support `-p`; ITN is disabled
to retain the model's literal hypothesis. Native token timings are retained in
the original window JSON but are not yet verified for acoustic attribution.
The exported weights are not Apache-2.0 just because sherpa-onnx is; see
`docs/THIRD_PARTY.md` before any product adoption.

The excluded `qwen_short_candidate` target isolates 12-second audio windows
instead of the baseline's 26-second limit, with the same VAD and no history
prompt. It records the limit in JSON. It is a stability experiment following
a rejected repeated-decoder-loop run, not a fair unchanged-segmentation model
comparison or a user-facing setting.

`funasr_nano_candidate` uses the pinned 2025-12-30 int8 Fun-ASR-Nano export
through the same native runtime, CPU with four threads, baseline VAD and
26-second windows, without history or ITN. Its directory requires
`encoder_adaptor.int8.onnx`, `embedding.int8.onnx`, `llm.int8.onnx`,
`Qwen3-0.6B/{tokenizer.json,vocab.json,merges.txt}`, and the baseline GGML VAD.
It accepts the existing optional `-p` as hotwords; no new product option is added.

```bash
cmake --build build-meeting --target funasr_nano_candidate -j 6
.cache/evaluation/venv/bin/python tests/evaluation/evaluate.py run \
  --binary build-meeting/funasr_nano_candidate --candidate funasr-nano --no-speakers \
  --model-dir /absolute/path/to/local/nano-model-directory \
  --label nano-public-dev --cases 'fleurs-*-replay-dev' --deny-network
```

The adapter validates paired native generation diagnostics and the original
token counts, rejecting missing diagnostics, exhausted context/output budgets,
known audio truncation, runtime logits failures, and invalid Unicode. It does
not silently repair text. Native token timestamps are estimated, not verified
acoustic alignment; no speaker score or viewpoint-attribution gain is claimed.
License and export provenance checks remain separate adoption requirements.

`funasr_nano_short_candidate` isolates hard 12-second windows. The excluded
`funasr_nano_pause_candidate` instead balances continuous speech into windows
of at most 12 seconds, preferring VAD pauses after six seconds that leave at
least two seconds of remaining audio. Both are developer experiments. The
pause-aware planner preserves every parent-window interval exactly once and
retains genuine short isolated speech. It prevents artificial tiny tails from
hard subdivision; it does not discard or pad speech. Native tests cover these
properties. Neither planner changes the product's normal segmentation.

`firered_ctc_candidate` and `firered_aed_candidate` compare pinned FireRedASR2
int8 exports using the same native runtime, four CPU threads, baseline VAD,
26-second window planner, and no history prompt. Use `--candidate firered-ctc`
or `--candidate firered-aed`, always with `--no-speakers`. The CTC directory
contains `model.int8.onnx`; AED contains `encoder.int8.onnx` and
`decoder.int8.onnx`. Both require `tokens.txt` and the baseline GGML VAD.
They reject `-p` because this native adapter has no verified terminology-bias
implementation. They are excluded from normal builds and installation.

Native CTC timestamps remain in the original result without an acoustic
alignment or speaker claim. The AED adapter explicitly sets eight tokens per
second. Its evaluator verifies encoder `max_len` metadata and the original
sample count, then rejects exhausted duration/context budgets using the pinned
sherpa-onnx v1.13.8 decoder's limits. Missing tokens, invalid Unicode, and
unverified capacities are errors, not repaired hypotheses. This guards known
termination limits; it does not establish recognition accuracy.
Unicode checks apply to the SDK-returned text and AED tokens. The pinned SDK's
text-normalization path itself removes invalid UTF-8 sequences; validation
after that path cannot prove that every internal byte was preserved.

The ASCEND FireRed AED SDK outputs retained under
`.cache/evaluation/macos-firered-sdk-ort116-threads4-ascend-dev/` include text
and tokens with empty language, timestamp, duration, and log-probability arrays.
The transcription path now accepts a decoder with unavailable confidence and
serializes missing segment and review scores as null. A replacement based on
score gain still requires both scores. Its meeting assembly also needs timed spans to attribute text to speakers and
ownership windows. Safe AED integration must preserve approximate timing
explicitly in that pipeline. AED is now integrated in the evaluation-only
program described below. Its unsupported prompts and approximate timing are explicit.
A representative mixed-speech result is
`ascend-spk12-ses2-mixed-dev.json`. The native AED candidate rejects terminology
prompts, so supporting it also requires an observable unsupported-capability
outcome rather than silently discarding a supplied prompt.

### FireRed AED through the shared transcription flow (2026-12-17)

The macOS-only `firered_transcriber_candidate` injects the real pinned int8 AED
model into `Transcriber`, including the normal two-pass VAD, window planning,
assembly and JSON output. It verifies encoder, decoder and token-file SHA-256
before and after inference. The pinned encoder's previously observed
`max_len=1024` and the SDK's eight-token-per-second limit bound each decode;
an exhausted budget, missing tokens or invalid returned text fails the run.
The executable accepts only audio, model directory and output path. It does not
accept terminology prompts. Each decoded window becomes one approximate timed
segment with unavailable confidence and unknown speaker. The SDK does not
provide an explicit completion reason, and its normalization may discard
invalid internal bytes before the API returns text.

On M2 Pro, macOS 15.4.1, the 75.48-second ASCEND development recording
`ascend-spk7-ses1-mixed-dev` ran with network denied, no speakers, VAD 0.5,
normalization and no terminology prompt. The paired Whisper run used Metal,
history and selective retries. FireRed used CPU, four threads, greedy decoding
and no history. Both used the same core VAD and window planner. The reference
SHA-256 is `7fde2c338a1961469c75df9ae995a6870a3dca302b91d24a508ba993ae3cc392`.

| Path | CER | Elapsed | Sampled peak tree RSS |
| --- | ---: | ---: | ---: |
| FireRed AED shared flow | 64 / 419 = 15.27% | 30.69 s | 2,018,721,792 bytes |
| Whisper file task | 250 / 419 = 59.67% | 9.39 s | 1,225,768,960 bytes |

FireRed's output includes concatenated English words, affecting readability.
The whitespace-based WER previously reported here (81.69% for FireRed and
123.94% for Whisper) is not a meaningful word-level comparison for this
Chinese-English recording because Chinese text is not consistently word-spaced.
The CER calculation removes spaces, so it also cannot measure missing English
word boundaries. The timings include different entry-point overheads; FireRed also
hashes approximately 1.2 GB of model files twice, while Whisper runs as a file
task. Both successful runs had memory pressure peak 1. A first FireRed attempt
was stopped at pressure level 2 after decoding began, while concurrent tests
were running; its log is retained in `.cache/evaluation/macos-firered-injected-flow/`.
After adding a guard against tokens with empty text, the final candidate produced
the same complete JSON as the preceding successful run. Its binary SHA-256 is
`853417ff331ed0c2e90c1fd434cf0cf9a18ca6555c09e377bf9c6d6be5d81cb7`.
The successful outputs, logs and resource data are in
`.cache/evaluation/macos-firered-injected-guarded/`,
`.cache/evaluation/macos-firered-injected-final/` and
`.cache/evaluation/macos-firered-injected-whisper-pair/`. This is one development
recording and a comparison of complete model paths, not an acceptance-set result
or an isolated measurement of model quality. FireRed is not wired into normal
CLI, desktop or MCP entry points, and its mid-decode cancellation is unverified.

### Whisper decoder cancellation probe (2026-12-17)

The real Turbo q8 Whisper decoder was loaded with Metal on the M2 Pro. A probe
submitted the first 20 seconds of `ascend-spk12-ses1` as 16 kHz float samples,
then set its cancellation flag at a fixed delay after entering `decode`. Each
row is one fresh process with network denied and four CPU threads. The measured
interval ends when `decode` throws `OperationCancelled`.

| Language | Cancellation delay | Cancellation to return |
| --- | ---: | ---: |
| auto | 100 ms | 589 ms |
| zh | 100 ms | 586 ms |
| auto | 300 ms | 397 ms |
| zh | 300 ms | 382 ms |
| auto | 600 ms | 69 ms |
| zh | 600 ms | 81 ms |
| auto | 1000 ms | 345 ms |

In the `zh` 1000 ms run, decoding finished at 882 ms, before cancellation;
the probe exited with code 5 and provides no cancellation-latency measurement.
The seven successful probes observed memory pressure level 1 and sampled peak
process-tree RSS of 1,077,903,360–1,099,841,536 bytes. These are isolated
decoder measurements, not microphone stop-to-exit timings or a latency
distribution. The probe has no phase marker, so it does not attribute the
delay to a specific Whisper operation. The automatic-language path runs mel
and language detection before the cancellable `whisper_full` call, as shown by
the current source and pinned Whisper implementation.

Source, binary, raw audio, individual logs and resource records are retained in
`.cache/evaluation/whisper-real-cancel/`. The probe binary SHA-256 is
`9a3848597502edc61d9167c83ec71bc14013125cd7cc122dfffaab446e0d12ff`,
the model SHA-256 is `317eb69c11673c9de1e1f0d459b253999804ec71ac4c23c17ecf5fbe24e259a1`,
and the raw audio SHA-256 is `2a661ce28d878f3b4ca508bc78e64521c1aa2f80f4a30c6c137c220b28fc5475`.
The `zh-1000` failure stopped the first script before a resource summary was
written for that run. The other cases were run separately afterwards.

### Shared FireRed flow on an additional ASCEND recording (2026-12-17)

The current shared-flow candidate was rebuilt at `e031646` and screened against
the previously retained four-thread FireRed SDK result on the same ASCEND
`spk12-ses1` development recording. Both used the same pinned int8 model,
audio, reference, and three window boundaries. The shared flow includes its
own audio preprocessing and assembly, so this compares complete paths. The
reference and audio SHA-256 values match the earlier run.

| Path | CER | English word errors | Elapsed | Sampled peak tree RSS |
| --- | ---: | ---: | ---: | ---: |
| Earlier SDK candidate | 63 / 387 = 16.28% | 34 / 65 | 16.45 s | 1,903,755,264 bytes |
| Shared transcription flow | 59 / 387 = 15.25% | 30 / 65 | 18.45 s | 2,003,271,680 bytes |

English word errors include recognition and spacing errors. Both outputs have
concatenated English words, and this development recording is insufficient to
establish a general improvement. The completed run denied network access,
reported memory pressure level 1 and consistent elapsed clocks. A planned
11-recording replay stopped during the second recording at pressure level 2,
after 16.36 seconds and sampled peak tree RSS of 1,974,779,904 bytes. The host
was also running Docker, whose backend was observed at approximately 5.9 GiB
RSS after the stop. No aggregate was calculated. The remaining recordings need
replay under suitable host conditions before comparing the complete set.

The script, manifest, result, score, and both logs are retained in
`.cache/evaluation/firered-shared-ascend-dev/`. The candidate binary SHA-256 is
`62db1f69231ac66c2c7c176cde89bfff9ddbc208c8fa18e50535323fe611b7a3`,
the script is `e5378a647b14d679a7f64ebcce4f9642e3f546d3be52f762749e4fc26e585b48`,
and the manifest is `ec9948859422a30fa8ddea8527defe7fc113a97cdd576910147eb236cbe8a619`.
The script starts at the first recording and overwrites its per-case logs and
outputs, so preserve those files when continuing the incomplete replay.

#### Continuation on shorter recordings (2026-12-17)

With host memory pressure back at level 1, the same binary and model were used
for remaining development recordings in ascending duration order. The previous
outputs and interrupted log were preserved. Three additional recordings
completed before the next run stopped at pressure level 2. Input audio and
reference fingerprints match the retained SDK reports for all four completed
recordings, including the earlier `spk12-ses1` run.

| Recording | Shared-flow CER errors | SDK CER errors | Reference characters | Shared / SDK English word errors |
| --- | ---: | ---: | ---: | ---: |
| spk12-ses1 | 59 | 63 | 387 | 30 / 34 of 65 |
| spk7-ses3 | 37 | 35 | 214 | 9 / 8 of 17 |
| spk7-ses2 | 33 | 34 | 354 | 9 / 9 of 62 |
| spk20-ses2 | 9 | 9 | 309 | 9 / 9 of 19 |
| Total | 138 | 141 | 1264 | 57 / 60 of 163 |

The complete paths differ in preprocessing and assembly. These four selected
development recordings cannot establish the 11-recording aggregate or an
independent acceptance result. The English measure includes recognition and
spacing errors. The `spk20-ses1` run stopped after 7.20 seconds at pressure
level 2, with sampled peak process-tree RSS 1,806,729,216 bytes. Its incomplete
output was not scored. The continuation script, manifest, per-case logs, scores
and resource records are in `.cache/evaluation/firered-shared-ascend-continued/`.
The script SHA-256 is `2dd152630a76f2cf097a17242a49034704d8b3ed8a90d01542173cc1b98edc04`.
It overwrites its per-case files if rerun, so preserve them before resuming.

#### Further continuation attempt (2026-12-17)

The seven unfinished recordings were scheduled in a new output directory,
preserving the earlier completed and interrupted files. The binary SHA-256
and complete input manifest matched the preceding continuation. The first
recording, `spk20-ses1`, reached the second of four transcription windows
before macOS memory pressure reached level 2. The resource guard stopped the
process after 13.41 seconds. Sampled peak process-tree RSS was 1,874,558,976
bytes. No complete result was produced or scored, and the four-recording
aggregate above remains unchanged. The same recording had also been stopped
by the guard in the preceding attempt. Memory pressure is host-wide, and this
observation does not establish the cause of the pressure or a safe lower-memory
configuration.

The developer-only FireRed decoder currently holds one Sherpa recognizer for
the transcription and creates an offline stream for each window. Further
evaluation needs a measured approach that reduces peak memory or a host state
with sufficient headroom, while retaining identical audio, windowing and
scoring for comparison. The new script, manifest, interrupted model log and
runner log are in `.cache/evaluation/firered-shared-ascend-remaining/`. Their
SHA-256 values are `e5ef850ce31db3075cfbdca85d71f86d5907d9ba30df8e2dc2c48eee9c892ce9`,
`ec9948859422a30fa8ddea8527defe7fc113a97cdd576910147eb236cbe8a619`,
`25a597ea8be4eeb9f188ba753fd5f70a1454f8e425e2be673dc9cacd10dcc4e9` and
`5063c9e8225a3cb28e2bf29b443f111d47b8dd210e000ded8677da574a5229a4`.

#### Shared FireRed single-thread memory screen (2026-12-17)

The developer-only shared-flow executable was rebuilt from the same source and
objects with FireRed CPU threads changed from four to one, including its
reported setting. Model weights, input, VAD and decoding settings were held
constant. On the already completed `spk7-ses3` recording, the one-thread and
four-thread outputs had identical text and segments, with CER 37/214 and
English word errors 9/17. Sampled peak process-tree RSS was 1,850,376,192
versus 1,985,871,872 bytes, and elapsed time was 22.50 versus 15.39 seconds.
These were separate sequential runs and do not establish sustained resource
behavior or equivalence for all recordings.

The one-thread candidate then completed `spk20-ses1`, which had twice stopped
under the four-thread shared-flow evaluation. Its shared-flow result had
27/266 character errors and 18/35 English word errors. The earlier four-thread
SDK path on matching audio and reference hashes had 32/266 and 18/35. The
paths differ in preprocessing and assembly, and the shared-flow thread comparison
above covers one other recording, so the difference cannot be attributed to
thread count. The completed one-thread run took 26.21 seconds, with sampled
peak RSS 1,988,427,776 bytes and pressure level 1. Including this result, five
shared-flow recordings total 165/1530 character errors and 75/198 English word
errors, against 173/1530 and 78/198 for the SDK paths. These are selected
development recordings, with one shared-flow recording run at one thread and
the other four at four threads, so this is not a uniform eleven-recording result.

The next recording, `spk7-ses1`, stopped at memory pressure level 2 after
17.33 seconds, with sampled peak RSS 2,201,911,296 bytes. No completed output
or score was included. The one-thread approach did not complete the remaining
set. The model remains a developer-only candidate, and the product configuration
was not changed. The candidate source, binary, run scripts, outputs, scores,
logs and manifest are in `.cache/evaluation/firered-shared-one-thread-screen/`.
The source and binary SHA-256 values are
`d30efe30c005d8b3f98e721dfd643641273c026fa87fd966891e77c6200391a1` and
`dde31a1085e9d46bce6f032e69d5c03cd1a06e1efb8802cf72a018b8fb608e13`.

### English word scoring on mixed speech (2026-12-17)

The evaluation report now includes `english_wer` and its insertion, deletion,
substitution and reference counts. It compares the chronological streams of
ASCII English words extracted from the reference and hypothesis. NFKC and case
folding apply, curly apostrophes become straight apostrophes, `[UNK]` markers
are removed, and standalone digits are excluded. The benchmark document fixes
the complete tokenization rules and limitations. A zero-word reference reports
its insertions and a null rate. This measure includes word-boundary errors,
while the existing CER removes spaces. It does not evaluate English words with
non-ASCII letters, speaker attribution, word timing or standalone numbers.
Unknown audio may produce hypothesis words that count as insertions.

Rescoring the retained 75.48-second ASCEND development example gives 46 / 68
English word errors (67.65%) for FireRed and 71 / 68 (104.41%) for the paired
Whisper path. These are the same differently configured paths and shared input
described below. The reference contains unknown markers. This is a development
screen with imperfect reference coverage, rather than an independent acceptance
result. The report is `.cache/evaluation/macos-english-word-metric/report.json`.
No model inference was rerun for this scoring change.

### English word scoring across ASCEND development recordings (2026-12-17)

The retained FireRed AED four-thread greedy and Whisper Turbo Metal outputs
were rescored on all 11 ASCEND mixed-language development recordings using the
English word measure above. All 22 hypothesis hashes matched their original
reports, and all reference hashes matched the frozen selection and the FireRed
report. No model inference was rerun. Full per-recording scores and input hashes
are in `.cache/evaluation/macos-ascend-english-word-comparison/report.json`.

| Complete path | English word errors | Mixed CER | Worst English recording |
| --- | ---: | ---: | --- |
| FireRed AED greedy | 415 / 839 = 49.46% | 868 / 6361 = 13.65% | spk12-ses4, 124 / 169 = 73.37% |
| Whisper Turbo Metal | 357 / 839 = 42.55% | 1524 / 6361 = 23.96% | spk7-ses1, 71 / 68 = 104.41% |

FireRed has fewer English word errors on three recordings, Whisper on eight.
FireRed's text includes missing English word boundaries and Whisper has other
recognition errors, including insertions. The paths differ in model, execution
hardware, windows, history and retry policy, so this is a comparison of complete
pipelines. Reference `[UNK]` regions and the English-only tokenization limit
the interpretation. These are synthetic replays of development clips, not
independent acceptance or real-meeting results. The historical width-three
beam report contains aggregate scores and output hashes but the per-window
hypotheses are unavailable locally, so its English score cannot be recovered
from that report. Attempts to retrieve the pinned source and runtime headers
through the local proxy failed during TLS connection on 2026-12-17.

### Qwen3 0.6B word-spacing screen (2026-12-17)

A local Qwen3 0.6B Q8_0 model was asked to insert spaces into five long
uppercase runs from the retained `ascend-spk7-ses1-mixed-dev` FireRed SDK
output. Five intact single English words served as controls. Inputs and
candidates, exact scripts, model tags, server logs and resource observations
are retained under `.cache/evaluation/macos-word-spacing-qwen-screen/` and
`.cache/evaluation/macos-word-spacing-qwen-examples/`. The pinned GGUF hash is
`9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031`.
Ollama 0.11.8 served the model on isolated loopback port 11435, with outbound
network access denied except loopback. Sampling used a fixed seed, temperature
zero and a 160-token output budget. System memory pressure peaked at level 1.
The sampled server-process-tree RSS peaked at 1,080,754,176 bytes in the first
run and 1,091,796,992 bytes in the second. These are sampled process figures,
not total GPU or system memory.

The first prompt requested uppercase output and exact letter preservation.
All ten responses began with an empty `<think>` block and were rejected by the
strict output check. Four of the five target runs were otherwise unchanged and
one split many individual letters. A second prompt added three demonstrations
and the experiment removed only the exact empty thinking block before checking
that the result consisted of uppercase letters and spaces and reconstructed the
input after removing spaces. Two target outputs remained unchanged and three
changed letters, so all three changes were rejected. All five control words
remained unchanged after removing the empty block. Applying the accepted outputs
to the original transcript made zero changes in each run, leaving English word
errors at 46 / 68. The character-preservation guard alone cannot detect a wrong
word split, and this small test does not establish correction precision.

This candidate is not enabled in the product. These runs evaluate text-only
spacing on one development recording, not the audio or a representative
acceptance set. Inference times include cold and warm requests and are retained
per input. Future candidates need a broader independently annotated set with
correct single-word controls and word-boundary and content error measurements.

### FireRed English word boundaries (2026-12-17)

Inspected the retained SDK results for all 11 ASCEND development recordings
from `.cache/evaluation/macos-firered-sdk-ort116-threads4-ascend-dev/`. In all
60 windows, concatenating the returned token strings and trimming surrounding
whitespace reproduced the SDK text exactly. In `ascend-spk7-ses1-mixed-dev`,
the text `REALISVERYBEAUTIFUL` is represented by ` RE`, `AL`, `IS`, `VERY`,
`BE`, `AUT`, `IF`, `UL`. Other tokens also represent subword pieces, so inserting
spaces between tokens would corrupt words. The returned token strings do not
provide the missing boundaries for this example. The model output itself may
also contain recognition errors, so choosing English word breaks from spelling
alone would require an independently evaluated language model or decoder change.

This inspection used retained results from the earlier native candidate, rather
than rerunning inference. It identifies the available SDK evidence, not the
internal cause of missing boundary tokens. A future remedy must be compared
against manually transcribed word boundaries and content on multiple recordings,
including cases where splitting a valid word would introduce an error.

### Native candidate timings and window studies

Native candidate JSON also records model-load time and per-window decode time
using a monotonic clock. A window timing includes stream creation, waveform
acceptance, decoding, and result retrieval; it excludes VAD, model loading,
output serialization, and any wait for live audio. The outer runner still
measures complete process elapsed time and sampled memory. These timings alone
do not prove live first-text latency or contention between two active models.

The excluded `firered_aed_gap_candidate` isolates another AED behavior: it
restarts decoding at the midpoint of VAD gaps of at least 1.5 seconds inside
each baseline window. All parent-window audio is retained exactly once, short
isolated speech remains, and the 26-second maximum is unchanged. It uses only
detected audio pauses, not human reference boundaries. JSON records
`window_policy=vad_gap_split` and the gap threshold; native tests cover coverage,
short speech, and a pause exactly on an existing window boundary.

The excluded `firered_aed_restart_candidate` removes obsolete baseline cuts
inside contiguous audio before applying the same long-gap rule. Each resulting
span gets a fresh 26-second budget; longer spans use balanced subdivision and
prefer detected pauses after 18 seconds. It retains the same union of audio,
including real short speech, and does not fill excluded silence. This addresses
an observed FLEURS sentence split into a long part and an artificial two-second
tail after a preceding pause. JSON records `window_policy=vad_gap_restart`.
Native tests verify coverage, ownership, maximum duration, and short-tail
behavior. Text accuracy must still be measured separately.

### Native AED Beam Experiment

On macOS, setting the developer CMake path `ASR_EVALUATION_ONNX_INCLUDE_DIR`
to the pinned ONNX Runtime 1.28.2 headers enables the excluded targets
`firered_aed_beam1_candidate` and `firered_aed_beam3_candidate`. They use the
existing native model and feature extractor directly; no Python runtime is
added to transcription. They are not installed or selected by the product.
Use the existing evaluator's `--candidate firered-aed --no-speakers` adapter.

The implementation follows FireRedASR2S's beam pruning and final GNMT length
normalization, keeping completed hypotheses without accumulating extra EOS
penalties. Width three uses the upstream example's smoothing 1.25 and length
penalty 0.6; width one uses smoothing 1 and penalty 0 to verify greedy parity.
The candidates keep baseline VAD, gap splitting, CPU four-thread inference,
eight tokens per second, and the same decoder capacity. Branches are evaluated
sequentially and share completed cache states. No repetition is removed or
invented; the selected hypothesis must terminate before the generation limit.
Invalid logits, unknown tokens, and unfinished output fail the run. JSON records
the search profile; raw output bypasses the SDK's invalid-UTF-8 removal step.
Terminology bias and acoustic alignment remain unavailable.

The native `token_beam` test checks recovery of a better complete path from a
weaker first token, cache-parent selection, finished-path retention, legitimate
repeats, length normalization, incomplete output, and invalid/large logits.
These tests establish search behavior, not speech accuracy.

Two further excluded width-three targets isolate follow-up comparisons.
`firered_aed_beam3_restart_candidate` uses the existing restart window planner
with the same int8 weights and search profile. `firered_aed_beam3_fp32_candidate`
retains gap splitting and loads `encoder.onnx`, `encoder.weights`, and
`decoder.onnx` from the separately pinned unquantized export. Its JSON uses
the distinct non-int8 model identity. Neither target enables leveling or changes
product defaults. Build success is not an accuracy or memory qualification.
The FP32 target requires the distinct evaluator adapter
`--candidate firered-aed-fp32 --no-speakers`; its model identity cannot be
interchanged with the int8 adapter. Both use the same generation-limit guards.

The separate `firered_aed_beam3_level_candidate` keeps width-three decoding
and adds FFmpeg's `dynaudnorm=f=500:g=31:p=0.95:m=10` during audio conversion.
It uses the existing FFmpeg dependency, caps amplification at 10x, and records
the filter in JSON. `vad_level_candidate` isolates coverage with the same
filter. This is an offline, noncausal experiment with a 31-frame smoothing
window, not a live frontend or a product default. Original fixture audio and
references remain unchanged. The initial environment uses FFmpeg 7.1.1;
noise controls and complete text comparisons are required before adoption.
