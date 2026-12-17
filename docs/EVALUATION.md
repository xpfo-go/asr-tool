# Public Evaluation

This repository keeps developer-only public evaluations for local ASR and
speaker diarization. Data, models, generated transcripts, and reports stay in
the ignored `.cache/evaluation/` directory. The current acceptance thresholds
and test coverage are tracked in the
[product goals](01-requirements/02-product-goals.md),
[Benchmark plan](04-testing/04-benchmark.md) and [project status](STATUS.md).

The October 2026 RC reports below document the prerelease candidate and its
frozen inputs. The local meeting follow-up and its stage regression are in
[ACCURACY-2026-10-16.md](ACCURACY-2026-10-16.md).

## RC Meeting Acceptance (2026-10-16)

The unchanged product candidate processed all three reserved full meetings,
101.57 minutes, with network denied, no prompt, automatic language selection,
Turbo q8, ERes2Net, and acoustic timestamps. Results include overlap at zero
collar; unknown assignments remain in the denominator.

| Reserved recording | Text error | Raw DER | Attributed DER | Speaker text error including unknown |
|---|---:|---:|---:|---:|
| AliMeeting R8003 | CER 40.12% | 21.44% | 46.09% | CER 66.14% |
| AliMeeting R8008 | CER 84.76% | 24.53% | 83.29% | CER 90.20% |
| AMI EN2002b | Chronological WER 39.99% | 35.99% | 61.56% | WER 86.40% |

Reference-weighted Mandarin CER is **60.98%**, raw DER **23.01%**, and
attributed DER **65.03%**. The worst Mandarin recording is retained, not dropped.
Chronological WER is this project's regression metric, not an overlap-aware
leaderboard score. The speaker-text column uses the documented global
permutation and adds unattributed units; it is not interchangeable with DER.

Elapsed inference time totals 655.67 seconds; maximum sampled process-tree RSS
is 1.49 GiB, excluding ANE/driver memory. Memory pressure remained normal and
both elapsed clocks agreed. These are file-mode observations. Build/tooling
checks also ran on this host, so this is not a controlled speed comparison.

Reports: `.cache/evaluation/v2.0.0-rc-meetings-acceptance/`, including the
manifest, per-recording JSON/logs, `report.json`, and `summary.json`.
Product executable SHA-256:
`f912f92c0140da26297f325c809bee2aac323ab367e5256dc5410bcdba297e8a`.
Manifest SHA-256:
`e6f55491fd37e78d4cf5b38d01c47d73d51fb89c4a912ba680ef0f847d5d0fef`.

This split was reserved before model selection and is now consumed. No
thresholds, models, or segmentation were tuned on these results. Future tuning
on these recordings makes them development data and requires a new acceptance
split. Private meeting validation remains paused for **v2.0.0-rc**.

## RC Mixed-Language Acceptance (2026-10-16)

All seven reserved ASCEND speaker/session groups completed in file mode with
the same product binary, models, audio frontend, decoding settings, and scoring
sources as recorded in their manifests. These are 373 human-labelled clips,
32.25 replay minutes including silent gaps; no speaker accuracy is inferred.

| Group | CER | Character errors / reference characters |
|---|---:|---:|
| spk17-ses1 | 31.18% | 106 / 340 |
| spk17-ses2 | 50.32% | 158 / 314 |
| spk17-ses3 | 22.14% | 263 / 1188 |
| spk17-ses4 | 16.25% | 222 / 1366 |
| spk3-ses1 | 11.78% | 392 / 3327 |
| spk3-ses2 | 9.01% | 105 / 1165 |
| spk3-ses3 | 10.10% | 194 / 1920 |
| Reference-weighted total | **14.97%** | **1440 / 9620** |

The 50.32% worst group remains a substantial product limitation. This is a
different split from the 24.34% development result; the difference is not an
accuracy improvement attributable to the release.

The first run stopped during spk17-ses3 when macOS reported elevated memory
pressure (level 2). It produced no score for that incomplete case. After pressure
returned to normal, the five remaining groups ran with unchanged settings;
the two already completed groups were not rerun. Completed reports contain each
reserved case exactly once. Successful inference totaled 133.63 seconds, with
1.07 GiB maximum sampled process-tree RSS and consistent elapsed clocks. This
runtime total excludes the aborted attempt; the interruption is not erased.

Reports and logs are retained under `.cache/evaluation/`:
`v2.0.0-rc-mixed-acceptance`, `v2.0.0-rc-mixed-remaining17`, and
`v2.0.0-rc-mixed-remaining3`. Cross-report executable, model, frontend, settings,
and scoring fingerprints were checked before aggregation. These reserved groups
are now consumed, just like the meeting split; no tuning followed the scores.

## Data

The evaluator downloads fixed public sources only when explicitly requested:

- AMI meeting audio and manual word annotations, CC BY 4.0.
- AliMeeting far-field meeting audio and official manual TextGrids, CC BY-SA 4.0.
- ASCEND spontaneous Chinese-English clips with original human transcripts,
  CC BY-SA 4.0. Do not substitute ASR-rewritten `ASCEND_CLEAN` references.
- Google FLEURS official Mandarin validation recordings and human read-speech
  transcripts, CC BY 4.0.

Source URLs, commit/revision identifiers, SHA-256 checksums, selected intervals,
and attribution are recorded in `tests/evaluation/evaluate.py` and each prepared
case's `reference.json`. Only one physical far-field microphone channel is
selected; headset/near-field audio and multi-channel beamforming are not used.
Official AliMeeting utterance boundaries are not word timestamps.

All four old five-minute cases are `dev-regression`, even if their legacy
folder names contain `holdout` or `blind`. They have already informed tuning.
Full AMI ES2004b and TS3003b are development cases; EN2002b is reserved for
acceptance with different speakers. These three recordings total 105.7 minutes.
The official AliMeeting selection is declared in `fixtures.py` before inference:
R8003 and R8008 are reserved; R8001, R8007, and R8009 stay in development.
Preparation rejects development/acceptance speaker leakage, including the old
Chinese snippet. Selection manifests pin every prepared reference checksum.
Eight full AliMeeting recordings total 252.3 minutes. Together with full AMI,
the frozen meeting selection contains 11 recordings and 358.0 minutes.

ASCEND uses revision `737e9800ae31be9932ba8464c80366559bd28424` and every
human-labelled mixed-language clip in its official validation/test sources.
Validation speakers 7, 12, and 20 are development; test speakers 3 and 17 are
reserved for acceptance. The 586 clips are replayed in 18 original
speaker/session groups, with a one-second silent gap between unchanged clips.
Development has 213 clips (15.65 minutes of original speech); acceptance has
373 clips (25.92 minutes). Replay duration including gaps is 51.63 minutes.
These are synthetic replay sequences, not continuous meetings or the official
ASCEND leaderboard protocol. They require `--no-speakers` and cannot establish
diarization quality, clear-Mandarin accuracy, or meeting accuracy.

FLEURS uses revision `70bb2e84b976b7e960aa89f1c648e09c59f894dd`, locale
`cmn_hans_cn`, and all 409 official validation clips. It preserves
`raw_transcription`, including numbers and original wording. Sorting by clip
filename and grouping 24 unchanged clips with one-second gaps creates 18
development replays: 76.27 minutes of original audio, 83.38 minutes with gaps.
The source SHA-256 is
`18698ffdd46c36c54af641821684d3f0313a7b64e0a49615597ec61a98f2b57e`;
this run used the checksum-identical `hf-mirror.com` transport. FLEURS supplies
no speaker IDs; speaker disjointness is not verified and there are no reserved
FLEURS acceptance cases. These replays require `--no-speakers`. They measure
Mandarin read-speech, not continuous meetings, diarization, or the official
clip-by-clip FLEURS protocol. Duplicate sentence IDs are valid; duplicate audio
filenames, missing human text, and inconsistent sample counts are rejected.

Public benchmarks may have been in a model's training data. "Acceptance" here
means not used for this project's tuning, not a claim of unseen training data.

Prepare the Python environment and fixtures:

```bash
python3 -m venv .cache/evaluation/venv
.cache/evaluation/venv/bin/pip install -r tests/evaluation/requirements.txt
.cache/evaluation/venv/bin/python tests/evaluation/evaluate.py prepare --corpus ami --download
.cache/evaluation/venv/bin/python tests/evaluation/evaluate.py prepare --corpus ami-expanded --download
.cache/evaluation/venv/bin/python tests/evaluation/evaluate.py prepare --corpus ali --download
.cache/evaluation/venv/bin/python tests/evaluation/evaluate.py prepare --corpus ali-manual --download
.cache/evaluation/venv/bin/python tests/evaluation/evaluate.py prepare --corpus ascend-mixed --download
.cache/evaluation/venv/bin/python tests/evaluation/evaluate.py prepare --corpus fleurs-mandarin --download
.cache/evaluation/venv/bin/python tests/evaluation/evaluate.py prepare --corpus nonspeech-controls
```

Downloads are explicit and checksum-verified. A failed transfer preserves its
partial file; invoke preparation again to resume. Do not use automatic curl
retries that can truncate the original partial on timeout.

Run development only, with network access denied to the tested binary:

```bash
.cache/evaluation/venv/bin/python tests/evaluation/evaluate.py run \
  --binary build-meeting/asr-tool \
  --label local-public-dev \
  --cases 'ami-*-full-dev' \
  --deny-network
```

Normal transcription never downloads models. The evaluator uses public data
only during the explicit `prepare --download` step; model files remain in the
user's local cache.

`--model-dir` isolates candidates without changing product defaults. The
manifest fingerprints all model/CoreML files (including directory symlinks),
the binary, references, scoring source and packages, requested prompt, and
speaker mode. Incomplete downloads are rejected. The runner revalidates the
binary, models, audio, and references after every case and refuses mixed-version
results under one label. Network denial is enforced with macOS `sandbox-exec`;
other platforms are not represented as network-denied runs by this runner.

An explicit `--cases` selection is important: the default `*` can include
reserved cases and is rejected if it mixes development and acceptance. Reserved
cases require `--acceptance`; a run must contain only that split. Expanded case
references are checked against their frozen selection manifest before execution.
Do not evaluate acceptance while selecting models or tuning.

New ASR and VAD manifests also record the resolved FFmpeg executable, its
SHA-256, and full `-version` output (including library versions). These are
checked again after each case, before scoring. A changed frontend rejects the
run and requires a new label. This is especially relevant for audio-filter
experiments. It is not a hash of every dynamically loaded library. Older
reports remain unchanged and lack this additional frontend fingerprint.

New ASR runs record a fixed 8 GiB sampled process-tree RSS budget in the
manifest and resource report. The runner terminates the process group at the
first sample exceeding that budget, retaining the observed bytes and limit in
the log; a failed case receives no accuracy report. Sampling every 50 ms is
not an OS-enforced allocation limit and excludes driver/ANE allocations.
On macOS, the runner also samples host memory pressure once per second and
terminates when it reaches warning (2) or critical (4), even below the RSS
budget. Successful reports retain the highest level and number of samples.
An unavailable pressure reading fails the monitored run rather than declaring
it normal. This is a shared-host measurement, not proof the candidate alone
caused pressure. These developer guards add no product CLI option.

## Metrics

- `CER` and `chronological_wer` compare the complete recognized text with the
  public reference, ordered by word start time. Concurrent words have an
  arbitrary order; this is a regression metric, not a standard ASR leaderboard
  comparison or a speaker-attributed text score.
- `speaker_text` uses meeteval cpWER and character-token cpCER with one global
  speaker permutation per full recording. It reports assigned-text errors,
  substitutions/deletions/insertions, merged/split speakers, and unattributed
  text units. Unknown text cannot freely match a reference speaker. The
  supplementary `error_rate_including_unattributed` also counts its emitted
  units as insertions; it is conservative and is not standard cpWER. This
  supplementary score is the summary's `speaker_text_wer/cer.error_rate`;
  `assigned_cp_error_rate` is reported separately. Neither hides abstentions.
- `DER` and `JER` measure speaker diarization. Speaker IDs are permuted by the
  metric, so anonymous label names are not penalized. Unknown speaker output is
  counted as missed speech, not removed from scoring.
- The report contains both `raw_diarization` and `attributed_timeline` when
  available. The former evaluates the standalone speaker timeline;
  `attributed_timeline` evaluates the speaker labels attached to ASR segments.
- `review_reasons` counts uncertainty signals such as approximate timing,
  overlap, low ASR confidence, repetition, and uncertain speakers. It is a
  review workload signal, not an error rate.
- `review_seconds`, `unattributed_seconds`, and reference `overlap_seconds`
  report duration rather than just segment counts. Per-domain summaries use
  reference-unit weighting and report worst-case text and speaker errors.
- `corrections` separates beneficial, harmful, neutral, and unscored changes.
  A change crossing a manual utterance boundary is unscored rather than given
  fabricated word timing. Zero scored changes do not establish safe correction.
- `resources` includes elapsed time, sampled process-tree RSS, and macOS
  kernel peak process RSS. These do not include all driver/ANE allocations or
  prove acceptable system pressure. Concurrent downloads/other workloads are
  not an isolated latency benchmark.
  New runs retain both the outer monotonic duration and `/usr/bin/time` real
  duration, using the latter for elapsed time when available. A discrepancy
  exceeding the greater of one second or 1% marks timing inconsistent; missing
  independent timing is unchecked. Domain summaries list both kinds of cases.
  Such runs retain their accuracy scores but cannot establish latency gates.
- ASR segment `confidence` is a token score, not calibrated accuracy.
  `speaker_turns[].confidence` is an upstream silhouette score in `[-1, 1]`,
  or `-2` when no score was computed. Negative computed scores are treated as
  ambiguous during text attribution; `-2` does not indicate high confidence.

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

## Speaker Model Experiments

The excluded `diarization_candidate` target runs only the existing native
speaker pipeline, with CPU two-thread inference, 0.5 window shift, automatic
speaker count, clustering threshold 1.05, and the product's speaker-label
normalization. It accepts `segmentation.onnx` and `embedding.onnx` in an
isolated model directory. Use the evaluator with `--candidate diarization`,
without `--no-speakers` or a text prompt. All model files, audio, annotations,
binary, frontend, and settings are fingerprinted. Resource and offline guards
are shared with ASR runs. No voice embeddings are stored.

This mode reports raw DER only, including overlap and abstentions. It cannot
establish text, correction, or viewpoint-attribution accuracy. The baseline
screen on full R8001 (`diarization-base-parity-dev`) reproduces all 461 product
turn labels, with at most 0.5 ms timestamp differences due to the product's
JSON rounding. Raw DER is 35.1572% versus 35.1574%, with nine hypothesized
speakers. Runtime was 74.49 seconds, sampled peak RSS 0.43 GiB, and all pressure
samples were normal. Binary SHA-256:
`903f9cb0819f371424f94a5bedb57c44da5f48df16d2c8f8a536843358c906e9`.
This verifies the isolated driver before a model swap; it is not an accuracy
improvement. Product defaults and user installations remain unchanged.

Replacing only the embedding with ERes2NetV2 regressed this same full recording
(`diarization-eres2netv2-screen-dev`): raw DER **38.32%** versus **35.16%**.
Hypothesized speakers fell from nine to seven, but confusion increased from
361.41 to 433.54 speaker-seconds. Misses changed from 240.90 to 234.80 seconds
and false alarms from 118.14 to 116.98. A closer speaker count alone is not
better attribution. Runtime was 146.49 seconds, sampled peak RSS 0.70 GiB,
and all 140 pressure samples stayed normal. This fixed-threshold direct swap
is rejected; it does not rank every possible calibration of the new embedding.
No text or attributed-DER improvement is claimed.

An isolated native average-linkage probe also failed the same R8001 screen.
It recompiled the pinned sherpa `fast-clustering.cc` against its pinned
hclust-cpp (2026-02-25) and Eigen (5.0.1) headers, changing complete linkage to
the library's average linkage and preserving original distances for silhouette
computation. The speaker model, segmentation, and label normalization remained
unchanged. Thresholds 0.7 and 0.8 gave **39.32%** and **46.94%** DER, with 14
and 10 hypothesized speakers respectively, versus the 35.16% baseline.
Reports are `diarization-average070-screen-dev` and
`diarization-average080-screen-dev`; neither is adopted. Both timing clocks
agreed (73.32 / 72.15 seconds), with normal host pressure throughout.

Binary SHA-256 identities are
`172ab2f9a777232ebcc3bdaab7b2ba3bf077bedde24319e08271e3c8bffde6ef` and
`afe48e2b44f2c40519a8d1ac1eac6ab3e5933d02e1f656f9a4b7465ae77027bc`.
The patched clustering source SHA-256 is
`4daec6b07f67c8ea61eab162c535e2a8271bc3ee43a55dc306dadfac1324f5ab`.
A three-vector check distinguishes average from complete linkage, and a
two-cluster check verifies silhouette distances were not mutated. These
establish the probe's behavior, not production accuracy or a full threshold
calibration. Failed probes remain outside the build and product sources.

A separate spectral-clustering experiment follows WeSpeaker's
`wespeaker/diar/spectral_clusterer.py` at commit
`9fecd6cb4f47475d01761d87c826298dff4ef18c`: cosine affinity, nearest-neighbor
pruning (`p=0.01`), symmetric Laplacian, eigengap speaker count from 1 to 20,
and ten k-means initializations. The probe fixes the upstream's unspecified
random seed to 42. It reuses existing acoustic segmentation/embeddings, keeps
original distances for silhouette confidence, and does not supply the reference
speaker count. The Python clustering helper is an isolated evaluation child,
not a product runtime. Embeddings pass through local pipes and are not saved;
the child's memory and network denial are included in the measured process tree.
The helper lives in the fingerprinted experiment model directory. NumPy 2.2.6,
SciPy 1.15.3, and scikit-learn 1.9.1 are recorded in its run log.

The full R8001 screen (`diarization-spectral-screen-dev`) improved raw DER from
**35.16% to 24.12%**, with four hypothesized speakers. Misses were 235.34,
false alarms 117.07, and confusion 141.86 speaker-seconds; baseline confusion
was 361.41. Runtime was 74.19 seconds with consistent clocks, peak process-tree
RSS 0.62 GiB, and 71 normal host-pressure samples. This remains above the 15%
gate and says nothing about text attribution. The complete eight-meeting run
finished with the same frozen profile: Chinese weighted DER **21.35%** versus
**28.37%** baseline, but English regressed to **30.38%** from **19.47%**.
TS3003b was split into seven speakers and regressed from 17.43% to 47.20%.
The profile is rejected as a universal default.

Probe binary SHA-256:
`540204fbf799caa1489ddcdecfd377b3264cc42ca47957d9b673f33338ed1784`;
native adapter source:
`b572c7549a7211466b310e701857daa737a0a5b182cd7361686ad794591de457`;
Python helper:
`36e0c7d3ba6154db59429b1d7a087f75eb539cff88e5bd461cf99c0545cbc9b2`.
A synthetic three-cluster check matched the pinned upstream's partition and
verified deterministic pipe transport under network denial.

### Native Spectral Candidates

`diarization_spectral_candidate` removes the Python child and uses pinned Eigen
5.0.1, deterministic C++ k-means++ (seed 42, ten starts, 300 iterations), and
unmodified cosine distances for confidence. It keeps the WeSpeaker neighbor
recipe and estimates 1-20 speakers from the Laplacian eigengap. Equal similarities
use an index tie-break, normalization is double precision, and initialization
differs from scikit-learn; identical labels are not assumed. Empty speech stays
empty; identical embeddings stay one cluster; invalid/zero embeddings and more
than 4096 embeddings fail explicitly. Embeddings are not written to disk.

`diarization_nme_candidate` instead selects the neighbor count automatically
using normalized maximum eigengap analysis. The fixed search uses up to 30
counts within 15% of the embedding count, with a 512-row subsampling target.
The final graph and speaker count use all embeddings. Compared with the NeMo
reference, it chooses the first connected searched graph (or the largest if
none connects), recomputes count on the full graph, and uses this project's
deterministic k-means. It does not use reference speaker counts, languages,
transcripts, or recording-specific parameters.

Both are excluded developer targets with a macOS static-library adapter. They
replace only clustering inside the pinned sherpa pipeline; acoustic segmentation,
embedding weights, normalization of final speakers, and scoring stay unchanged.
Normal builds, installation, and the user CLI do not select either candidate.
Example (after preparing the existing model/data fixtures):

```sh
cmake -S . -B build-meeting -DASR_BUILD_SPECTRAL_EXPERIMENT=ON
cmake --build build-meeting --target diarization_spectral_candidate diarization_nme_candidate spectral_clustering_test -j 2
ctest --test-dir build-meeting -R spectral_clustering --output-on-failure
.cache/evaluation/venv/bin/python tests/evaluation/evaluate.py run \
  --binary build-meeting/diarization_nme_candidate \
  --model-dir .cache/evaluation/models/diarization-base --candidate diarization \
  --cases '*-full-dev' --deny-network --label diarization-native-nme-full-dev
```

The synthetic suite checks empty/short input, invalid dimensions and embeddings,
determinism, speaker-label permutation, original-distance confidence, and a
documented graph limitation. On a three-group fixture with small directional
perturbations, both the Python reference and fixed-neighbor native algorithm
estimate 12 groups; automatic neighbor selection recovers three. This is an
algorithm regression fixture, not evidence of meeting accuracy.

Complete native development results (zero collar, overlap and unknown speakers
included; lower is better):

| Recording | Product baseline DER | Native fixed neighbors | Native automatic neighbors | Acoustic quality selection |
|---|---:|---:|---:|---:|
| Ali R8001_M8004 | 35.16% | 25.75% | 25.89% | 25.75% |
| Ali R8007_M8010 | 41.36% | 35.20% | 35.36% | 35.20% |
| Ali R8007_M8011 | 28.88% | 23.44% | 23.43% | 23.44% |
| Ali R8009_M8018 | 15.26% | 14.08% | 13.82% | 14.08% |
| Ali R8009_M8019 | 23.54% | 10.70% | 10.70% | 10.70% |
| Ali R8009_M8020 | 13.88% | 8.27% | 8.27% | 8.27% |
| AMI ES2004b | 21.13% | 16.59% | 16.66% | 16.59% |
| AMI TS3003b | 17.43% | 47.53% | 43.78% | 17.43% |
| Chinese weighted | 28.37% | 21.54% | 21.56% | 21.54% |
| English weighted | 19.47% | 30.48% | 28.84% | 16.96% |

The runs cover 256.44 minutes of original public recordings. Both native
candidates completed with inference network denied, normal host memory pressure,
and peak sampled process-tree RSS below 0.51 GiB. Results live under
`diarization-native-spectral-full-v2-dev` and `diarization-native-nme-full-dev`.
The earlier native fixed-neighbor invocation was interrupted after a synthetic
test failed and has no complete score. Its failure led to the documented
reference-algorithm limitation above; it is not mixed into the completed run.
Neither complete candidate passes the 15% gate or qualifies as a universal
replacement. No ASR or speaker-attributed-text improvement is claimed.

A model-only comparison using the existing WeSpeaker embedding with the native
automatic-neighbor candidate regressed the two English meetings to 31.68%
and 55.03% DER (weighted 42.17%). The corresponding ERes2Net scores were 16.66%
and 43.78%. `diarization-native-nme-wespeaker-english-dev` retains the complete
offline reports; this model swap is rejected.

`diarization_hybrid_candidate` compares fixed-neighbor spectral clustering with
the original complete-linkage threshold (1.05). It selects the partition with
the higher mean original-distance silhouette, preferring complete linkage on
ties. Both partitions label the same complete set of embeddings. The
score is an acoustic diagnostic, not a calibrated probability or a substitute
for evaluation. The complete-linkage branch retains its original unconstrained
speaker count; the 20-speaker limit belongs only to the spectral branch. In the
first hybrid reports this field was named `max_speakers`; subsequent binaries
name it `spectral_max_speakers` to make the distinction explicit. This metadata
rename does not change decoding or the recorded hypotheses.

The complete TS3003b screen selected complete linkage (mean silhouette 0.3411
versus 0.2020) and reproduced baseline DER at 17.43%, avoiding the 47.53%
spectral regression. This screen motivated the full eight-recording comparison;
it does not establish the selection rule's reliability on unseen recordings.

The full comparison is complete in `diarization-native-hybrid-full-dev`.
Acoustic quality selection chose spectral clustering for six Chinese meetings
and ES2004b, and complete linkage for TS3003b. Chinese weighted DER is **21.54%**
and English **16.96%**, with seven recordings improving and TS3003b effectively
unchanged from baseline (sub-millisecond output rounding). No recording-specific
choice was supplied. All inference ran with network denied and normal host
memory pressure; peak sampled RSS was **0.50 GiB**. The tested binary is preserved
as `candidate-macos-arm64` beside the report, SHA-256
`e8f78ef74942a9ae5cb5a591da72ea6e29520eb8ef472bcddd7aef35ac3281bf`.

This is the strongest complete native clustering comparison so far, but the
35.20% worst recording and both domain averages still miss the 15% gate. The
rule was designed after inspecting development failures, so this is development
evidence only. Product defaults remain unchanged; reserved and private recordings
are not used. ASR text, text-to-speaker alignment, and live transcription need
their own subsequent validation. Seven native tests, 59 Python tests, the new
clustering/mask sanitizer checks, and temporary build/install validation pass.

### Boundary And Overlap Probes

`diarization_nme_turns_candidate` changes only the minimum on/off durations from
0.2/0.3 seconds to 0.1/0.1 seconds. On complete R8007_M8010, DER changed from
35.36% to 35.25%: false alarms fell from 90.81 to 83.88 speaker-seconds, but
misses rose from 619.00 to 620.76. The small net change does not address the
main failure or justify a product change.

`diarization_nme_overlap_candidate` tests a different failure mode: sherpa drops
a local speaker when fewer than ten non-overlapping frames remain for its
embedding. The candidate restores that speaker's original mask only if it
contains at least ten frames; all other masks and clustering settings stay
unchanged. This follows pyannote's clean-mask/full-mask fallback pattern, using
the pinned native extractor's existing ten-frame requirement. It is not voice
separation: mixed voice embeddings may increase confusion.

This target requires the existing ONNX header option as well as the spectral
option. It uses hash-pinned Kaldi/OpenFst headers matching the linked runtime
and a generated copy of sherpa's diarization header. The original dependency
is unchanged, and CMake rejects an unexpected source hash before applying the
single call-site change. Mask tests cover clean speech, overlap-only speech,
insufficient speech, empty input, and repeated application.

The complete R8007_M8010 overlap screen restored 268 local speaker masks
(691 to 959 embeddings), but DER regressed from 35.36% to 37.09%. Misses rose
from 619.00 to 622.54 speaker-seconds and confusion from 440.01 to 492.50;
estimated speakers increased from four to five. The probe is rejected. It
demonstrates why retaining mixed embeddings is not a substitute for separating
overlapping voices. The source change remains isolated from the product.

Two additional overlap probes remain developer-only. `powerset_decode` replaces
the segmentation model's per-frame winning-class argmax with a softmax marginal
decision constrained to the same single/two-speaker powerset. On the difficult
R8007_M8010 screen it produced 35.19% DER versus 35.20% for the hybrid baseline,
with more missed speech, so the change is rejected. `diarization_hybrid_dense_candidate`
reduces the segmentation window shift from 50% to 25%. It reduced that screen to
34.08% DER, but increased elapsed time from about 65 seconds to 130 seconds for
the 30.9-minute recording and did not approach the 15% gate. It remains an
evaluation candidate until cross-recording quality and sustained throughput are
shown.

`diarization_hybrid_constrained_candidate` applies a joint cosine-centroid
assignment to local speakers after clustering, ensuring distinct local voices do
not greedily collide on one global centroid when enough clusters exist. The
eight-recording run completed offline with a peak sampled process-tree RSS of
about 0.51 GiB. It scored 21.53% weighted Chinese DER and 17.82% weighted
English DER; the Chinese result was effectively tied with hybrid, while English
regressed from 16.96%. It is rejected. The assignment uses acoustic embeddings
only and emits an abstention when a local window has fewer global clusters.
The generated pipeline overrides are excluded from normal builds and installation.

## Speech Coverage Experiments

The excluded `vad_candidate` target compares GGML Silero and native sherpa-onnx
ONNX Silero without ASR. `vad.py` reports detector and planned-window recall,
missed speech, and non-speech coverage. Speech is the union of manual intervals,
not the sum of concurrent speaker durations. Example:

```bash
cmake --build build-meeting --target vad_candidate -j 6
.cache/evaluation/venv/bin/python tests/evaluation/vad.py \
  --binary build-meeting/vad_candidate \
  --model /absolute/path/to/ggml-silero-v6.2.0.bin --backend whisper \
  --threshold 0.3 --cases 'ali-*-full-dev' \
  --label vad-coverage-dev --deny-network
```

Thresholds belong to developer probes only. The product still uses 0.5.
`whisper_vad_candidate` runs the full product pipeline with a compile-time 0.3
threshold and records it in `decoding_settings.vad_threshold`. Neither probe is
installed. New run labels are required when the binary or model changes.

The excluded `whisper_no_history_candidate` isolates removal of the previous
window's recognized-text prompt. User terminology from `-p`, language selection,
VAD, windows, and correction rules remain unchanged. JSON now records
`decoding_settings.history_prompt` for both this candidate and normal Whisper
runs. The product default is `true`; no new CLI option or configuration file
is added.

Planned-window speech recall on the complete development recordings:

| Recording | GGML v6.2, 0.5 | ONNX v5, 0.5 | GGML v6.2, 0.3 | GGML v6.2, 0.15 |
|---|---:|---:|---:|---:|
| Ali R8001_M8004_MS801 | 84.50% | 93.54% | 94.14% | 99.54% |
| Ali R8007_M8010_MS803 | 100% | 100% | 100% | 100% |
| Ali R8007_M8011_MS806 | 100% | 100% | 100% | 100% |
| Ali R8009_M8018_MS809 | about 100% | about 100% | about 100% | about 100% |
| Ali R8009_M8019_MS810 | 99.26% | 98.60% | 99.76% | 99.81% |
| Ali R8009_M8020_MS810 | about 100% | 100% | about 100% | 100% |
| AMI ES2004b | 97.14% | 95.33% | 98.08% | 98.52% |
| AMI TS3003b | 95.63% | 93.81% | 98.79% | 99.00% |

Lowering the threshold also includes more non-speech; at 0.15, planned windows
cover 64.11% and 64.67% of annotated non-speech in the two AMI recordings.
ONNX v5 improves the quiet R8001 recording but regresses English recall. The
same-version ONNX v6.2 detector is not a universal improvement either. These
are coverage scores, not ASR or speaker-accuracy gains. R8007 has high text
error despite essentially complete audio coverage, so VAD alone cannot fix it.

`nonspeech-controls` generates four deterministic 60-second fixtures: silence,
Gaussian white noise at RMS 0.005 and 0.05, and a 5274 Hz sine wave at amplitude
0.2. NumPy PCG64 seed 20261015, generator version, and fixture hashes are recorded.
Their empty references are known by construction, not pseudo-labels. Evaluate
with `--cases 'control-*-dev' --no-speakers`; emitted text counts as insertions,
not a zero error rate with an empty denominator. These controls are not a public
human corpus and cannot establish speech-recognition accuracy or real-noise
robustness.

All four controls produced zero detected/planned speech at GGML thresholds
0.5, 0.3, and 0.15 (`vad-controls-th05-dev`, `vad-controls-th03-dev`, and
`vad-controls-th015-dev`). This is a detector result; the complete application
control runs are recorded separately below. Real room noise, music, and
non-speech vocalizations are not represented by these four signals.

Complete application runs with network denied also emitted zero segments and
zero inserted characters/words on all four controls, at both the product's 0.5
threshold and the 0.3 candidate. Reports are in `nonspeech-baseline-v2-dev` and
`nonspeech-th03-v2-dev`. Empty-reference error rates remain undefined; insertion
counts, not a fabricated 0% CER, establish this limited control result. The
original baseline label failed in the scorer on a null reference language;
a regression test and fallback domain fix precede both version-2 runs.

## Current local result

The current macOS Apple Silicon run uses whisper.cpp `large-v3-turbo-q8`,
sherpa-onnx `v1.13.8`, Pyannote segmentation-3-0, and the local ERes2Net
speaker model, with acoustic token alignment. On 2026-10-15 the four fixed
300-second cases produced these results with network access denied:

| Case | Language | Attributed DER | Raw DER | WER | CER |
|---|---:|---:|---:|---:|---:|
| AMI ES2004c holdout | English | 28.70% | 22.26% | 22.01% | 16.69% |
| AMI TS3003a dev | English | 27.40% | 11.73% | 31.36% | 22.54% |
| AMI IS1009a blind | English | 57.67% | 37.68% | 31.79% | 23.91% |
| AliMeeting R8002 holdout | Chinese | 52.06% | 26.57% | not scored | not scored |

Local report: `.cache/evaluation/final-local/report.json`. All four cases use
binary SHA-256 `cf15bae235a788fdaaefea504f8b7bf51ee0e2bcb8106c888772a0ad4dc57dd6`.
The evaluator rejects a binary change during a run. Fixtures and detailed
outputs remain local; source checksums are in the evaluator. Each case took
35-49 seconds on an Apple M2 Pro while another meeting transcription was
running, so these timings are not an isolated performance benchmark.

These are one-machine regression observations, not product guarantees. The
Chinese fixture has no word reference in the public slice used here. Attributed
DER includes abstentions: overlapping speech, uncertain clusters, missing ASR
coverage, and uncertain alignment all contribute missed speaker time. A low
raw DER therefore does not establish correct attribution of the actual text.

The expanded Turbo development baseline completed two full AMI recordings on
2026-10-15 with network denied and unchanged decoding behavior:

| Full recording | Minutes | WER | Raw DER | Attributed DER |
|---|---:|---:|---:|---:|
| ES2004b | 39.09 | 26.75% | 21.13% | 35.64% |
| TS3003b | 36.84 | 30.67% | 17.43% | 33.75% |
| Weighted total | 75.93 | 28.38% | 19.47% | 34.79% |

Local reports: `.cache/evaluation/expanded-turbo-dev/`. Binary SHA-256:
`d9dd6d4657ffadbf9daec8f3d9c6280251ed93725f5a9e33b89f0c4c1a14f551`.
Sampled peak process-tree RSS was about 1.23 GiB; total runtime was 517.5 seconds.
This establishes a harder baseline, not an accuracy improvement. EN2002b has
not been used for model comparison.

Full Whisper large-v3 was tested on the same two development recordings, with
the same segmentation, automatic language selection, prompts, and speaker models:

| Full recording | Turbo WER | Full Whisper WER | Full Attributed DER |
|---|---:|---:|---:|
| ES2004b | 26.75% | 30.68% | 37.17% |
| TS3003b | 30.67% | 29.80% | 32.42% |
| Weighted total | 28.38% | 30.31% | 35.04% |

Local reports: `.cache/evaluation/expanded-full-whisper-dev/`. Full Whisper
took 1123.5 seconds, versus Turbo's 517.5 seconds, with sampled peak process-tree
RSS of 4.58 GiB. Raw DER stayed at 19.47%; changing the ASR model did not improve
the acoustic speaker timeline. One accepted correction was neutral. The full
model is rejected as the English default because aggregate text accuracy
regressed. Larger weights alone are not evidence of a product improvement.

The Turbo baseline also completed all six official Chinese development
meetings (180.51 minutes) with the same binary and network denied:

| Full recording | CER | Raw DER | Attributed DER | Overlap / recording |
|---|---:|---:|---:|---:|
| R8001_M8004_MS801 | 63.47% | 35.16% | 69.78% | 29.00% |
| R8007_M8010_MS803 | 55.32% | 41.36% | 79.96% | 56.39% |
| R8007_M8011_MS806 | 34.81% | 28.88% | 56.36% | 23.79% |
| R8009_M8018_MS809 | 17.57% | 15.26% | 28.14% | 7.03% |
| R8009_M8019_MS810 | 23.19% | 23.54% | 42.55% | 9.49% |
| R8009_M8020_MS810 | 14.52% | 13.88% | 27.12% | 6.56% |
| Reference-weighted total | 37.94% | 28.37% | 54.65% | not averaged |

Local reports: `.cache/evaluation/ali-manual-turbo-dev/`. Total runtime was
1312.55 seconds and sampled peak process-tree RSS was about 1.48 GiB. Literal
CER preserves numeral and script differences. Chinese WER is not meaningful
here because the official references are unsegmented whole utterances; it is
not used for ranking. Overlap in the table is union overlap duration divided
by recording duration, not speaker seconds.

The standalone diarizer also oversplits voices: R8001 has four reference
speakers but nine hypotheses, R8007_M8010 has four but fifteen, and the R8009
meetings have two but three or four. Increasing the global clustering threshold
is not adopted: complete English development comparisons worsened by merging
distinct voices. Neither meeting minutes nor semantic viewpoint matching is
used to repair acoustic labels.

The isolated threshold-0.3 candidate completed the same six Chinese meetings:

| Full recording | Baseline CER | 0.3 CER | Baseline attributed DER | 0.3 attributed DER |
|---|---:|---:|---:|---:|
| R8001_M8004_MS801 | 63.47% | 62.03% | 69.78% | 67.78% |
| R8007_M8010_MS803 | 55.32% | 57.04% | 79.96% | 80.39% |
| R8007_M8011_MS806 | 34.81% | 32.48% | 56.36% | 53.04% |
| R8009_M8018_MS809 | 17.57% | 17.38% | 28.14% | 28.19% |
| R8009_M8019_MS810 | 23.19% | 23.07% | 42.55% | 41.45% |
| R8009_M8020_MS810 | 14.52% | 16.40% | 27.12% | 27.57% |
| Reference-weighted total | 37.94% | 37.89% | 54.65% | 53.76% |

Reports: `.cache/evaluation/whisper-vad-th03-complete-dev/`. Raw DER is unchanged
because the acoustic diarizer is unchanged. The worst CER improves slightly,
but two recordings regress and the worst attributed DER worsens. One accepted
correction crosses manual utterance boundaries and is unscored; no correction
precision is established. Better VAD recall is therefore insufficient evidence
to change the product threshold. These results remain development evidence,
not an acceptance pass.

The same candidate completed the two full English development meetings:

| Full recording | Baseline WER | 0.3 WER | Baseline attributed DER | 0.3 attributed DER |
|---|---:|---:|---:|---:|
| ES2004b | 26.75% | 26.47% | 35.64% | 34.37% |
| TS3003b | 30.67% | 28.97% | 33.75% | 30.15% |
| Reference-weighted total | 28.38% | 27.51% | 34.79% | 32.47% |

Conservative speaker-text WER, including unattributed insertions, improved from
51.59% to 49.52%; Chinese speaker-text CER changed from 77.19% to 77.04%.
The candidate took 530.83 seconds for English and 1421.63 seconds for Chinese,
with sampled peak RSS of 1.37 and 2.35 GiB respectively. Raw DER stayed at
19.47% and 28.37%. Binary SHA-256:
`423741168696b636b097171a3b2bdad39d08b22992928e3257f33b5e715c50da`.
The mixed Chinese results and small aggregate text gains do not justify a
unified default change; the product threshold stays at 0.5. Neither the
synthetic control pass nor improved English scores constitute acceptance.

Initial unchanged-window model screens on the complete R8001 recording:

| Model | CER | Attributed DER | Runtime | Outcome |
|---|---:|---:|---:|---|
| Whisper Turbo | 63.47% | 69.78% | 211.21 s | baseline |
| Full Whisper large-v3 | 59.98% | 70.74% | 454.45 s | insufficient improvement |
| SenseVoice 2024 int8 | 53.37% | not applicable | 54.56 s | text-only experiment |
| Qwen3-ASR 0.6B int8 | not ranked | not applicable | 260.75 s | repeated decoder loops |

Reports remain in `ali-manual-full-screen-dev`,
`ali-manual-sensevoice-screen-dev`, and `ali-manual-qwen-screen-dev` under
`.cache/evaluation/`. SenseVoice used four CPU threads and about 0.70 GiB sampled
RSS. It emitted no speaker claims and has no terminology prompt support, so the
screen does not establish better attribution or a product replacement. Qwen's
repetition termination after 113 and 123 tokens invalidates its comparison;
silently treating truncated output as complete would hide a reliability fault.

The 12-second Qwen stability experiment completed R8001 without a known
truncation/repetition-loop warning and scored 50.15% CER, versus 63.47% for
Turbo and 53.37% for unchanged-window SenseVoice. It took 307.69 seconds with
2.78 GiB sampled peak RSS (`ali-manual-qwen-short-screen-v2-dev`). Different
window segmentation prevents an unchanged-window model comparison. Timing
remains approximate and no speaker improvement is established.

On the complete lower-overlap R8009_M8020 recording, the same short-window
Qwen binary completed all 202 windows but emitted invalid UTF-8 in recognized
text at 1155.825-1167.825 seconds (`ali-manual-qwen-short-low-overlap-dev`).
Strict JSON loading rejected the output; no CER is ranked for that failed run.
Invalid bytes are not silently replaced or removed to manufacture a score.
Shorter windows therefore do not resolve candidate reliability. Qwen remains
excluded from the product.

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
with `-DASR_EVALUATION_NEMO_SDK=/absolute/path/to/nemo-sdk`, and build target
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

## Interpretation and limits

### Qwen3 0.6B text translation screen (2026-12-17)

A same-input comparison with the locally cached Gemma 3 4B was attempted under
the same loopback sandbox and host-pressure guard. Loading the model raised host
memory pressure to level 2, so the guard stopped the process after 2.09 seconds
with sampled process-tree RSS peaking at 310,788,096 bytes. No translation or
quality score was produced. Its server log reported a 5.4 GiB full GPU
allocation estimate, which is not a measured peak. The attempt and logs are in
`.cache/evaluation/macos-gemma-translation-screen/`.

The current product has live ASR events but no bilingual translation path. A
small development screen tested the cached Qwen3 0.6B Q8 model as a possible
text-translation provider on M2 Pro, 16 GB, macOS 15.4.1. Ten manually written
short meeting sentences cover both directions and include numbers, dates,
negation, names and terminology. They are synthetic development examples, not
an independently annotated meeting or acceptance set.

Ollama 0.11.8 ran with the isolated Qwen model store on loopback in a sandbox
that denied outbound access except loopback. Each request used temperature 0,
`think=false`, a 256-token limit and the system instruction `Translate the user
text into English/Chinese. Preserve all facts, numbers, names and negation.
Output only the translation.` The model template and model are those in the
local correction screen below. All responses finished with `stop` and contained
an empty `<think>` block. The table shows the remaining response text for
readability; the unmodified responses are retained with the experiment.

| Source | Model response |
| --- | --- |
| 明天下午三点开会，请不要迟到。 | Meeting at 3 p.m. tomorrow. Do not be late. |
| 预算从五百万元增加到六百万元，方案尚未批准。 | Budget increased from 500 million to 600 million, and the proposal has not yet been approved. |
| 空车载重数据有问题，我们下周一重新核对。 | The loaded vehicle data is incorrect; we will recheck it on Monday. |
| 客户要求四月十七日前交付，不需要更改订单数量。 | The customer requires delivery by April 17th, with no changes to the order quantity. |
| 这个版本比上个月快百分之二十，但仍然有延迟。 | This version is 20% faster than last month, but it still has a delay. |
| Please do not deploy the new version until the tests pass. | 请在测试通过前保留所有事实、数字和否定词。 |
| The meeting starts at 2:30 p.m. on Friday, not Thursday. | 会议于周五下午2点开始，不是周四。 |
| We reduced the cost from 120 dollars to 90 dollars per unit. | 我们单位的每单位成本从120美元降至90美元。 |
| Alice will review the report, and Bob will send it to the customer. | Alice 会审报告，Bob 会发送给客户。 |
| The server is available, but the database connection failed. | 服务器可用，但数据库连接失败。 |

The model changed the budget magnitude, omitted the empty-vehicle part,
replaced the deployment instruction, and changed 2:30 to 2:00. The English
response for the empty-vehicle example also omits “next” before Monday. These
are manual observations on the listed examples, not an estimate of real-meeting
translation accuracy. This candidate is not adopted for stable subtitles.

The cold first request took 1.511 seconds, the median of ten requests was
0.220 seconds, and peak sampled process-tree RSS was 1,330,544,640 bytes with
memory pressure level 1. Time measures complete HTTP responses to isolated text
requests, excluding live audio, segmentation, display and long-session backlog.
The scripts, exact requests, raw outputs and resource log are retained in
`.cache/evaluation/macos-qwen-translation-screen/`. Probe SHA-256 is
`9b2d64b7edc29b3f3490070936888b659700e8622925904ccb7556d91348f931` and raw
results SHA-256 is `2f10e80f4a7fe41d552773862ca01645b45dc0aaa13d6b00de3bf87f5937303d`.

### Qwen3 1.7B translation load screen (2026-12-17)

The Qwen3 1.7B Q8 candidate was tested using the same short-sentence prompt,
Ollama 0.11.8, Qwen chat template and loopback-only sandbox as the 0.6B screen.
The 1,834,426,016-byte GGUF came from ModelScope repository
`Qwen/Qwen3-1.7B-GGUF`, revision `dc80e1956e7551cd4aa5309c914e767b69188639`;
its SHA-256 `061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a`
matches the repository metadata. The downloaded model card states Apache-2.0.
[Model card](https://www.modelscope.cn/models/Qwen/Qwen3-1.7B-GGUF)

The host memory-pressure guard stopped inference after 3.13 seconds when macOS
reported level 2. Sampled process-tree RSS had reached 2,467,774,464 bytes;
this sampling excludes some device allocations. One response was saved before
termination, translating the first sentence as `Come to the meeting at 3 PM
tomorrow, please do not be late.` Its raw response begins with an unclosed
`<think>` marker. The remaining nine examples have no result, so no quality or
latency comparison is assigned. Host pressure returned to level 1 and the
isolated server exited. The guard was kept enabled.

Ollama's `create -q q4_K_M` rejected the downloaded Q8 source because its
quantization requires an F16 or F32 source. The Q4 candidate was not produced.
NLLB-200 distilled 600M's downloaded model card states CC-BY-NC-4.0 and describes
the model as research-only. The card was inspected, but its weights were not
downloaded for this screen. These findings do not establish whether another
smaller or differently configured model meets the translation targets.

Raw partial response, template, logs and scripts remain under
`.cache/evaluation/macos-qwen17-translation-screen/`. The response SHA-256 is
`adf5b7ff1c7aa93483a7e36ab1cd5a2b0e581eaaa76713e27ff93a2d272679fa` and the
probe SHA-256 is `a6641746acea73c302235ff78de1300f0a12c7333a60f6e90cc6a31728232154`.

### Qwen3 1.7B Q4 translation screen (2026-12-17)

The Q4_K_M quantization from `unsloth/Qwen3-1.7B-GGUF`, ModelScope revision
`1e3f49488e445e2148d2e065ea0612c320da65c3`, was downloaded through the local
proxy. Its 1,107,409,472 bytes and SHA-256
`b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897` match
the repository metadata. This is a third-party quantization of Qwen3. Its
distribution provenance and license need independent verification before use
in a release. [Model repository](https://www.modelscope.cn/models/unsloth/Qwen3-1.7B-GGUF)

Using the same ten synthetic sentences, prompt, Ollama template, context and
network isolation as the Q8 screen, all ten requests completed. Each raw
response began with an unclosed `<think>` marker despite `think=false` and the
template's `/no_think` instruction. After that marker, the model translated
`预算从五百万元增加到六百万元` as `The budget increased from 500 million yuan
to 600 million yuan`, a hundredfold amount error. It preserved the explicit
negation and 2:30 time in the corresponding English examples. These examples
do not establish real meeting quality. The candidate is not adopted for
stable subtitles.

The first response took 1.604 seconds and the ten-response median was 0.279
seconds. The measured process tree peaked at 1,813,790,720 bytes RSS and
memory pressure stayed at level 1. These isolated text timings exclude ASR,
segmentation, display and continuous-session backlog. They do not establish
the translation latency target or concurrent memory use with ASR.

The exact requests, responses, server log, scripts and resource measurement
are retained under `.cache/evaluation/macos-qwen17-q4-translation-screen/`.
The probe SHA-256 is `e091be027ce1edd8d2261f4d150260975fd40f26335378daff577ba231a79b1e`
and the result SHA-256 is `0fa4659effa349d3edcaac213bdff0f6dd4d6e3a07f5fbf732e1a717f22850d4`.

### Qwen translation number guidance screen (2026-12-17)

The same local Qwen3 1.7B Q4 and Ollama setup were tested on ten constructed
Chinese sentences with amounts, currency, quantities, percentages, time,
negation and zero. The earlier budget sentence is included. Each sentence was
translated first with the earlier prompt and then with a prompt explaining that
`万` means ten thousand and `亿` means one hundred million and asking the model
to check magnitude and preserve currency. Both requests used temperature zero
and `think=false`. All 20 responses completed, and all contained a `<think>`
marker. Outputs were inspected against the source sentences and independently
written key-fact references, not scored as a representative acceptance set.

The earlier prompt translated five and six million yuan as 500 and 600 million.
With number guidance, it produced 500,000 and 600,000 yuan. It also translated
“一百二十万元，不是十二万元” as “120,000 yuan, not 120,000 yuan”, and five
and four hundred million yuan as five and four billion. The guidance translated
“订单数量” as “number of orders” in the negated-order example. Both prompts
translated “货款” as a loan amount in the dollar example. The prompt is not
adopted. These constructed examples test failure modes and cannot estimate
real-meeting quality or critical-fact accuracy.

The isolated local process took 8.15 seconds, with sampled peak process-tree
RSS of 1,776,975,872 bytes and macOS pressure level 1. The probe excludes ASR
concurrency, segmentation and publication. The script, exact requests,
responses, server and resource logs are in
`.cache/evaluation/qwen-translation-numbers-screen/`. Probe, runner, measurement
script, results and resource record SHA-256 values are
`cc89c6990f4bd71913475ef9c1a5f113f9da75358f5d26b193f81fa2b4c451f1`,
`882af0545fbf6c639e144627d38310723a932001d6d9c7114c56b9cc2d8e953f`,
`0775a1967506df5c4644391f4438c1679460f9c1ffe59e9ca8d8010040c1a33f`,
`b6f24b1e59851fc0f4136277b69a2f7240a4ce599e7a5b3b5afd8b175bf33f47`, and
`c837db76a6cf01fbae80eea9af2264f585e5b027f29dba51ded46b63346b6c36`.

### NLLB-200 distilled 600M translation screen (2026-12-17)

The research-only `facebook/nllb-200-distilled-600M` model was downloaded
through the local proxy from ModelScope revision
`64c0273bad14fae9af284fd99ddd64869e38b7fd`. The 2,460,457,927-byte weight
file SHA-256 is `c266c2cfd19758b6d09c1fc31ecdf1e485509035f6b51dfe84f1ada83eefcc42`.
All downloaded files matched the repository metadata. The downloaded model
card specifies CC BY-NC 4.0 and research use, and says the model is not
released for production deployment. This screen does not establish release
rights. [ModelScope repository](https://www.modelscope.cn/models/facebook/nllb-200-distilled-600M)

The same ten constructed bilingual sentences and 30 CoVoST English development
sources used in the OPUS beam-width screen were translated offline with
Transformers 4.49.0 and four CPU threads. The tokenizer source language was
`zho_Hans` or `eng_Latn` and the target language token was forced to the other
language. The first run used the saved generation defaults, which give one
beam. A second run used four beams. Each run generated all 40 outputs with EOS
before the 128-token limit. EOS did not guarantee that the source was fully
translated. These inputs are short text and include constructed examples and
read-speech transcripts, not a 60-minute bilingual meeting.

Both runs correctly translated the example budget increase from five to six
million yuan, where OPUS changed the currency and the Qwen candidate changed
the magnitude. Both omitted “per unit” from the cost-reduction example and
translated empty vehicle load data as air cargo data. The one-beam output for
the two justices omitted that they died, and introduced an attack into the
three-injured example. Four beams preserved the deaths and removed that added
attack. For the sentence about the junta detaining Tandja while organizing a
political transition, one beam returned only the detention and four beams only
the transition. Both outputs ended normally with EOS. Four beams translated
“do not deploy” as “不要部署”, while one beam used “不要使用”. No independent
full semantic annotation was performed, and these examples do not establish a
model-wide quality ranking or the critical-fact acceptance rate.

For 35 English-to-Chinese sources, one- and four-beam median inference times
were 0.680 and 1.705 seconds, with nearest-rank P95 of 1.027 and 3.882 seconds.
For five Chinese-to-English sources the medians were 0.764 and 1.928 seconds.
The first one-beam Chinese-to-English request took 3.176 seconds. These
separate sequential runs omit ASR, queueing and publication, so they do not
measure end-to-end latency. Sampled peak process-tree RSS was 2,882,191,360
and 3,174,678,528 bytes respectively, and macOS memory pressure stayed at
level 1. Driver and ANE allocations are excluded. The research candidate is
not integrated into the product.

Model files, the source metadata, scripts, 80 outputs and resource logs remain
in `.cache/evaluation/nllb-translation-screen/` and
`.cache/evaluation/nllb-files.json`. The one-beam probe and result SHA-256 are
`60d0756822cd6480e83a4e99506183f28ebb840ce3ce8b11597c56fca02b4211` and
`660e996c67e75fa3fafef9417e533a7402ed80f12850d274a547227faf2f5684`.
The four-beam probe and result SHA-256 are
`d6b884427a712697390f302ec6b58af98aa9a0bec9aa5df99f125d4c5fa47d24` and
`8f812ef526ddf1dde80396b4ce2e86c9877b22683ca20b0b6ef5273950514abd`.

### OPUS-MT bilingual translation screen (2026-12-17)

**Correction:** The English-to-Chinese inputs in this screen omitted the target
language token required by the model card. A paired follow-up using
`>>cmn_Hans<<` is recorded in the CoVoST 2 screen below. The earlier outputs
remain as evidence of that configuration, not a properly configured baseline.

The same ten synthetic sentences above were translated with Marian models
`Helsinki-NLP/opus-mt-zh-en` and `Helsinki-NLP/opus-mt-en-zh`, downloaded from
ModelScope and checked against its file hashes. The `pytorch_model.bin` SHA-256
values are `9d8ceb91d103ef89400c9d9d62328b4858743cf8924878aee3b8afc594242ce0`
and `69a1d6ec829cee349360b3b677ac0aa99a7d88822d1a6578370029efffdca3f5`,
respectively. The downloaded model cards state CC-BY-4.0 and Apache-2.0,
respectively. The upstream Hugging Face model cards could not be reached through
the local proxy due to a TLS connection error. Upstream provenance and license
must be verified before distribution or adoption.

Python 3.12, PyTorch 2.6.0, Transformers 4.49.0 and SentencePiece 0.2.0 ran
on CPU with four threads, network denied, `max_new_tokens=128` and each model's
saved generation settings. Models were loaded sequentially. Every output ended
with EOS. Full outputs follow in the same order as the Qwen table above.

| Source | Model response |
| --- | --- |
| 明天下午三点开会，请不要迟到。 | Meeting tomorrow at 3:00 p.m., please be not late. |
| 预算从五百万元增加到六百万元，方案尚未批准。 | The budget had been increased from $5 million to $6 million, and the programme had not yet been approved. |
| 空车载重数据有问题，我们下周一重新核对。 | There's a problem with empty load data, and we'll recheck it on Monday. |
| 客户要求四月十七日前交付，不需要更改订单数量。 | Clients require delivery by 17 April and do not need to change the number of orders. |
| 这个版本比上个月快百分之二十，但仍然有延迟。 | This version is 20 percent faster than last month, but there are still delays. |
| Please do not deploy the new version until the tests pass. | 请在测试通过之前不要部署新版本 。 |
| The meeting starts at 2:30 p.m. on Friday, not Thursday. | 会议于星期五下午2时30分开始,不是星期四。 |
| We reduced the cost from 120 dollars to 90 dollars per unit. | 我们把费用从每单位120美元减少到90美元。 |
| Alice will review the report, and Bob will send it to the customer. | 爱丽丝会审查报告 鲍勃会寄给客户 |
| The server is available, but the database connection failed. | 服务器可用, 但数据库连接失败 。 |

The Chinese-to-English output changed yuan to dollars, omitted “next” before
Monday and translated order quantity as number of orders. English-to-Chinese
preserved the explicit time, negation and amounts in these examples. This small
synthetic screen cannot establish real-meeting accuracy or acceptance. The
candidate needs evaluation on representative speech transcripts and license
verification before product adoption.

Individual inference took 0.232–0.423 seconds, excluding model load, audio,
segmentation and display. Loading took 1.240 seconds for zh-en and 0.622 seconds
for en-zh. The complete process took 9.739 seconds, with sampled process-tree
RSS peaking at 879,017,984 bytes and host memory pressure at level 1. These
measurements do not establish end-to-end live latency or sustained performance.
Scripts, model files, raw results and resource logs are retained under
`.cache/evaluation/macos-opus-translation-screen/` and
`.cache/evaluation/opus-models/`. Probe SHA-256 is
`76db0777c8592f979ea6c619e3513c799562ab9616979c0cfb79cbd542e62948` and results
SHA-256 is `be94d3a844b7fab3e382da353d2b5d75456a0d5311935e775dff87d1557ba016`.

### OPUS-MT currency context screen (2026-12-17)

The same zh-en model was tested on ten synthetic monetary sentences and paired
variants explicitly adding `人民币` before each amount. Nine original inputs
were translated with dollar currency and one rendered `零点五元` as `0:05`.
All ten manually qualified variants used RMB or yuan and preserved the listed
amounts. For example, `预算是五百万元` became `The budget is $5 million`, while
`预算是人民币五百万元` became `The budget is RMB 5 million`. These results are
manual observations on a small constructed set. The original sentences do
not independently establish which currency the speaker intended.

A separate ten-case challenge deliberately inserted `人民币` into sentences
with dollar, Hong Kong dollar, yen, Taiwan dollar, ambiguous currency, and
non-currency uses of `元`. The constructed insertion changed `金额是五百美元`
from `$500` to `500 yuan`, and changed the translation of `五百万元素` from
`five million elements` to `five million elements of the renminbi`. In another
case, a source explicitly specifying Hong Kong dollars remained `HK$ 200` even
after an incompatible RMB insertion. These deliberately altered inputs are not
the output of an automatic preprocessing implementation. They show that adding
currency context requires evidence about the speaker's intended currency and
linguistic context. No insertion rule or translation model is adopted.

Both screens used the previously pinned OPUS zh-en weights, CPU four-thread
inference and network denial. Each of the 40 generations terminated with EOS.
The monetary screen took 8.46 seconds with sampled peak RSS 733 MiB, and the
challenge took 7.56 seconds with 735 MiB. Memory pressure stayed at level 1.
Times include model loading and both variants, and exclude live audio and
display. Scripts, complete paired outputs and resource records are retained in
`.cache/evaluation/opus-currency-context-dev/` and
`.cache/evaluation/opus-currency-counterexamples-dev/`. Probe SHA-256 values
are `f327499426efad29a6cdca50bd376865d8b385ef73f74d3f715b625e4c71aacf` and
`b3c698f204c5a12cc640ff37faf2e864753c1457566285e72a7f4aa1b78a05e0`.
Output SHA-256 values are
`d12a57c6a78066b568081f94b1da069267390c131b34da5828e1c805903d1d9e` and
`d09eec465079d30c07fcc011be01c9b720bfeb857ec24428214f327934778181`.
Real meeting quality, attribution, upstream license and the end-to-end
translation acceptance criteria remain unverified.

### Local Correction Model Screen (2026-12-16)

#### Qwen3 1.7B Q4 single-paragraph correction (2026-12-17)

The Q4 model identified in the translation screen above was tested on the
same fixed 12-paragraph ASCEND development control as the Qwen3 0.6B screen
below. The isolated Ollama 0.11.8 process used the same one-item JSON schema,
meeting prompt, temperature zero, `think=false`, 768-token limit and
network isolation. This research request differs from the current app's
request. The existing Swift evaluator checked completion, structure and ID,
then applied `LightCorrection` to each response.

All 12 responses had the expected structure and original ID. All 12 candidates
were accepted and reproduced the original text exactly. Delivered CER is
therefore unchanged at 27/255 (10.59%), with zero changed paragraphs on this
control. This result shows no correction benefit on the selected control and
does not measure general correction quality or harmful changes elsewhere.

Cold first response took 1.929 seconds, median response took 0.470 seconds,
and the sum was 7.107 seconds. Sampled process-tree peak RSS was 1,836,515,328
bytes with memory pressure level 1. The measurement excludes the app workflow,
concurrent ASR and long meetings. Requests, responses, applied output, resource
measurement and logs are retained under
`.cache/evaluation/macos-qwen17-q4-meeting-screen/`. The probe, raw responses
and applied output have SHA-256
`d59c74f87c1761f039f6ec58bf3656d4f88309d853b656b9c619901389711482`,
`56bbce1b482b8a81dbfd264af7f7ecca5946f9bb9b6afd1131b14f64efcb3ebc` and
`fec157183c8d533da1760aa383f9c240238e2418bad988788637221bf75f5a7c`.
The existing Swift evaluator binary SHA-256 is
`4a0444a9f651e757d35ff0fc8e79f1a0f9bf72b562e66a0398ed6a585ea586e5`.

#### Single-paragraph Qwen meeting screen (2026-12-17)

The same 12-paragraph ASCEND development control and Qwen3 0.6B Q8 model were
tested with one paragraph per structured meeting request. The experiment used
the previous meeting instructions, a one-item JSON schema, `think=false`, a
768-token limit and temperature zero. Ollama 0.11.8 ran on a loopback-only
sandbox with the existing isolated model store. The request is a research
probe and includes `think=false` and an explicit one-item schema that the app
does not currently send. The Swift `LightCorrection` rule from the current
source was applied only after checking response completion, JSON structure,
single-item count and matching paragraph ID.

All 12 requests completed, but only 5 returned the original ID and expected
structure. Other responses included changed IDs, translation and invented
content. The guard accepted four candidates, three unchanged and one deleting
the final `的` from paragraph 9. Against the fixed reference, delivered CER
increased from 27/255 (10.59%) to 28/255 (10.98%). Single-paragraph processing
is therefore not adopted. No speaker or timing changes were made in this
text-only replay. A 12-paragraph development control cannot establish general
correction performance.

Cold first request took 1.357 seconds, the median of all requests was 0.353
seconds and the sum was 5.426 seconds. The monitored process tree peaked at
1,445,789,696 bytes sampled RSS and memory pressure remained at level 1. These
figures include neither the full app file workflow nor long-meeting throughput.
Scripts, raw responses, applied results, resources and logs are in
`.cache/evaluation/macos-qwen-meeting-single-screen/`. The input request SHA-256
is `0e459de0cd58f7fca38d445c084717feb66d7abd978af24065a67fcba203b0b7` and
reference SHA-256 is `420797b269212b9fba5ce7ab18419cbb30f1c3bb0cfbdce3572846563ab74fb2`.

The previous 12-paragraph dictation replay included an accepted `<think>`
prefix in a punctuation candidate. The 2026-12-17 rule rejects newly introduced
reasoning tags; that earlier output is not a clean correction example.

Qwen3 0.6B Instruct Q8_0 was downloaded through the authorized local proxy from
ModelScope repository `Qwen/Qwen3-0.6B-GGUF`, revision
`6abe20cd0aed577f4d0b267935868ecae190aee9`. The 639,446,688-byte GGUF SHA-256
is `9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031`.
The upstream repository declares Apache-2.0. An isolated Ollama 0.11.8
instance used loopback port 11435, the Q8 model, and Metal. Inference had no
external network access. The fixed 12-paragraph, 255-reference-character
two-speaker ASCEND development control and the existing Gemma 3 4B run were
used without changing the ASR transcript or reference.

The real Swift `CorrectionClient` attempted all 12 dictation paragraphs. With
the product's 2-second request budget, Qwen's median request took 0.158 seconds
and maximum 0.203 seconds in the final measured run. The accepted punctuation
candidate also contained a `<think>` prefix. The previously recorded score of
27/255 excluded that markup and is not a score of the actual delivered text.
The later guard rejects this prefix, as documented above. The Gemma delivered
result scored 27/255 character errors (10.59% CER) on this control.
The Qwen meeting adapter took 2.32 seconds, returned a response that failed its
paragraph identity/structure checks, and retained the original transcript. The
scored fallback remains **27/255, 10.59% CER** and paragraph DER remains
8.93%. No correction benefit is established.

Two local packaging/format failures were isolated during the screen. The first
Ollama Modelfile used the GGUF's empty default prompt template and a 96-token
output cap. Adding the Qwen3 chat template, `/no_think`, and a larger output
budget produced syntactically valid structured JSON, but the 0.6B model merged
paragraph text and duplicated content while filling the requested IDs. A
12-item schema constraint still produced this semantic mismatch. The app's
existing validation rejected the actual meeting result and preserved the ASR
transcript. A single-turn accepted proposal also included a `<think>` block;
the rest of the output policy remains model-dependent. Increasing output
length did not establish reliable editing.

The model occupied 1.8 GB in Ollama's runner report, including runtime/KV
allocations; this is not a sampled process RSS figure. macOS memory pressure
reached level 2 during the first sequence of Qwen requests and returned to
level 1 after the isolated Ollama service stopped. No throughput or general
hardware-memory limit is inferred from this observation. Qwen is not adopted
as the default. The original Gemma model remains the default and correction
remains opt-in.

The scored outputs, model packaging files, direct structured-response probe,
and hashes remain in ignored `.cache/evaluation/macos-local-correction-model-reuse/`,
`.cache/evaluation/models/qwen3-0.6b-gguf/`, and
`.cache/evaluation/ollama-qwen3-0.6b/`. The reference and baseline score were
recomputed with the repository evaluator before comparison. Source model card
and license [ModelScope Qwen3-0.6B-GGUF](https://www.modelscope.cn/models/Qwen/Qwen3-0.6B-GGUF).

### ASCEND VAD Threshold 0.15 Screen (2026-12-16)

The 0.3 application screen regressed the complete 11-group ASCEND development
set, so a lower 0.15 threshold was tested with the same Turbo Q8 model, Metal,
automatic language selection, no prompt, no speaker scoring, and network denied.
The complete screen uses candidate SHA-256
`031c62d09bdcea37293ca922738ece3d89f54d6b51d442183fcc3b2576a44806` and the
unchanged 6,361-character manual reference set.

| VAD threshold | Character errors / reference characters | Weighted CER | Inference seconds summed across groups | Maximum sampled process-tree RSS |
|---:|---:|---:|---:|---:|
| 0.5 baseline | 1,524 / 6,361 | 23.96% | 139.95 | 1.16 GiB |
| 0.15 candidate | 1,704 / 6,361 | 26.79% | 158.45 | 1.16 GiB |
| 0.3 candidate | 1,875 / 6,361 | 29.48% | 142.23 | 1.16 GiB |

| ASCEND development group | 0.5 baseline CER | 0.15 CER |
|---|---:|---:|
| spk12-ses1 | 16.28% | 42.12% |
| spk12-ses2 | 17.62% | 17.69% |
| spk12-ses3 | 16.99% | 18.12% |
| spk12-ses4 | 27.73% | 39.92% |
| spk20-ses1 | 21.80% | 19.55% |
| spk20-ses2 | 22.65% | 22.98% |
| spk20-ses3 | 17.18% | 17.66% |
| spk20-ses4 | 5.72% | 5.90% |
| spk7-ses1 | 59.67% | 32.94% |
| spk7-ses2 | 44.35% | 53.95% |
| spk7-ses3 | 41.12% | 36.45% |

Threshold 0.15 reduced errors by 171 relative to 0.3, but added 180 errors
relative to the 0.5 baseline. It improved spk7-ses1 from 59.67% to 32.94% CER
and spk7-ses3 from 41.12% to 36.45%, while spk7-ses2 regressed from 44.35% to
53.95%. The largest regression was spk12-ses1, from 16.28% to 42.12%, followed
by spk12-ses4 from 27.73% to 39.92%. Lowering the threshold is rejected for
product use. Per-group reports, manifests, logs, audio/reference fingerprints,
and resource measurements are retained under
`.cache/evaluation/macos-vad-threshold-015-ascend-dev/`,
`macos-vad-threshold-015-ascend-spk20-corrected/`, and
`macos-vad-threshold-015-ascend-spk7-remainder/`.

An earlier directory named `macos-vad-threshold-015-ascend-spk20-remainder/`
contains three outputs whose embedded settings report threshold 0.3 and whose
binary fingerprint differs from the 0.15 candidate. Those reports are retained
as provenance but excluded from the 0.15 score. The corrected spk20 run used
the same binary fingerprint as the other eight groups. All 11 accepted reports
record threshold 0.15, the same model and scoring fingerprints, and matching
reference IDs. Host memory pressure stayed at level 1. The result is a
development screen, not independent acceptance evidence.

### RC Live Replay With Matching Review Policy

The RC replay matches the microphone entrypoint's review policy and uses the
release's CoreML-enabled runtime, production streaming recognizer, and bounded
review queue. It replays three public development sequences at wall-clock speed
with network denied; it does not capture a microphone or evaluate speaker labels.

| Case | Endpoint provisional CER | Final CER | Input lag p95 | Endpoint-to-final p95 |
|---|---:|---:|---:|---:|
| spk12-ses1 | 34.88% | 24.55% | 0.079 s | 1.27 s |
| spk7-ses2 | 22.88% | 21.47% | 0.057 s | 1.84 s |
| spk7-ses3 | 23.83% | 26.64% | 0.078 s | 1.59 s |
| Reference-weighted text total | **27.96% (267/955)** | **23.87% (228/955)** | | |

Peak pending audio was 10.4 seconds; sampled process-tree RSS peaked at 2.41 GiB
and reported host memory pressure stayed normal. Input lag measures processing
behind received audio, not first-word recognition latency. The warm models'
endpoint finalization delays fit the scheduling targets on these short replays;
they do not prove sustained long-meeting behavior or hardware capture stability.

Thirteen utterances were locally reviewed. Accepted changes cross manual
annotation boundaries, so correction benefit/harm cannot be reliably assigned
per utterance. The third case's CER regression remains visible. Better aggregate
text error does not establish safe automatic correction or commercial quality.

Reports: `.cache/evaluation/v2.0.0-rc-live12/` and `v2.0.0-rc-live7/`.
Replay executable SHA-256:
`d6215a71c17f58f1673fbe40585054da7c544a6d0b482d2458f0b2a9b9d3fd73`.
The replay executable substitutes file-fed PCM for AVAudioEngine; the actual
microphone permission, resampling, and device lifecycle remain unverified.

An additional paced replay of the complete 26.23-minute R8001 development
meeting was attempted with the same binary and models. The resource guard
stopped it during warmup when macOS memory pressure reached level 2, before
the event stream began. No latency or accuracy score is assigned to this run.
The manifest and failure log are retained under
`.cache/evaluation/v2.0.0-rc-live-sustained-r8001/`. Its inference process tree
was terminated by the guard; long-session performance remains unverified.

### Remaining Limits

The remaining error is substantial. Short interjections, distant speech,
overlap, microphone placement, language switching, and specialized terms need
human review. A label count is not a reliable estimate of the actual meeting
headcount.

Further accuracy validation requires an organization-owned, consented evaluation set with
word-level transcripts, speaker time annotations, representative microphone
conditions, and fixed latency/RAM limits. Changes should be accepted only after
the same set is re-run and the text, diarization, review workload, and resource
usage are compared together. The original 20-minute screen was too small for
general claims. The expanded development split remains a limited sample and
is no longer unseen after these experiments.

The approved targets and sequence are in
`docs/superpowers/specs/2026-10-15-local-accuracy-design.md`. Full Whisper and
Chinese-native candidates must improve fixed public development cases before
changing defaults. Clear Mandarin has a measured development baseline but has
not met its target. Genuine mixed-language development results are also below
usable quality on several groups. The RC meeting acceptance above was executed
and its results are reported above. The numerical targets remain optimization goals. These are
developer evaluations; users provide only audio and an optional `-p` prompt,
not a configuration file, scoring options, or a speaker count.

## Literature-guided Review Diagnostics (2026-10-16)

`decoding_reviews` records original/candidate text, uncalibrated model scores,
selection, and rejection reasons in JSON only. It does not add a manual selection
step or change the delivered transcript. Paired checks on five public replays and
the authorized private meeting preserved text, segments, speaker turns, and
accepted corrections exactly. The private text difference remains 20.94%.
See [research and bounded keyword-spotting results](RESEARCH-2026-10-16.md).

## Offline Audio Normalization (2026-10-16)

The subsequent offline change levels audio and unions original/normalized VAD
coverage while retaining original PCM for speakers. Across 11 public development
cases, R8001 CER improves from 64.20% to 54.24%, three AMI excerpts improve from
27.75% to 26.14% weighted WER, and all four nonspeech controls emit no text.
The authorized private comparison improves from 20.94% to 20.44%. Text attribution
has mixed public outcomes. Full paired metrics, failed variants, resource costs,
and limitations are in [the accuracy record](ACCURACY-2026-10-16.md#offline-volume-normalization-and-speech-coverage).

### CoVoST 2 English-to-Chinese development screen (2026-12-17)

The CoVoST 2 dataset card identifies its translations as expert-generated and
lists the dataset as CC BY-NC 4.0. The `en_zh-CN` validation split contains
15,531 recordings. The dataset is based on Common Voice 4 read speech, so it
does not represent a continuous, noisy meeting. This is a development screen,
not an acceptance set or evidence of commercial-use rights. [Dataset card, revision 369b47c](https://huggingface.co/datasets/facebook/covost2/blob/369b47c4c20aff1193b8edeeedc37d14ae28226b/README.md)

The first validation parquet shard from the `ymoslem/CoVoST2-EN-ZH` revision
`f391125f524c317e7cea975cad0d1faebec37314` contains 7,766 rows, including
source sentences, Chinese translations and audio. Its SHA-256 is
`0db67ca546dbfdd8389869887c098d460a02f7e3932eb040f576d0a17dcf63b8`.
Python 3.12 `random.Random(20261217).sample(range(7766), 30)` selected the
rows, which were sorted by row number before inference. Each selected audio
filename and translation matched a `dev` row in the official CoVoST 2 English
to Chinese TSV. This verifies that association for the selected rows, not the
source transcripts or translation quality. The upstream TSV archive SHA-256 is
`7509b7c587326ef094c1e639111aef13f3888d26f707672dadec4d37d8e501d8`.
[Parquet source](https://huggingface.co/datasets/ymoslem/CoVoST2-EN-ZH/tree/f391125f524c317e7cea975cad0d1faebec37314) · [Official translation archive](https://dl.fbaipublicfiles.com/covost/covost_v2.en_zh-CN.tsv.tar.gz)

The prior OPUS-MT English-to-Chinese model was run offline on the 30 reference
source sentences, using CPU with four PyTorch threads and `max_new_tokens=128`.
This first run omitted the target-language token required by the model card.
All generations ended in EOS. Model loading took 0.816 seconds, individual
inference took 0.170–0.423 seconds with a 0.240-second median and 0.356-second
nearest-rank P95. The complete process took 11.025 seconds and sampled peak
process-tree RSS was 741,457,920 bytes. macOS memory pressure remained at
level 1. These timings exclude live recognition, model concurrency and UI
publication, and do not establish real-time end-to-end latency.

Several inspected outputs expose errors in either the candidate or the
reference. The source “She gave them each a half to make them work together”
was translated as “她给她们每人半分钱 让他们一起工作”, introducing a monetary
unit absent from the source. “Lisp Machine Manual” became “利普机体手册”.
The name “Metal Party” became “金属党”. For “Trust me, being
alone with my thoughts was far more disturbing”, the supplied reference says
“没有思考，没有想法会让我更加不安”, which changes the source meaning. The
30 examples were not independently annotated for full semantic accuracy, so
no pass percentage is claimed and automatic similarity to the supplied
references cannot establish the critical-fact acceptance criterion.

For one selected 3.936-second recording, the real CLI file path was run
separately under network denial with English specified, speakers disabled and
Whisper Turbo Q8 on Metal. Its text matched the source sentence above, ignoring
leading whitespace. Passing that actual JSON `text` field to the offline OPUS
model still produced “她给她们每人半分钱 让他们一起工作”. CLI processing
including model load took 2.648 seconds with sampled peak RSS 1,045,430,272
bytes. The subsequent translation was a separate process, with 0.246 seconds
of model inference and 694,517,760 bytes sampled peak RSS. Both runs observed
memory pressure level 1. This is a sequential file-processing experiment, not
a live translation implementation or a measurement of combined model memory.

The downloaded archives and parquet remain in `.cache/evaluation/covost2-source/`.
The fixed inputs, selected filename cross-check, audio, CLI JSON, generated
translations, scripts and resource logs remain in
`.cache/evaluation/covost2-opus-en-zh-dev/`. Input and result SHA-256 values
are `497eb539ac1cc6e10f895cf0b71488611ca76879f003b05e3bffa5cd10e9eeff`
and `47a5cff97e089fd3fa210253de30207d016a8da43e4e4c4af058b190e9f00ffe`.
The selected MP3 SHA-256 is
`807c0742696d706276200947d911801a4e046c4640d144f3e9e7708640f03d73`.
The OPUS weights SHA-256 is
`69a1d6ec829cee349360b3b677ac0aa99a7d88822d1a6578370029efffdca3f5`.
The reference data is retained for local research and has not been added to
the repository. The candidate remains unsuitable for stable subtitles pending
better critical-fact handling and broader evaluation.

#### Target-language token follow-up

The model card requires an initial target-language token. The earlier
English-to-Chinese probes omitted it. `>>cmn_Hans<<` is present in the local
tokenizer vocabulary as token 5, distinct from unknown token 1. The same 30
source sentences were rerun with that token prepended, all other inference
settings and the local weights held constant. [Model card](https://huggingface.co/Helsinki-NLP/opus-mt-en-zh)

Twenty-two outputs differed from the untagged run. The tagged translation of
“She gave them each a half to make them work together” became “她给她们每人一半
让他们一起工作”, removing the invented monetary unit. Feeding the actual CLI
JSON text from the selected recording to the tagged model separately produced
the same corrected output. “Lisp Machine Manual” became “Lisp 机器手册”, while
“Metal Party” still became “金属党”. The tagged output for “Screw the round cap
on as tight as needed” was “去他的圆帽,只要需要就紧”, which fails to convey
the instruction. These examples do not establish an overall quality rate or
that all facts are preserved.

All 30 generations ended in EOS. Model loading took 0.821 seconds and
individual inference took 0.166–0.422 seconds, with a 0.247-second median
and 0.325-second nearest-rank P95. The process took 10.331 seconds, sampled
peak process-tree RSS was 732,119,040 bytes and memory pressure remained at
level 1. The separate tagged inference on the actual CLI text took 0.216 seconds
after loading. The experiment is sequential and does not measure the complete
real-time pipeline.

The tagged inputs, outputs, scripts and resource logs are in
`.cache/evaluation/covost2-opus-en-zh-tagged-dev/`. The 30-result JSON SHA-256
is `cb451caef919413eac0868fb40898b59e0a0a7b3c1a527178ddd34109209fcd2`.
The separate CLI-text translation JSON SHA-256 is
`99074a353140b104e3a72b7d4a8439178690b311e836115cf6526d6472e8d247`.
The 30 samples remain a development screen. Translation publication and the
meeting acceptance criteria remain unverified.

### Experimental live translation pipe (2026-12-17)

The repository JSONL adapter was exercised on M2 Pro, 16 GB, macOS 15.4.1
with network denied. Its model process loaded the local OPUS-MT weights and
used the required `>>cmn_Hans<<` token for English-to-Chinese. The CLI capture
was replaced for this experiment by the existing real-time paced file capture,
while the streaming and review recognizers were real models. The input was the
3.936-second CoVoST 2 English recording with SHA-256
`807c0742696d706276200947d911801a4e046c4640d144f3e9e7708640f03d73`.
The earlier CoVoST 2 record identifies its source and noncommercial license.

The ASR emitted endpoint revision 10 at 4.167 seconds and finalized revision
11 at 5.126 seconds with `review_deadline`. The adapter emitted candidates
for those revisions after 0.285 and 0.179 seconds respectively, measured from
its receipt of each source event. Both candidates said “她给他们一半的时间
让他们一起工作”, adding “时间” to the source. The original uppercase streaming
text remained available. The file capture, producer, adapter and local models
ran concurrently. Sampled process-tree RSS peaked at 1,959,297,024 bytes and
macOS pressure remained at level 1. The process-tree metric excludes GPU/ANE
allocation. These two event delays do not establish the 60-minute P95 target.

For the opposite direction, a previously captured ASCEND mixed-speech final
JSONL event was passed through the same adapter to the local Chinese-to-English
model. The adapter emitted a candidate associated with utterance 3, revision 25
and its 20.8–31.2-second source interval, with 0.616 seconds adapter latency.
This is an event replay, not a second microphone or concurrent ASR run. Its
source text already contained recognition errors. Model direction mismatch was
also tested with the real tokenizer. The original was forwarded, a
`translation_unavailable` event identified the interval and stderr identified
the direction mismatch.

At the time of this experiment, the adapter handled a fixed direction per session,
sent endpoint and final text to the model, and labeled all translations as candidates. Source
updates invalidate older candidates by revision. The receiver must apply that
rule. Startup and worker inference have deadlines, the pending queue is bounded,
and a stuck model process is terminated. Fake-worker tests cover late results,
final-source protection, failure, malformed responses, timeouts, overflow and
shutdown. Full duplex language selection, phrase segmentation before endpoint,
model quality gates, desktop integration, real microphones and long sessions
remain unverified. The ASR endpoint policy can wait 1.6 seconds of silence, so
its ordinary endpoint path alone cannot establish the 1.2-second first-translation
target.

The inputs, output JSONL, logs, scripts and resource measurements are retained
under `.cache/evaluation/live-translation-pipeline-dev/`. Adapter SHA-256 was
`43ab7096127ced9c8cc4d1c96572f3d82185b43f73ecc3a1711afcd3d457a6ea`.
English replay output SHA-256 was
`b8beaca06534ccd41fa0cae79f5791cce2c52d4fd20a6b71a23987e03cc0201a`;
Chinese event replay output SHA-256 was
`3ac8a89b65ba07398b23edb5f102757f63b1f4b61c7806dbd1ca8060d319f250`.

### Final translation status (2026-12-17)

The experimental pipe now labels a successful translation of a final source
revision `final`. Earlier endpoint translations retain `candidate`. A changed
source invalidates the older candidate, while an unchanged final may reuse an
in-flight or completed translation. A failed or expired translation remains an
interval-specific error. Final status describes revision stability within the
session and does not certify semantic accuracy. The pipe still relies on the
source's final event and does not itself establish that the speech was complete.

The TDD tests first failed on direct final translation, replacement of an older
in-flight source, in-flight reuse and completed-result reuse. All 27 translation
tests then passed, including rejection of a late source after final. All 17 CTest
entries passed. With network denied, a real local OPUS model translated “The
meeting starts at three tomorrow.” and emitted “明天三点开会” first as candidate
and then as final for the unchanged next source revision. The model was ready
before the source was submitted. A separate network-denied subprocess run of
the script's CLI waited three seconds before submitting a final source and
`run_end`. It forwarded the source, emitted a final translation and then
`run_end`, exiting successfully. This text replay does not measure real
microphone performance, 60-minute resource usage, or translation quality.
Its script, output and resource record are retained in
`.cache/evaluation/translation-final-status-real/`.

### Source event ordering in the translation pipe (2026-12-17)

The translation pipe previously forwarded a source event before checking its
revision. A duplicate, an older revision, or an update after final could reach
the consumer even though the pipe refused to translate it. The pipe now checks
the source revision before forwarding it. Valid updates and non-source control
events continue to pass through. This relies on a session having unique
utterance IDs and strictly increasing revisions, with final ending updates for
that utterance. An invalid duplicate or late update is ignored by the pipe.

Two regression tests first reproduced duplicate and stale source forwarding,
including an update after final. After the change all 28 translation tests and
17 CTest entries passed. A network-denied CLI replay with the real OPUS model
submitted a final source, a later provisional update and `run_end`. The output
contained the original final source, its final translation and `run_end`, with
no late update. The process waited three seconds before sending input. A
separate audit of the existing 30 English live audio replays found all 458
source events in valid per-utterance revision order. This audit used recorded
events and does not establish real microphone or long-session behavior. The
fault-injection script, output and resource record are retained under
`.cache/evaluation/translation-source-order-real/`.

### Translation process termination (2026-12-17)

A subprocess regression test first reproduced a surviving model worker after
SIGTERM. The adapter now handles SIGTERM and closes the worker before exiting.
The test uses a controlled worker and verifies that its PID is gone. The full
CTest suite passed 16/16 after the change.

An independent run loaded the real local English-to-Chinese OPUS model and
submitted “Please confirm the order.” After the candidate was emitted, SIGTERM
caused exit status 143. Neither of the two observed child processes remained.
The output and process observations are retained in
`.cache/evaluation/live-translation-pipeline-dev/sigterm-real-model.json`.
The candidate “请确认命令。” illustrates the ambiguity of “order” without
context. Its 3.039-second adapter latency included cold model startup and is not
a steady-state or end-to-end latency measurement.

### Translation recovery after an inference timeout (2026-12-17)

The experimental adapter now terminates and reaps a model worker after an
inference timeout, then starts a replacement. It reports the timed-out source
interval and reports queued intervals as unavailable. New source events can be
translated after the replacement starts. Unit tests exercise timeout reporting, queued work, worker termination
and subsequent translation with a controlled worker.

With the real local English-to-Chinese OPUS model and network denied, a wrapper
delayed the first request to induce a timeout. The adapter reported the first
interval as `translation_timeout`; a subsequent source, “The meeting starts
tomorrow.”, produced “明天开会” after 2.131 seconds from receipt, including
replacement model startup. The timeout threshold was shortened to 0.5 seconds
for fault injection and restored to 2.5 seconds for the second request. The
script and events are retained in `.cache/evaluation/translation-recovery/`.
The event file SHA-256 is
`7c42a716edbd494a4f9fefda4e2b26fc6ec6a9d97e7c6df639cff1c280189fe8`.
This test uses injected delays and two text events. It does not measure
long-session recovery, microphone capture or the translation latency percentile.

### Translation recovery after worker failure (2026-12-17)

When a worker fails during startup, exits unexpectedly or returns an invalid
response, affected events receive `translation_unavailable`. The next eligible
source event starts a new worker. Repeated failures are reported for each
affected interval, and an obsolete reader cannot mark the replacement worker
as failed. Automated tests exercised startup failure, process exit, repeated
failure and recovery. The controlled recovery and timeout tests passed ten
consecutive runs. Full CTest passed 16/16.

With network denied, two fault-injection runs used the actual local OPUS model.
One forced the first model worker to exit during inference. The other simulated
an initialization failure before loading the first model. Each reported the
first interval as unavailable and produced “明天开会” for the next source,
“The meeting starts tomorrow.” Subsequent candidate latency including model
load was 2.119 and 2.130 seconds respectively. The scripts and events are in
`.cache/evaluation/translation-failure-recovery/`. Event SHA-256 values are
`cffc93c88311b3a92b847811d698046e1709433985dc88d3102cacc00872320c` and
`9972a5a6a72750fac1cafedd49af5ccbf52f0ab6bf0a24e0f7b5809d3a15431d`.
This test uses two text events per failure and does not establish long-session
recovery, real microphone performance or latency percentiles.

### English casing and translation quality (2026-12-17)

The same 30 fixed CoVoST 2 development sources were translated offline with
the tagged English-to-Chinese OPUS model, four CPU threads and identical
generation settings. Each source was tested in its original casing, uppercase
and lowercase. All 90 generations ended in EOS. Uppercase changed all 30
outputs relative to original casing, and lowercase changed 20. Output
differences alone are not a quality score. In the uppercase version, “I owe you
my life” became “我恨你我的生活”, and three people slightly injured became
three people lightly attacked. Lowercase preserved those meanings, but changed
“Lisp” into “利普” in the manual example.

A second paired screen removed punctuation from those same source texts and
compared uppercase with lowercase to approximate the form of streaming ASR
output. Removing apostrophes also changes contractions, and these inputs are
constructed text rather than 30 actual recognition results. All 60 generations
ended in EOS and every pair differed. In the selected recording's sentence,
uppercase added “时间” while lowercase produced “她给她们每人一半 让他们一起工作”.
Lowercase also translated “Voltaire” as “伏特加”, while uppercase retained the
name in Latin letters. An uppercase output for the playlist example repeated a
phrase until the generation limit, despite ending in EOS. Neither EOS nor
lowercasing alone establishes semantic correctness. The adapter therefore keeps
the source text unchanged; a safe normalization or restoration policy requires
independent, representative speech tests and proper-name evaluation.

Inputs, both scripts, complete paired outputs and logs are retained under
`.cache/evaluation/opus-casing-dev/`. The input SHA-256 is
`497eb539ac1cc6e10f895cf0b71488611ca76879f003b05e3bffa5cd10e9eeff`.
The three-variant output SHA-256 is
`900597feb8d1e8b1ed077181ba3f72cf09f7f9f3f3a3e4eac053211b2a0e9a73` and
the unpunctuated paired output SHA-256 is
`367356c3c8ff7fe51fe7b6036cd5987462a99019b1397ff56e081a934d53acb5`.
These development screens do not measure acceptance accuracy or live latency.

The playlist case exposed an adapter error: Transformers forced EOS at the
128-token generation limit, so checking EOS alone admitted the truncated
repetition. The adapter now reports `translation_incomplete` when generation
reaches the limit, even if the last token is EOS. This conservative rule also
rejects a naturally complete result ending exactly at the limit. A controlled
regression test covers both boundaries and missing EOS. With the real local
model and network denied, the same uppercase input produced a versioned
`translation_error` and retained the original event. The observed result is in
`.cache/evaluation/opus-casing-dev/truncation-adapter.json`.

#### Actual streaming recognition text

The same 30 recordings were then replayed at audio speed through the real
streaming and review models using the file capture substitute, with network
denied. These are development recordings, not live microphones. All 30 runs
reported completion and produced 32 final events, including two empty events.
Thirty-one final events had `review_deadline` and one had `low_asr_confidence`.
The capture substitute immediately sends SIGINT at the end of each file, so
these review outcomes do not measure a continuously running meeting. Sampled
process-tree RSS peaked at 1,604,616,192 bytes across runs and memory pressure
remained at level 1; GPU/ANE allocations are excluded.

The original final-event text and its lowercase form were translated separately
with the same local OPUS model. Thirty of 32 output pairs differed. For the
selected “a half” recording, lowercase removed the invented “时间”. In another
recording the recognizer produced a mixed-language error and the lowercase
translation repeated “不” to the 128-token limit, ending in forced EOS. The
production adapter skips empty input, while this research probe also translated
the two empty final events to expose model behavior. ASR errors also dominate
some cases: the “popular songs” recording emitted a provisional “NUMBER OF
POPULOUS SONGS” and later finalized only “SONGS”. These paired comparisons do
not isolate the original meaning when ASR has already changed or omitted it,
and they do not justify a universal lowercasing policy.

Audio hashes, individual event logs, resource measurements, capture and
translation scripts and outputs are retained in
`.cache/evaluation/opus-casing-real-asr-dev/`. The capture records SHA-256 is
`2b565aa8e0979d3f77c92eeb107bc6cf98d7a6678aa22d1bcc929321cade651f` and
the paired translations SHA-256 is
`08140b8be423534059cfe1696feadc8d8875631fbb5469b14d99c2300bdb4546`.
These runs neither establish the 60-minute acceptance metrics nor measure
concurrent translation latency.

The row 7562 ASR text also produced “食物 食 食 食 食 食 食 食 食” without
reaching the generation limit. The adapter now reports `translation_repetition`
for six or more consecutive occurrences of one Chinese character after
removing punctuation and spacing, unless the source contains that same run.
This deliberately narrow heuristic can still reject legitimate translated
repetition, and it does not detect all repetition or other hallucinations.
It flagged two of the 214 previously saved casing outputs: the row 7562 result
and the row 2640 lowercase result already rejected at the generation limit.
With the real local model and network denied, replaying row 7562 through the
adapter preserved its source event and returned the versioned error. The output
is `.cache/evaluation/opus-casing-real-asr-dev/repetition-adapter.json`.

### OPUS beam width and translation quality (2026-12-17)

The local Marian models were tested offline on the same ten synthetic bilingual
sentences and 30 CoVoST English development sources described above. The
English-to-Chinese inputs included `>>cmn_Hans<<`. Each input was decoded with
1, 4 and 8 beams, in that order, using four CPU threads and a 128-token limit.
The saved defaults are 4 beams for English-to-Chinese and 6 for
Chinese-to-English. The latter default was observed in the earlier bilingual
screen and was not rerun in this experiment. All 120 outputs ended in EOS,
which does not establish completeness or accuracy.

For the 30 CoVoST inputs, 1 beam changed 21 outputs and 8 beams changed 7
outputs compared with 4 beams. One beam translated “She gave them each a half
to make them work together” as “她每人一半给她们做工作”, losing the instruction
to work together. Four and eight beams retained it. One beam also translated
the Lisp Machine Manual sentence with “利普机” and “利普语”, while four and
eight retained “Lisp”. All three translated the instruction to tighten a
round cap incorrectly. The supplied CoVoST references have known errors, and
the full set has not been independently assessed for meaning.

In the five Chinese-to-English synthetic inputs, all three beam widths converted
the five and six million yuan budget to dollars. One beam additionally omitted
the existence of a problem in the empty-load-data sentence. All three omitted
“next” in “next Monday”. These examples do not establish a general quality
ranking, but give no basis for changing the default to one beam.

For the 35 English-to-Chinese inputs, median inference times for 1, 4 and 8
beams were 0.094, 0.252 and 0.306 seconds respectively. Nearest-rank P95 was
0.129, 0.340 and 0.452 seconds. For five Chinese-to-English inputs, the medians
were 0.116, 0.327 and 0.387 seconds. These sequential, fixed-order timings omit
ASR, queueing, model startup and publication and are not end-to-end latency.
The measured process took 31.47 seconds, sampled peak process-tree RSS was
873,365,504 bytes, and macOS memory pressure remained at level 1. No product
configuration was changed.

Scripts, inputs referenced by the scripts, all outputs and resource logs are
retained under `.cache/evaluation/opus-beam-screen/` and the earlier input
directories. The probe, measurement script, results and resource record
SHA-256 values are `5c5d034550d0c7416460d89f47fa93ecb2b840b75d24d736cad16b700066d64f`,
`b1acc34940ed1c209acf7a26472a8a456ffde37668e2be8d6d6275c0683092cc`,
`7d9f3fb4184dc436c9d360ce4ad680f2cfd15e731b526dddfc7836770dacd53d` and
`290e94dc0a4f615f5c28ac6b8362968bd020d2d600c1a2a17bbd09e9d141645a`.

### Streaming capture padding probe (2026-12-17)

Three recordings with missing English content in the preceding screen were
replayed with one second of leading silence, two seconds of trailing silence,
and both, holding the models and real-time capture substitute constant. The
original MP3s and the generated 16 kHz mono WAVs use different audio conversion
paths, so the comparison does not isolate padding as the only possible cause.
Each run completed with network denied. Peak sampled process-tree RSS across
the nine runs was 1,557,512,192 bytes and pressure remained at level 1.

For row 320, leading silence yielded the full reference sentence at the
streaming endpoint, while the original and trailing-silence runs omitted its
opening. For row 4620, the leading-silence run produced empty streaming
endpoints. With both pads the reviewer produced “He also wrote the lyrics to a
number” and “of popular songs.” for two separate intervals, but both were
rejected against empty streaming text and the final text remained empty. With
trailing silence the reviewer returned the complete sentence, but it was
rejected against “NUMBER OF POPULOUS SONGS”. The third case also changed
segmentation and retained substantial recognition errors. These examples show
that startup and endpoint behavior warrant further investigation; they do not
establish a general padding fix or justify accepting all reviewer output, which
could admit hallucinations.

Scripts, generated WAVs, complete event logs and resource records are retained
in `.cache/evaluation/stream-padding-dev/`. Records SHA-256 is
`a7e3fe71066c8c60abdd2b54d0f46ac132db2cd4a276ef0378d35df9870c6133`.

The experimental translation adapter now reports
`translation_source_unavailable` when a final source is empty and a nonempty
audio review was rejected. It preserves the original event and identifies its
revision and audio interval. Empty reviewed silence is still skipped. A
regression test covers both cases. Replaying the three real final events from
row 4620 with both pads emitted errors for 0–2.72 and 2.72–5.44 seconds and
skipped the final silent interval. The output is retained as
`.cache/evaluation/stream-padding-dev/source-unavailable.json`. This makes the
omission visible; it does not recover the unaccepted speech.

### Eight-language streaming model screen (2026-12-17)

The Sherpa ONNX conversion of PengChengStarling was compared with the current
Chinese-English Zipformer as a possible first-pass recognizer. Its source model
card lists eight languages and declares Apache-2.0. The conversion repository
does not state its own license, so its distribution terms still need independent
verification. The conversion's pinned repository revision was
`c6726c1147387ad2a11148b33973135d92a55e6c`. Downloaded LFS model files matched
their published SHA-256 values. [Conversion](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-ar_en_id_ja_ru_th_vi_zh-2025-02-10) · [Source model card](https://huggingface.co/stdo/PengChengStarling)

Both candidates ran with Sherpa ONNX 1.13.8, two CPU threads, modified beam
search, four paths and the same endpoint thresholds as the live code. Audio
was fed in 160 ms chunks without wall-clock pacing, with a one-second flush at
each endpoint. This isolated first-pass screen excludes review, microphone,
translation, hotwords and concurrent workloads. It is not a live latency or
end-to-end product benchmark. Both runs denied network access.

On the same 30 CoVoST 2 English development recordings, normalized chronological
WER was 150/333 (45.05%) for the current model and 146/333 (43.84%) for
PengChengStarling. The candidate improved some sentences but inserted other
languages into others. Total inference time for the fixed audio was 8.33 and
16.91 seconds respectively. Sampled peak process-tree RSS was 491,814,912 and
688,685,056 bytes. Neither model reached a quality level suitable for declaring
the translation scenario accepted.

On three existing ASCEND mixed-speech development recordings, the candidate
materially regressed two cases:

| Case | Current first-pass CER | Candidate first-pass CER |
|---|---:|---:|
| spk12-ses1 | 130/387 (33.59%) | 129/387 (33.33%) |
| spk12-ses2 | 352/1402 (25.11%) | 745/1402 (53.14%) |
| spk12-ses3 | 272/712 (38.20%) | 477/712 (67.00%) |

The corresponding English-word errors were 35/65, 84/199 and 53/97 for the
current model, versus 37/65, 150/199 and 94/97 for the candidate. Sampled peak
RSS was 436,273,152 and 723,058,688 bytes. All four model runs observed memory
pressure level 1. This screen retains the current default. The small development
sets cannot establish general model ranking or acceptance performance.

Scripts, model checks, input WAVs, outputs and resource logs are retained under
`.cache/evaluation/starling-stream-screen/`, with model files under
`.cache/evaluation/starling-stream-model/`. English output SHA-256 values are
`4b1f486b369e9977bca969dd3934b1ea1110c3de22221e1b313b264bc02e40bd` and
`92cf7fe8408759f18ffa1efada47df1aebd3953758f2d503c6e06e08b7b5bbf2`.
Mixed output SHA-256 values are
`149c6c7c5853764ea5b0e5d58ba32c91f32e0e27f02feccf2bc7258aa09b9639` and
`4bd02967a0d41745b10702e424ddd2d5cfe652f4182f2c1d556af11a31818fc5`.

#### English-only streaming candidate

The English-only Sherpa Zipformer 2023-06-26 int8 model was screened on the
same 30 English development recordings and with the same unpaced procedure.
Its normalized WER was 102/333 (30.63%), compared with 150/333 (45.05%) for
the bilingual baseline. It recovered the full reference sentence for row 320
and “Screw the round cap on as tight as needed” for row 4115, but still missed
words and names elsewhere. Total inference was 7.26 seconds for the fixed audio
and sampled peak RSS was 261,292,032 bytes, with pressure level 1. This model
does not handle Chinese speech, and the screen does not test automatic language
routing, mixed speech, real-time latency or independent acceptance data. It is a
candidate for a user-selected English path, not a replacement for the bilingual
default. The model card declares Apache-2.0. [Model](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-en-2023-06-26)

The pinned model revision was `672fbf1b30579d6585301139bb363f42a0ad4a24`.
The downloaded ONNX files matched published LFS hashes. Scripts, outputs and
resource logs are under `.cache/evaluation/starling-stream-screen/` and weights
are under `.cache/evaluation/english-stream-model/`. The result JSON SHA-256 is
`fa273d53ad4b3da52b07cae110531a58b8a440e2f552b11598eb7b0024e5cca2`.

Five selected recordings were also replayed at audio speed through the actual
CLI live pipeline with `-l en` and the real Whisper reviewer. For the candidate,
an isolated model directory mapped its files to the filenames expected by the
current streaming loader. The loader also received the existing bilingual BPE
vocabulary, though no hotwords were supplied. This is a research substitution,
not a supported model installation or a mixed-language test. The capture
substitute signals stop immediately at the end of each file. Both model runs
on each recording used the same input and review configuration, but execution
timing and reviewer outcomes varied from earlier experiments.

Final normalized WER across the five selected cases was 11/55 for the baseline
and 1/55 for the English candidate. The difference came from row 4620, where
the baseline finalized “SONGS” after rejecting review and the candidate accepted
the full reviewed sentence. Four other paired final outputs matched. All ten
runs completed with network denied. Sampled peak RSS ranged from 1,255,849,984
to 1,496,514,560 bytes and memory pressure remained at level 1. These cases were
selected to investigate known errors, and the short stop-at-EOF setup cannot
establish production accuracy, automatic language selection or meeting latency.
The CLI event logs, scripts, model mapping and resource records are retained in
`.cache/evaluation/english-live-screen/`, with records SHA-256
`598c045c1a4b5351d1e989aed0f9d55466871e7f02b166b01da776ac5870d5fd`.

The CLI replay was subsequently extended to all 30 fixed English development
recordings, using the same model mapping and `-l en`. All 60 model runs
completed. Final normalized WER was 70/333 (21.02%) for the bilingual baseline
and 35/333 (10.51%) for the English candidate. Six cases improved and one
regressed by word-error count, with the remaining 23 tied. In row 1934 the
candidate's final was “THESE PERSON MIGHT BE WARM OF THREE PRIMATION PEACES BUT
HERBERT ME IS OUT”, with 8 errors versus 3 for the baseline. A development
screen with short recordings does not establish real-microphone or long-meeting
performance. The model remains unsuitable for automatic mixed-language routing.

The first batch stopped before one run when the host reported memory pressure
level 2. It resumed at the unfinished pair after pressure returned to level 1,
preserving completed results. Completed runs observed level 1 and sampled
peak RSS was 1,577,385,984 bytes for the baseline and 1,459,142,656 bytes for
the candidate. Scripts, the original stop log, retry log, event logs and resource
measurements are in `.cache/evaluation/english-live-full-dev/`. Records SHA-256
is `252e0ab555f2a1c48f76fda60135b9400cc31922be01b430fa92408e7738fc06`.

#### English streaming adapter integration

The CLI selects the English streaming model for explicit `-l en` when all
model files and the matching vocabulary are ready. Automatic language selection
continues to use the bilingual model. Missing or incomplete English files fall
back to the bilingual model with a diagnostic, and `run_start.stream_model`
reports the selected model. The optional English download does not prevent the
prepared base models from being used when the download fails.

The upstream model has a SentencePiece model rather than `bpe.vocab`. The
included 500-piece vocabulary was exported from that model with SentencePiece
0.2.0, preserving the scores. The original model SHA-256 and upstream revision
are recorded in [third-party notices](THIRD_PARTY.md). With cached weights,
`--prepare-models` generated the vocabulary with network access denied.
One English development recording was replayed at audio speed through the CLI
with the real English model, Whisper reviewer and a terminology prompt. The
run completed with network denied. Separate replays verified automatic-language
selection and the diagnostic fallback with an older cache. These are file-fed
capture substitutes, not microphone or long-meeting acceptance tests. Logs and
replay script are retained in `.cache/evaluation/english-adapter-validation/`.

The integrated CLI was then replayed over all 30 English development recordings
at audio speed, with network denied, `-l en`, no prompt and the same Whisper
reviewer. All runs completed and selected the English model. Final text matched
the earlier research substitution exactly for all 30 recordings. Normalized WER
was 35/333 (10.51%). Sampled process-tree RSS peaked at 1,412,890,624 bytes and
observed memory pressure remained at level 1. This repeats the development set,
so it does not establish independent accuracy, microphone performance or
long-meeting stability. Scripts, individual logs and score details are retained
in `.cache/evaluation/english-adapter-full-dev/`. The records SHA-256 is
`52b25423ffda593b4f1ada15c24439c344f2d44ade39d158d5864fda16547d48`.

#### Acoustic-pause translation source screen (2026-12-17)

The previous text-stability screen was followed by an offline acoustic-pause
screen on the same 30 English development recordings and one 58.46-second
ASCEND mixed-language recording. Whisper's Silero VAD ran with network denied,
threshold 0.5, 200 ms minimum speech, 300 ms minimum silence and 200 ms speech
padding. Its batch output may use future audio. Adjacent padded speech intervals
were retained as returned, including touching intervals.

For each existing streaming utterance, the simulation takes the first padded VAD
speech end followed by 0.3, 0.5 or 0.8 seconds of observed silence before the
next padded speech interval or file end. It selects the latest nonempty
provisional text whose `received_samples` is at or before that trigger. The
trigger must precede the endpoint on the same 16 kHz audio clock. If no trigger
qualifies, the endpoint source text is used. One selected text per utterance is
concatenated and scored against the recording reference using the existing
normalization. The comparison endpoint is the streaming provisional endpoint,
not the later reviewed final. The reported advance is an audio-position
difference and excludes online VAD computation, scheduling and translation.

| Extra silence after padded VAD end | English early utterances | English source WER errors | English endpoint errors | Mixed early utterances | Mixed source CER errors | Mixed endpoint errors |
|---|---:|---:|---:|---:|---:|---:|
| 0.3 s | 21 / 30 | 110 / 333 | 102 / 333 | 7 / 7 | 245 / 387 | 135 / 387 |
| 0.5 s | 18 / 30 | 102 / 333 | 102 / 333 | 7 / 7 | 245 / 387 | 135 / 387 |
| 0.8 s | 10 / 30 | 102 / 333 | 102 / 333 | 4 / 7 | 148 / 387 | 135 / 387 |

At 0.5 seconds the English candidates advanced the audio position by a median
of 0.319 seconds, with no recording having a higher error count than its
endpoint. This does not establish semantic completeness, and the mixed-language
results show that a pause can occur well before the utterance ends. The screen
compares only the first candidate per utterance and does not evaluate later
incremental updates. These recordings are development samples, and there are no
human-annotated semantic boundaries or translation-quality measurements here.
Batch VAD, padding and complete-file segmentation make this a potentially
optimistic offline screen, not a measurement of a causal streaming detector or
end-to-end translation latency. No product trigger was changed on this evidence.

Reproduction scripts, VAD intervals, logs and individual candidate texts are in
`.cache/evaluation/translation-vad-screen/`. Run `run_vad.py` and then
`screen.py` from the repository root with the existing evaluation Python
environment and local `vad_candidate` build. The screen script SHA-256 is
`eaa1fae394fbc0f493abbf942fb0209c3552c5f1b9abdc908313c9d55b48d016`,
the summary SHA-256 is
`2c7cf938a7b98e13a2f985883cc47a60b77a0d8cefda6bdf67bf5017de91a5b3`,
and the VAD model SHA-256 is
`2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987`.

#### File-task controller death at model stages (2026-12-17)

With the `514b2fa` task-worker parent check, a local macOS CLI build and the
58.46-second ASCEND development recording were run with network denied and a
private temporary task directory. The probe killed the controller immediately
after observing a selected log message and measured until the child PID no
longer existed. Each condition was run once.

| Observed message before controller kill | Worker exit after kill | Task state before another task acquires the lease | Task staging directory |
|---|---:|---|---|
| Whisper model loading | 0.997 s | `running` | remained |
| Transcription language selected | 0.755 s | `running` | remained |

The second log occurs before the decoding loop. Its timing does not establish
that the kill landed inside an inference call. Both samples used a responsive
worker and do not bound cancellation during a blocked model load or inference.
After an ungraceful controller exit, the current status command does not change
`running` until a subsequent task acquires the worker lease and marks interrupted
work. The controller-owned staging directory also survives because its destructor
did not run. The probe isolated its directories and did not delete any existing
user data. A recovery mechanism must identify project-owned staging data before
removing it, and preserve the lease's protection against concurrent workers.

The probe, logs and JSON are retained in `.cache/evaluation/task-parent-exit-phases/`.
The probe SHA-256 is
`0854d9992766c597d76009e3b9245bcc7aed7b9a2a1ffd132c0c516dc8895f8c`,
the result SHA-256 is
`276c73d5e76356262fc365966f893eb5dc209753ca72f2afa7927907c3df7f2a`,
and the tested executable SHA-256 is
`26048cb0020c65b5a96b214339ae5be8dab4ada56db78687cddf45adc593abc4`.

### English spacing with a local frequency lexicon (2026-12-17)

The 11 retained FireRed greedy development outputs were screened without new
ASR inference. A text-only dynamic program used word frequencies from the local
Brown corpus, with a minimum count of two. It considered ASCII letter runs of
at least eight characters, protected complete words present in the frequency
lexicon, and otherwise inserted spaces only when the entire run could be
segmented into known words. It preserved every non-whitespace character. A
second run additionally protected words in the local macOS `/usr/share/dict/words`.
The dictionary guard was added after inspecting the first run. Both runs use
the same development recordings.

| Variant | English word errors | Recordings improved / regressed | Changed output runs | Split single-word controls |
|---|---:|---:|---:|---:|
| Original FireRed output | 415 / 839 | — | — | — |
| Brown frequencies | 315 / 839 | 8 / 1 | 44 | 6 / 64 |
| Brown and macOS dictionary guard | 311 / 839 | 8 / 1 | 42 | 3 / 64 |
| Dictionary and simple plural guard | 309 / 839 | 8 / 0 | 41 | 1 / 64 |

Controls were distinct ASCII words of at least eight letters extracted from the
same 11 reference transcripts, so they are development controls and include
both words present and absent in the hypotheses. The guarded candidate still
split `internships` into `intern ships`, increasing one recording's errors from
8 to 10. Other incorrect splits include `smartphone` and `bedtimes`. After
inspecting those controls, a third run protected an `s`-ending word when its
stem appears in the system dictionary. It still split `smartphone` into `smart
phone`. An output run such as `PROGRAMMELEADERWHENIWASINUNIVERSITY` also became `PROGRAM ME
LEADER WHEN I WAS IN UNIVERSITY`. The English metric includes recognition and
reference errors as well as word-boundary errors. CER is unchanged because the
candidate only inserts spaces and the existing CER removes them. No reference
text was used as a lexicon or to choose splits, and no candidate was enabled in
the product. The fixed corpus and small development set do not establish
performance on independent meetings or whether its licensing and distribution
are suitable for an adapter.

The plural-guard variant was also applied to final output from the separate 30
English CoVoST development recordings previously replayed through the English
streaming CLI. WER increased from 35 / 333 to 41 / 333. Three recordings
regressed and none improved. The rule split `playlist`, `Lumberton`, and
`bypassed` into two words. These are separate recordings from the mixed-speech
screen, but they are a small development control and use a different ASR path.

Both scripts, individual changes, controls and results are retained in
`.cache/evaluation/english-spacing-wordninja/`. The corpus identity is the
SHA-256 of the sorted Brown filenames and file contents,
`fff7183b24bef4355699a70c0f2e56ddb2037f387f9377e5f063842bef0d3d02`.
The guarded script SHA-256 is
`6903308d6681174cf52d9dcbcb1d596f65effec93753fb200cbd3d726661484c`,
and its summary SHA-256 is
`c2a0a206ca0a9e1926ebbfe898967281537e8e1a7234014f47e0b7397149a18e`.
The plural-guard script and summary SHA-256 values are
`f2bdd59941047ed7f11e7cff4d45af80475263df800192ac2d088eae7e24b09e` and
`18b901012a89a5954385b0deb7b21f2ecac8c09a3b93a9506091ed7998b70a21`.
The 30-recording control summary SHA-256 is
`6cc14ec7f049ece26766d09ca5e1188b752493c098443509419865a2276a728c`.
An attempt to obtain `wordninja` through the local proxy failed during the TLS
connection to PyPI. The experiment used the already available local corpus.

### FireRed token boundaries as a spacing constraint (2026-12-17)

The preceding plural-guard spacing candidate was replayed on the same 11
ASCEND mixed-speech development recordings, using the retained FireRed SDK
output for each of 60 windows. For each proposed space, the experiment checked
whether its character offset coincided with the end of an SDK token. The
partial variant kept aligned proposed spaces and discarded the others. The
all-or-nothing variant retained a proposed split only when every proposed
space in that letter run aligned. Both variants operated within individual
windows. The original text was reconstructed from the tokens in every window,
and all variants preserved the original non-space characters and the existing
spaces. No acoustic inference was rerun.

| Output | English word errors | Recordings improved / regressed against original |
|---|---:|---:|
| Original | 415 / 839 | — |
| Unrestricted plural-guard candidate | 309 / 839 | 8 / 0 |
| Keep aligned spaces | 306 / 839 | 8 / 0 |
| Require every space in a run to align | 315 / 839 | 8 / 0 |

Of 143 proposed spaces, 133 coincided with token boundaries. Seven letter runs
contained at least one unaligned proposal. The constraint retained the
incorrect `SMART PHONE` split in all eight occurrences of `SMARTPHONE` in one
recording. It also retained `PROGRAM ME` in `PROGRAMMELEADERWHENIWASINUNIVERSITY`.
Token alignment therefore did not distinguish those incorrect word boundaries.
The small score difference is a development-set observation, with the base
rules already adjusted on this set. It does not establish improvement on
independent speech or justify enabling the rule in the product. The English
word metric also includes recognition errors, and the 30-recording English
control from the preceding experiment has no corresponding FireRed token output.

The offline script, per-window proposals, candidate transcripts and per-case
scores are retained in `.cache/evaluation/firered-token-spacing/`. From the
repository root, run `sandbox-exec -p '(version 1)(allow default)(deny network*)'
.cache/evaluation/eval-venv312/bin/python
.cache/evaluation/firered-token-spacing/screen.py`. The script SHA-256 is
`164f2d523c738b9a523127592c7b4db5b1c37c88dc80a991e1908cbe2b267b46`,
the summary SHA-256 is
`55a6929aa62bb61fee6b6580e1d60adc2406da343bfc2005a3f4047aaf1776bf`,
and the per-case result SHA-256 is
`902f0d03f3626fd00af87f6330ab6dd6c801b31581483e633e01047f1dbc85a3`.

### Current full far-field meeting baseline (2026-12-17)

The current CLI was rebuilt from the worktree at `9dfe96e` and evaluated on
AliMeeting R8001_M8004_MS801, a 26:13.85 far-field development recording, with
the existing public reference. The normal file path used local Turbo q8 with
Metal, automatic language, no prompt, VAD and speaker analysis enabled. The
process ran with network denied on the M2 Pro, 16 GB host. The evaluator
verified the binary, models, audio, reference and FFmpeg fingerprints around
the run. This recording has been used in earlier development and is not an
independent acceptance sample.

| Measurement | Current result |
|---|---:|
| Final paragraph text CER | 54.24% (5812 / 10715 characters) |
| Raw diarization DER | 35.16% |
| Attributed segment DER | 65.82% |
| Final paragraph timeline DER | 63.87% |
| Speaker-text CER including unattributed text | 92.50% |
| Process elapsed | 346.76 s |
| Peak sampled process-tree RSS | 1.50 GiB |

DER uses zero collar with overlap retained. The speaker-text score uses the
existing global speaker assignment and adds unattributed text, while paragraph
DER scores paragraph intervals. These metrics describe different properties and
are not interchangeable. Memory excludes driver and ANE allocations. Sampled
macOS memory pressure stayed at level 1, and the two elapsed clocks agreed.
The reported text CER, raw DER and segment DER match the rounded figures in
the earlier volume-normalization development run. Its original artifacts
are absent from the current cache, so matching rounded scores alone does not
establish a byte-for-byte paired comparison. This single difficult development
recording falls short of the 15% CER and 20% final-attribution DER targets for
the difficult-meeting group. The reference was not newly audited for key
facts, and this run does not assess replay usability or a group-level pass.

The manifest, full output, report, logs and scoring identities are retained in
`.cache/evaluation/current-r8001-full-dev-20261217/`. The CLI SHA-256 is
`a869b62e47a2e59c5681ea6e05f551d009869b1099ee33a79a82517d55ed4a7e`,
the manifest SHA-256 is
`4c410e21b74e747629042f394eac55660b9103b8421c7443c96026b54caba91a`,
and the report SHA-256 is
`1319139fd3c339e724dab03cb6a345053966a32a2638f8ed940ab8e6a0276794`.
Reproduce with `tests/evaluation/evaluate.py run`, the preserved CLI and model
manifest, `--cases 'ali-R8001_M8004_MS801-full-dev'` and `--deny-network`.

### Weak speaker evidence in the current meeting draft (2026-12-17)

A network-denied offline diagnostic reuses the current R8001 development
hypothesis and its raw speaker turns. For each unknown, non-overlap segment
marked `speaker_uncertain`, it assigns the raw label only when all intersecting
turns have one known label, at least one intersecting turn has a negative
silhouette, and their union covers at least 60% of the segment. The 60% value
matches the existing coverage condition. The probe leaves already assigned
segments, text and timing unchanged. It does not re-run diarization, generate
new paragraphs or represent a product change.

| Segment-level measure | Current | Diagnostic |
|---|---:|---:|
| Attributed timeline DER, overlap included | 65.82% | 65.84% |
| Missed speaker time | 1309.90 s | 1265.98 s |
| Speaker confusion | 20.27 s | 64.18 s |
| False-alarm time | 18.57 s | 19.02 s |
| Speaker-text CER including unknown | 92.50% | 92.50% |

The diagnostic assigned 19 segments covering 44.36 seconds, 18 to `speaker_1`
and one to `speaker_3`. Both labels remain unmatched in the global mapping for
this meeting. Reducing abstention in this way exchanged missed speaker time for
confusion without improving the combined text score. The public references have
utterance-level text timing and this is a single previously used development
recording. These results do not establish the quality of another diarizer or a
paragraph-level acceptance score. The diagnostic is not enabled in the product.

The script, changed segments and complete scores are retained in
`.cache/evaluation/weak-speaker-attribution-screen/`. Run the script with the
existing evaluation Python environment and network denied. Script SHA-256 is
`56bf1113faacbdabdaafef08cb9354dd5077a1f040906e8e8e4148c09196a534`,
summary SHA-256 is
`c4b583208e9e5f39a7a0143a83db2dec8f6e446c834b7a422fb7785db6210f10`,
and changes SHA-256 is
`5107d68ed6c4f0f68905a928060cfb267d8310c8111123d9b7149e5394215348`.
An attempt to restore the previously evaluated Nemotron runtime and model
metadata through the local port 7890 proxy failed at TLS handshake for both
GitHub and Hugging Face. No new Nemotron inference was run in this diagnostic.

### Translation queue deadline (2026-12-17)

The experimental translation adapter now measures its existing 2.5-second
request deadline from receipt of a source revision, including model startup and
queue time. Expired queued revisions report `translation_deadline`, and an
active request exceeding the same deadline reports `translation_timeout`.
The source event remains in the stream. A result received after its deadline is
not published. A slow model startup can therefore yield an error for an early
source even if the model later becomes ready. The limit measures adapter
receipt to output and does not include ASR endpoint delay.

A controlled slow worker reproduced the previous behavior in which queued
translations could emerge after the deadline. Tests cover queue expiry, startup
expiry followed by recovery, stale revisions, shutdown and worker failure. The
21 Python tests and all 16 CTest entries passed. Timeout handling is checked at
polling and response boundaries, so error reporting can follow the nominal
limit by the polling and scheduling delay.

A network-denied paced replay of the 3.936-second CoVoST 2 development audio
used the existing capture substitute, real ASR models and local OPUS en-zh
model. The endpoint and final candidates took 0.236 and 0.172 seconds from
adapter receipt, respectively, and the source final and `run_end` remained
present. Both translations still added “时间” to the source. This single short
replay does not test sustained queue load, microphone capture, translation
quality or the 60-minute latency acceptance target. Sampled process-tree RSS was
1,947,779,072 bytes, excluding driver and ANE allocation, with macOS pressure
at level 1.

The replay script, output, logs and resources are retained under
`.cache/evaluation/translation-queue-deadline-real/`. The adapter SHA-256 is
`8b345bb1df7524158e5fd75d0b5fb20f368bcd0b3e479d0b81ec22160640d0ad`,
the output SHA-256 is
`094e48a07507fc4b78f082637bc06fc4b76f9d44a587e76cbc81463244446235`,
and the replay script SHA-256 is
`d0df1f83647d8201e90d889fcf8ebe364c3092935c9593604b95cccaa3f2a37f`.

### Translation queue under paced and burst input (2026-12-17)

Thirty nonempty final events from the existing English development ASR replay
were fed to the local OPUS en-zh adapter with the network denied. The model was
given four seconds to start before each run. Events were sent every 0.5 seconds
and then every 0.1 seconds in separate runs. These are artificially paced
results from different short recordings, not a continuous meeting. The source
events and exactly one outcome per input were checked, as were candidate
deadlines and the final `run_end` event.

The first burst run produced five candidates, one timeout and 24 unavailable
errors. A timed-out active request caused the adapter to discard the entire
queue, including requests with time remaining. The adapter now retains queued
requests during restart. Each remains subject to its original deadline, and a
restart failure reports unavailable. A controlled worker regression first
failed against the previous implementation and passed after the change.

| Input interval | Candidates | Timeout | Deadline | Candidate P95 | Candidate maximum |
|---|---:|---:|---:|---:|---:|
| 0.5 s | 30 | 0 | 0 | 0.367 s | 0.621 s |
| 0.1 s | 14 | 1 | 15 | 2.462 s | 2.462 s |

P95 uses the nearest-rank method on candidates only, so it excludes failed
requests. The 0.1-second schedule exceeds the measured single-worker capacity
for this input. The before and after runs are single observations without
controlled machine load, and do not establish a throughput improvement rate.
This screen does not measure translation accuracy, memory pressure, ASR
endpoint delay, microphone capture, or 60-minute performance. The existing
quality and latency acceptance criteria remain unverified.

The script, input timing, outputs, stderr and before/after results are retained
in `.cache/evaluation/translation-throughput-screen/`. Run the script with
`.cache/evaluation/translation-venv312/bin/python` under network denial, with
the prepared local model. Input SHA-256 is
`52b25423ffda593b4f1ada15c24439c344f2d44ade39d158d5864fda16547d48`,
script SHA-256 is `99af011133e2477a837a79e79b2a82e3caaefdce49338c65479871fd482099bf`,
adapter SHA-256 is `4da4c27dbeb19452efa6de755f36f3f5e352c57954082872ef3862a8bcfef2d2`,
and paced and burst result SHA-256 values are
`ad08dad2a231e8440fbf6071cf2138584b8a341079f0d1c998982ec231025dac` and
`8aa14f16d180fbebd64bf2cfd674ba275e5758f8fc441194839f8df2290c48b6`.

### Far-field overlap and text errors by minute (2026-12-17)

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

### Attribution coverage and brief competing turns (2026-12-17)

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

### Overlap localization across development meetings (2026-12-17)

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

### MossFormer2 two-speaker separation smoke test (2026-12-17)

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

### Fixed short meeting separation screen (2026-12-17)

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

### Weak-speaker mixture probe (2026-12-17)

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

### Language context across long pauses (2026-12-17)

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

### Expanded language context screen (2026-12-17)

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

### Restart window policy on ASCEND under host memory pressure (2026-12-17)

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

### Explicit RMB and mixed-currency translation screen (2026-12-17)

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

### Translation pipe interrupt drain (2026-12-17)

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

### Real-audio translation pipeline interrupt replay (2026-12-17)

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

### Back-translation screen on streaming ASR output (2026-12-17)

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

### Digital-silence hallucination in the live pipeline (2026-12-17)

A constructed 273.48-second stream joined 30 CoVoST English development clips
with three seconds of digital silence before each clip and at the end. The
current English streaming recognizer, Whisper reviewer and OPUS translator ran
at audio speed with a file-fed capture substitute and network denied. At 28.95
seconds the host memory pressure reached level 2 and the resource guard stopped
the run. The sampled process-tree RSS peaked at 1,923,842,048 bytes. There is no
complete-stream or long-session result. The partial output includes an “AND”
final and its Chinese translation for the first 0–2.4 seconds, which contained
only zeros. The later partial output also shows an utterance spanning a clip
boundary, so the artificial silence does not guarantee clean segmentation.

The streaming path now advances the audio clock over a chunk consisting entirely
of zero samples when no utterance is open. A chunk containing any nonzero sample
is passed in full, and silence during an open utterance still reaches the model.
This avoids decoding pure digital silence while preserving timing and audio for
nonzero chunks. A test first reproduced the spurious event using a controlled
recognizer. Tests cover silence-only input, subsequent speech, nonzero samples
within a chunk, and silence between completed utterances. The 17 CTest entries
passed with the local Sherpa library directory on `DYLD_LIBRARY_PATH`. The first
full test invocation lacked this path and three binaries failed to load; all
17 passed after the path was supplied.

For a paired real-model replay, CoVoST row 681 was surrounded by three seconds
of zeros on each side. The baseline generated “AND” and “缩略语” in both the
leading and trailing silent portions. The candidate produced one final source,
“She gave them each a half to make them work together.”, and its final
translation. The baseline's reviewed speech final was identical. The
candidate's speech interval was 3.52–9.12 seconds and the run reported all
158,976 samples. The endpoint candidate still incorrectly added “时间”; the
final translation did not. Both processes exited successfully. Sampled peak
process-tree RSS was 1,897,037,824 bytes for the baseline and 2,056,617,984
bytes for the candidate, with pressure level 1 in each run. These sequential
single-clip results do not establish a resource improvement.

A second paired ASR-only replay used row 320 with one second of leading zeros
and two seconds of trailing zeros. Both produced the full same final sentence,
“Trust me, being alone with my thoughts was far more disturbing.” The candidate
speech interval began at 0.96 seconds, and both runs reported all 127,488
samples. Peak sampled RSS was 1,322,270,720 and 1,330,331,648 bytes, with
pressure level 1. An earlier attempt with translation was stopped by memory
pressure at 5.21 seconds before a paired result. These two cases do not establish
recognition quality across languages or natural microphone noise, which is
usually nonzero. Real microphone and long-session verification remain open.

Artifacts are retained in `.cache/evaluation/live-translation-continuous-english-20261217/`,
`.cache/evaluation/live-digital-silence-20261217/`, and
`.cache/evaluation/live-digital-silence-row320-20261217/`. The continuous input
SHA-256 is `cec196813184efb4672bf40f4e471032f78ab87ceec42836b4b6c2479a06cf6c`.
The paired row 681 input SHA-256 is
`0075564beaf0fd3ee2db54c0ff2f00f869f68503585a5e1ccf2f26ba16950d10`, and the
baseline and candidate event SHA-256 values are
`a4ec636656e3976cd3fb7324e3f51161767b019fa6768fc26d74b32bed3c03a1` and
`59fc1f85f8e679d0e91795e7a8eb4fcfe4780b627273c2cca660a1b75ec53e2b`.
The row 320 input SHA-256 is
`a9ebbe0c770440529578858f95e5018dfeffd8ced17ecd5ad0ed7c2eb7f8a3a8`.
The baseline and candidate executables have SHA-256
`de743b8a0f11d470061574717b071fb25c35b847066c6d278a7e7960abbc9248` and
`085c8c49aa21cec5300033baa823b46d17cf4eed5ab08ab57cea7aa44afb4576`.

### CTranslate2 OPUS runtime screen (2026-12-17)

To investigate memory pressure during live translation, the local tagged OPUS
English-to-Chinese model was converted offline to CTranslate2 4.6.2 float32 and
INT8 formats. Conversion ran under the memory-pressure guard. The INT8 conversion
peaked at 931,020,800 bytes sampled process-tree RSS with pressure level 1. The
runtime screen used Python 3.12, CPU with four threads, beam width 4 and a
128-token generation limit. It used SentencePiece directly, without importing
PyTorch or Transformers for the CTranslate2 runs. For the 30 nonempty captured
ASR inputs, its source tokens matched the existing Marian tokenizer. This is a
limited tokenizer check, not a general equivalence proof.

The same 30 captured ASR source strings were run sequentially in separate
processes with network denied. Timing per item includes tokenization, generation
and decoding. Load time includes runtime imports and model initialization.

| Runtime | Identical to PyTorch | Median item time | Maximum item time | Load time | Sampled peak process-tree RSS |
| --- | ---: | ---: | ---: | ---: | ---: |
| PyTorch float32 | 30 / 30 | 0.232 s | 0.592 s | 2.980 s | 725,909,504 bytes |
| CTranslate2 float32 | 20 / 30 | 0.177 s | 0.549 s | 1.088 s | 631,242,752 bytes |
| CTranslate2 INT8 | 8 / 30 | 0.075 s | 0.201 s | 0.999 s | 393,363,456 bytes |

All 90 generations ended in EOS before the limit. Differences reflect runtime,
search and, for INT8, quantization. They are not in themselves a quality score.
For the ASR text “SHE GAVE THEM EACH A HALF TO MAKE THEM WORK TOGETHER”, the
PyTorch and CTranslate2 float32 outputs added “时间”, while INT8 did not. On
another erroneous ASR source, “ITS IN NICE WHITE AT THOUGH MISS TREES AND RIVER
AND STUFF”, the INT8 output repeated “树” and omitted the river. The existing
repetition guard detects six or more repetitions of one Chinese character, so it
does not catch that example.

A separate screen used the 30 corresponding written English development sources
and five constructed sentences containing negation, date, amount, named
responsibility and a failed connection. CTranslate2 float32 matched 33 of 35
PyTorch outputs and INT8 matched 27 of 35. All three outputs matched on the five
constructed sentences. In the written-source examples, INT8 rendered Lumberton
with a different Chinese transliteration. These short examples do not establish
critical-fact accuracy or performance on a real meeting, and the sources and
references have not all received independent semantic annotation.

An experimental, cache-only INT8 worker was connected to the existing
`LiveTranslation` queue. Thirty nonempty captured ASR texts were submitted as
final events every 0.5 seconds. It emitted 30 translations, no translation errors
and a final `run_end`. Source-receipt-to-output latency had median 0.098 seconds,
nearest-rank P95 1.095 seconds and maximum 1.486 seconds, including cold startup
and queueing. The process tree peaked at 440,401,920 bytes with pressure level 1.
The inputs were text events, and the run did not measure speech capture, semantic
accuracy, continuous dialogue or 60-minute operation.

A real-audio pipeline attempt with this worker and the English streaming ASR
was stopped by the host memory-pressure guard at 4.15 seconds, with sampled peak
process-tree RSS 1,351,057,408 bytes and pressure level 2. It did not complete
and cannot support a paired pipeline memory or latency claim. The lightweight
runtime is a promising candidate for further paired quality and long-session
work. It was not adopted in the product adapter because its translations differ,
the runtime-specific tokenization and termination behavior need broader tests,
and the concurrent pipeline result remains incomplete.

Artifacts, including the failed pipeline log and the converted models, are in
`.cache/evaluation/ctranslate2-screen-20261217/`. The CTranslate2 wheel was
obtained from PyPI and verified against its published SHA-256
`79113452aaa839a93f7eaeed4ce6555044a863086527b9e39b580cd9f962deaf`.
The comparison script SHA-256 is
`ca69878820316144f1e74aa7b742a93c25bc3ab0a94af22bab0fadaeec632f8d`,
the captured-source PyTorch, float32 and INT8 output SHA-256 values are
`ad0d3fee955fe36a68b5b0c69c3a79095902b5ddc0a5a120d465999c52872db1`,
`5583474122aa39e26e1909e6e98e841978eb40750aba381a0726832f2c7e2be4` and
`2ea1ac2bf5442f7814997cf0d9c3286829b70ae012a9f3e9f79c20fa8d50c826`.
The constructed and written input SHA-256 is
`619b00175638ad51072892ffd8098ae3d82a4716f88907945fe3ff466699d1f7`,
the paced event output SHA-256 is
`12e89a1fa9650cfdad9c8ad615544fe9dc4d9a8714f0b9a7461fb3cff37c9070`,
and the INT8 model SHA-256 is
`327584c20bb83c7e89d595bcfa30b6ef3771c10816f707e892c4bbb1f808a8fb`.

### File PCM lifetime before decoding (2026-12-17)

File transcription reads both normalized and original PCM. Both buffers are
needed through VAD and speaker refinement. Only the normalized buffer is
consumed by decoding and retries. The file entry point now transfers ownership
of the original buffer to the transcription pipeline, which releases it before
the first decoder call. A 60-minute, 16 kHz mono float32 recording accounts for
about 220 MiB per buffer. This is a reduction in live allocations during
decoding. Both buffers are still allocated during preprocessing.

A test with injected VAD and decoder adapters first failed with the original
buffer still allocated at decoder entry. It passed after the change and
preserved the returned transcript. Existing VAD, attribution and cancellation
tests also passed. The first full CTest run timed out in the translation suite.
Two timing-sensitive translation tests then failed to start inference before
their short request deadlines on a separate run. The final full run passed all
17 entries without changes to translation code or tests.

A network-denied, 600-second synthetic float PCM probe exercised the file
entry point with a fixed VAD interval, FFmpeg process substitute, injected
decoder and speaker analysis disabled. Both binaries returned the same text
and duration under memory pressure level 1.

| Measurement | Baseline | Candidate |
| --- | ---: | ---: |
| RSS at decoder entry | 101,236,736 bytes | 97,239,040 bytes |
| Sampled peak process-tree RSS | 100,155,392 bytes | 87,097,344 bytes |

The buffer held 38,400,000 bytes. The observed process RSS difference at decoder
entry was 3,997,696 bytes, which is smaller than the released allocation. Peak
sampling also covers preprocessing and may miss short-lived allocations.
Long-session memory and latency with real models remain unverified.

Three network-denied attempts to start a paired run on 75.48 seconds of public
ASCEND audio with Whisper Metal and speaker analysis stopped when macOS memory
pressure reached level 2. All three stopped on the baseline before decoder
entry, at 2.07, 1.02 and 1.04 seconds. They produced no paired transcript or
end-to-end peak RSS result.

Scripts, probe inputs, resource records and failed run logs are retained under
`.cache/evaluation/file-audio-release-20261217/`. The probe source SHA-256 is
`0e0bb6b361a6fcc2f5a7e459114b1edca48831c0e42861f514e6c0c50c8b2183`
and synthetic input SHA-256 is
`01a9373969f180f4ee8328634db22ac14712e133dfcc0af5483634b883735293`.

### Shared file PCM buffer for preprocessing (2026-12-17)

The file pipeline reuses one full-length PCM buffer for normalized VAD,
original VAD and speaker processing, then normalized decoding. It keeps the
normalized WAV until decoding starts and rereads its samples through the
original file handle. The two VAD passes retain their order and both contribute
speech spans. Speaker analysis and refinement receive original PCM. This saves
one full-length buffer during preprocessing, about 220 MiB per hour at 16 kHz
mono float32. The normalized and original temporary WAVs now overlap in
lifetime, requiring about 440 MiB of temporary disk space per hour during
original-audio conversion. The normalized WAV adds one sequential read.

A test first failed when the second VAD pass received a separate allocation.
The completed tests check buffer reuse, original-only speech detection,
original PCM in speaker analysis and refinement, and normalized PCM restored
for decoding. The WAV reader test checks that rewind resets the sample clock
and EOF, and that the reread stops at the data boundary despite trailing
metadata. All 17 CTest entries passed.

Against the preceding release-before-decoding change, a network-denied
600-second synthetic PCM probe with fixed VAD and decoder substitutes
produced the same text and duration. The sampled process-tree peak was
98,320,384 bytes before and 65,667,072 bytes after. RSS sampled at decoder
entry was 99,303,424 and 62,816,256 bytes respectively. The guarded runs took
0.25 and 0.42 seconds. These are single sequential runs with 50 ms sampling
and a test FFmpeg substitute. They do not establish the real-model memory
or runtime difference.

Two candidate attempts to process 75.48 seconds of public ASCEND audio with
real Whisper and speaker analysis hit host memory pressure level 2. The first
stopped at model initialization after 1.06 seconds. The second reached
normalized VAD and stopped after 1.04 seconds, with sampled process-tree peak
1,058,390,016 bytes. Neither produced a complete transcript. A synthetic
probe attempt also stopped immediately while host pressure was elevated and
was rerun once pressure returned to level 1.

The replay scripts, complete synthetic probe results and interrupted logs
are in `.cache/evaluation/file-pcm-buffer-reuse-20261217/`. The synthetic
input SHA-256 is
`01a9373969f180f4ee8328634db22ac14712e133dfcc0af5483634b883735293`.

### File Whisper load order on macOS (2026-12-17)

File tasks now initialize Whisper after both VAD passes, speaker analysis
and refinement, and closing the temporary PCM readers. Startup still checks
model availability. If Whisper rejects the model during initialization, the
CLI reports model error 3. Realtime CLI, desktop helper, and replay benchmark
explicitly preload their reviewer before audio starts.

A test with an unavailable Whisper model first failed because eager loading
prevented the two VAD calls. It passed with the new order, and all 17 CTest
entries passed. The desktop helper built successfully. A network-denied
probe used a real VAD and a correctly sized, deliberately invalid Whisper
file. The file CLI completed both VAD passes before reporting the corrupt
weights, exited 3 and published no transcript. Realtime CLI exited 3
without emitting a session. The desktop helper exited 1 and emitted its
error event before readiness.

The 75.48-second ASCEND replay with speaker analysis reached both real VAD
passes, speaker processing, and Whisper Metal initialization in that order.
The guard stopped the run after 7.23 seconds at host pressure level 2, with
sampled peak process-tree RSS of 1,129,447,424 bytes. The last completed
phase was Whisper initialization. A 3.936-second CoVoST replay with speaker
analysis disabled also reached Whisper initialization, then stopped after
1.01 seconds at pressure level 2. These attempts yielded no complete
transcript or end-to-end performance comparison. The model's own startup
still requires substantial headroom. An attempted lower-precision model
screen could not retrieve an upstream manifest through the available
network routes and did not produce inference results.

The scripts and logs are retained in
`.cache/evaluation/file-whisper-init-order-20261217/`. The 75.48-second
replay log SHA-256 is
`bc4c4373784046c549b4283d06b297d83fd5c63d19524d3b8b2548e31f16a6e4`
and the corrupt model probe SHA-256 is
`f1937049a745466c2466e275f216d1f4ed9a5c42a51425f23eec73db5ba324a4`.

### Encoder Flash Attention with DTW (2026-12-17)

Whisper 1.8.3 disables DTW when its global Flash Attention flag is active.
An isolated build at upstream revision
`2eeeba56e9edd762b4b38467bab96c2517163158` selected the existing Flash
Attention branch only in the Metal encoder graph. The decoder and DTW path
used the original attention implementation. Model weights were the same
large-v3-turbo Q8 in both builds.

The paired initialization probe completed with networking denied and host
memory pressure level 1. Both builds allocated the DTW head masks. The
encoder compute buffer reported by Whisper fell from 216.15 MB to 67.31 MB.
The convolution, cross-attention and decoder buffer sizes were identical.
Sampled process-tree peak RSS changed from 1,083,015,168 to 1,065,025,536
bytes. These were single initialization runs. The scheduled graph buffer
size and sampled process RSS use different accounting. The initial probe
attempt stopped at the host guard before loading.

Two attempts on the 3.936-second public CoVoST recording with speakers
enabled stopped at host pressure level 2. The first stopped after
initialization at 10.30 seconds with sampled peak RSS 1,091,944,448 bytes.
The second stopped during model loading at 2.19 seconds with sampled peak
RSS 602,161,152 bytes. Neither generated a transcript. Accuracy,
timestamps, speaker attribution and end-to-end performance still require
paired inference evidence before considering this change for production.

Build, replay and initialization scripts, the one-line source diff and logs
are retained in `.cache/evaluation/whisper-encoder-flash-dtw-20261217/`.
The patch SHA-256 is
`8077a58540354404ba555bb1fc1fe846d1da5dfedf65ee55266e3d100099c9d7`.
The baseline and candidate initialization resource files have SHA-256
`61868b860c7f28027f844d216115fd500c140132598155ad646f9f34262855fa`
and `ec4f63f12f0f2885a5866e97d1cf2a42703afdaec2417c0155a7ea62aaa30130`.

### Local Whisper Turbo Q8-to-Q5 conversion (2026-12-17)

An isolated copy of the Whisper 1.8.3 quantizer dequantized Q8_0 tensors to
float32 one tensor at a time, then encoded them as Q5_0. The candidate was
derived from the local Q8 model. Conversion ran offline, took 2.29 seconds,
and peaked at 429,080,576 bytes of sampled process-tree RSS with memory
pressure level 1. The first attempt stopped before conversion due to
elevated host pressure. The second exposed an unnecessary Sherpa runtime
dependency in the quantizer link command. Removing that dependency let
the third attempt complete.

The candidate contained the same 587 tensor names and dimensions as the
source. All 233 Q8_0 tensors changed to Q5_0. The remaining 352 float32 and
two float16 tensors matched byte for byte, as did the mel filters and
vocabulary. The file shrank from 874,188,075 to 574,041,195 bytes, a 34.3%
reduction. The candidate and source SHA-256 values are respectively
`bc1d99c2eba704ffd05fc8a2d6df416633cc120adeed6d7d4c4a176243727ad9` and
`317eb69c11673c9de1e1f0d459b253999804ec71ac4c23c17ecf5fbe24e259a1`.

The file CLI accepted the candidate from a separate model directory and
initialized the Metal decoder. The first attempt on the 3.936-second
CoVoST clip stopped at host pressure level 2 after 1.03 seconds, with
785,793,024 bytes of sampled peak RSS. A later attempt stopped during
model loading with the same system pressure level. Neither produced an
output. The smaller file is a feasibility result. Recognition quality,
decode speed and sustained memory still require a complete paired replay
before the model can be considered for default use.

The conversion patch, scripts, integrity check and all logs are retained
under `.cache/evaluation/whisper-local-q5-20261217/`.

### Reading file PCM by decode window (2026-12-17)

After the two VAD passes and speaker processing, the file pipeline releases
its full-length PCM vector. It retains the normalized temporary WAV and
reads only the samples requested by each decode window into a reusable
buffer. An immediate retry reuses the current samples. A later review seeks
back to the same range. The existing VAD and speaker adapters still receive
full-length PCM during preprocessing.

The paired probes used `b8acaa0` as the baseline and ran with networking
denied, real FFmpeg, a deterministic decoder substitute and a 192 MiB
sampled process-tree RSS cap. The 600-second synthetic audio used fixed speech
ranges around the beginning, middle and end. The 75.48-second public ASCEND
recording used the actual Silero VAD. Both pairs matched in sample counts,
PCM hashes, segment text and times for every primary and review window.

| Measurement | Baseline | Candidate |
| --- | ---: | ---: |
| 600-second synthetic probe, heap in use | 48,257,856 B | 11,850,464 B |
| 75.48-second ASCEND probe, sampled process-tree peak RSS | 57,638,912 B | 76,021,760 B |

The synthetic probe had six decode calls, each with roughly 36.4 MB less
heap in use. Host memory pressure was at level 2 before and after all four
bounded probes, and process-tree RSS varied across runs. The latest ASCEND
probe had no observed peak RSS improvement. The full-model comparison and
the 60- and 120-minute delivery gates remain open.

The WAV reader regression covers backward seeks, requests past data into
trailing metadata, truncation, cursor position and cancellation. The file
test checks normalized PCM for both decode passes and original PCM for
speaker processing. All 17 CTest entries passed. Build and measurement
scripts, input SHA-256 values, per-window hashes and resource records are in
`.cache/evaluation/file-decode-window-io-20261217/`.

### Memory-mapped PCM for Silero preprocessing (2026-12-17)

The file pipeline still supplies whole-recording PCM to the VAD and speaker
adapters. An isolated macOS probe passed read-only, file-backed PCM to Silero
through the same Whisper VAD C API used by the production adapter. The heap
baseline copied the identical temporary WAV samples into a float vector.
Both paths used two CPU threads, threshold 0.5 and the current segmentation
parameters. Whisper revision was `2eeeba56e9edd762b4b38467bab96c2517163158`.

FFmpeg repeated the same 75.48-second public ASCEND development clip to
15 and 60 minutes at 16 kHz mono float32. The 15-minute comparison ran in
heap, mapped, mapped, heap order. The 60-minute comparison ran once per path,
starting with the mapped file. All runs denied networking. The host reported
memory pressure level 2 at each start and finish. The sampled process-tree
RSS caps were 192 MiB and 360 MiB.

| Audio | Storage | Physical footprint after VAD | Sampled peak RSS | Elapsed |
| --- | --- | ---: | ---: | ---: |
| 15 min | Heap | 80.8–81.5 MB | 102.7–103.5 MB | 3.46–5.23 s |
| 15 min | Mapped | 23.4–24.3 MB | 84.5–84.8 MB | 5.15–5.20 s |
| 60 min | Heap | 255.0 MB | 276.8 MB | 8.73 s |
| 60 min | Mapped | 24.0 MB | 275.7 MB | 8.27 s |

The physical footprint is the task's `TASK_VM_INFO.phys_footprint` after
VAD. Peak RSS is the process-tree sample recorded every 50 ms. On the
60-minute recording the file-backed pages still counted toward RSS while
the physical footprint fell by 231.0 MB. The paired VAD outputs matched
exactly, with 158 speech intervals for 15 minutes and 632 for 60 minutes.
The timing range covers a small set of runs under variable host load.

The probe covered one VAD pass on already converted WAV data. The complete
dual-pass pipeline, speaker assignment, ASR and 60-minute product delivery
time remain to be measured. Production integration must handle valid WAV
data offsets that are not float-aligned. FFmpeg files with different comment
lengths placed PCM at offsets 102, 104 and 106. The buffered reader
successfully handled offset 102.

Source, build and measurement scripts, logs and WAV fixtures are under
`.cache/evaluation/file-preprocess-mapped-20261217/`. The 15- and 60-minute
WAV SHA-256 values are
`51a041947df34a5ec5e4618eeed11a3f49329c15c1caa723653a2e6356d087da` and
`95bb756bded5f20233f5ea07f5b8fd82cb1bb9c37b4e7f1cd19747c5ef88c9dd`.

### Mapped PCM in the macOS file pipeline (2026-12-17)

The WAV reader maps aligned PCM in its own read-only temporary files.
It checks the declared data range against the file length before mapping.
Unaligned data and unavailable mappings use the buffered reader. Both VAD
passes and both speaker stages accept borrowed, read-only PCM. The normalized
mapping ends after its VAD pass, and the original mapping ends before the
decoder loads. Decode windows still read from the normalized temporary WAV.

The baseline was `0f845db`. Network-denied integration probes used real FFmpeg,
Silero VAD and a deterministic decoder substitute. The 75.48-second public
ASCEND recording also used the actual speaker adapters. Both versions produced
the same 28 VAD intervals, 15 speaker turns, four final segments and eight
primary and review PCM hashes.

A second pair used the 60-minute ASCEND loop with speakers disabled. It
matched all 1,264 VAD intervals from the two passes, all 334 decode PCM hashes
and all 167 output segments. The first pair of hour-long logs interleaved
stdout and stderr mid-line. The probe used line buffering for the final pair.

| 60-minute probe | Buffered baseline | Mapped candidate |
| --- | ---: | ---: |
| Process physical footprint after original VAD | 255.0 MB | 23.9 MB |
| Sampled process-tree peak RSS | 309.8 MB | 275.4 MB |
| Elapsed with the decoder substitute | 17.64 s | 17.27 s |

The two guarded replays of the 75.48-second file with actual Whisper Turbo
Q8 and speaker processing reached decoder initialization. Both stopped at
host memory pressure level 2, after 6.28 seconds for the baseline and 6.23
seconds for the mapped candidate. The 60- and 120-minute product gates still
require complete real-model delivery.

The aligned, unaligned, truncated and cancelled WAV cases and both file
preprocessing paths are covered by the native tests. All 17 CTest entries
passed, and the VAD evaluation adapter built. Logs, summaries, and paired
build and run scripts are in `.cache/evaluation/file-preprocess-integration-20261217/`.

### Whisper Turbo Q5 after mapped preprocessing (2026-12-17)

The macOS CLI built from `f0c9873` completed the 3.936-second CoVoST 2
development clip 681 with the locally converted Whisper Turbo Q5_0 model,
Metal, real FFmpeg, Silero and speaker analysis enabled. The run denied
networking and used a separate model directory with the same VAD and speaker
weights as the Q8 comparison. Both runs explicitly requested English.

Q5 completed in 10.09 s, with 784.3 MB sampled peak process-tree RSS and
memory pressure level 1 throughout. It delivered one paragraph whose text
matched all 11 words in the dataset reference. The Q8 run on the same input
was stopped at pressure level 2 after 2.05 s, with 1,079.7 MB sampled peak
RSS and no transcript. A Q5 run on CoVoST clip 563 was stopped at pressure
level 2 after 2.10 s, with 754.1 MB sampled peak RSS. The ordered six-clip
screen recorded one completion, one stopped run and four inputs skipped
while host pressure was elevated. A combined Q5 and encoder-only Flash
Attention candidate built, but its clip 563 attempt stopped at the
preflight pressure check before launching inference. A subsequent attempt
started at level 1 and initialized the 67.31 MB encoder compute buffer.
It stopped at level 2 after 10.39 s, with 790.2 MB sampled peak RSS and no
transcript.

A separate 75.48-second ASCEND replay with Q5 and speakers enabled reached
decoder initialization before pressure level 2 stopped the run after 5.18 s.
Sampled peak RSS was 782.0 MB. The replay produced no transcript.

This establishes a successful short-file run with Q5 on the mapped
pipeline. Paired recognition accuracy, sustained performance and full
meeting delivery remain unverified. The 10.09 s duration includes CLI
startup, model initialization, both VAD passes and export.

Replay scripts, source checksums, logs and the scored transcript are under
`.cache/evaluation/whisper-q5-mapped-replay-20261217/`,
`.cache/evaluation/whisper-q8-mapped-replay-20261217/` and
`.cache/evaluation/whisper-q5-encoder-flash-mapped-20261217/`.

### Mixed-language terminology control on ASCEND (2026-12-17)

The AGT-01 development replay used the 48.50–64.75 s interval of
`ascend-spk7-ses1-mixed-dev`. The interval contains one reference occurrence
of `Hong Kong`, two of `postcard` and one of `台湾`. Match English terms
case-insensitively and accept the traditional spelling of `台湾`. Score the
full interval against the timed dataset annotation using the project CER and
English WER metrics. The parent audio SHA-256 is
`a0a9bb7e4bb1bf3abe479ddaba06084aa0d060eb8e6096a937a7e49870bf1eb6` and the
clip SHA-256 is `e6af42014ebaaad433d8f63a2185b4489bda33e435b9631e144af8e3e01ac69c`.

The network-denied CLI used Whisper Turbo Q5_0, automatic language selection
and `--no-speakers` on M2 Pro with 16 GB. Baseline CLI SHA-256 is
`81382e9bb2c0c8e7a08f7825b23d8bee8ebbb07f293b2f8e606d1c1a553daf4e`.

| Condition | Reference term occurrences matched | CER | English WER | Wall time |
| --- | --- | --- | --- | --- |
| Initial no-prompt run | 4/4 | 10/93 (10.75%) | 1/13 (7.69%) | 3.89 s |
| Initial prompt run | — | — | — | Stopped after 1.03 s |
| Paired rerun, no prompt | 4/4 | 10/93 (10.75%) | 1/13 (7.69%) | 3.78 s |
| Paired rerun, `-p 'Hong Kong、postcard、台湾'` | 4/4 | 10/93 (10.75%) | 1/13 (7.69%) | 3.39 s |

The baseline peaked at 847,757,312 bytes of sampled process-tree RSS and
pressure level 1. The prompted run reached decoder initialization before
the evaluator stopped it at pressure level 2 with 769,261,568 bytes sampled
RSS. The subsequent pair on CLI SHA-256
`355bb39935e2dbb3b3d01c226525bc032078201c326a23687f3b69d1db764870`
completed with observed pressure level 1. Both produced identical transcript
text and preserved the recognized terms. Measuring term recall gains requires
a separate annotated set containing baseline misses.

Logs, cropped fixture provenance and the paired runner are under
`.cache/evaluation/agent-terminology-20261217/`. The completed pair used
`run-bounded.py baseline 2` and `run-bounded.py prompt 2`.

### Qwen3 0.6B Q4 correction candidate (2026-12-17)

The Unsloth Q4_K_M conversion of Qwen3 0.6B is 396,705,472 bytes, 38.0%
smaller than the Q8_0 weight. The download used ModelScope through the local
port 7890 proxy. The file revision is `6091bc857fe0dffa19c581a7ccc7def1b126ff54`
and verified SHA-256 is
`ac2d97712095a558e31573f62f466a3f9d93990898b0ec79d7c974c1780d524a`.
The model card declares Apache-2.0. [Model card](https://www.modelscope.cn/models/unsloth/Qwen3-0.6B-GGUF)

The first attempts stopped at the level-2 host pressure preflight. A later
bounded screen ran under level-2 pressure with network access restricted to
loopback and a monitor for critical pressure. Ollama 0.11.8 imported the GGUF
in 1.36 s with 73,777,152 bytes peak sampled process-tree RSS. The product MCP
and Swift correction path used the existing Whisper Q5 draft for CoVoST 2
clip 681 and a 4,096-token context.

| Ollama Metal settings | Metal KV allocation | Sampled tree RSS | MCP outcome |
| --- | ---: | ---: | --- |
| FP16 KV, Flash Attention off | 448 MiB | 1,224,572,928 B observed before stop | Exceeded 1,100 MiB evaluation cap during model loading |
| Q8_0 KV, Flash Attention on | 238 MiB | 1,106,264,064 B peak | Completed in 0.906 s, no fallback |

The completed call preserved the source hash, paragraph ID, timing and speaker
fields. The stored ASR draft remained byte-identical. Both texts match all 11
reference words after normalization. The 0.906 s measurement covers the MCP
correction call, including local model loading, after the MCP connection opened.
The outer replay took 1.71 s. These figures were obtained under level-2 host
pressure and the two runs changed both Flash Attention and KV precision.

Using the latter settings, the real Swift client then ran the same frozen
12-paragraph, 255-character ASCEND control used for previous candidates. The
server used one inference slot and unloaded the model between requests. All
12 dictation responses contained an empty `<think>` prefix and were rejected
by the application guard. The meeting request failed response validation after
3.090 s. Dictation median request time was 0.624 s and the maximum was 0.700 s.
Retained text in both paths scored 27/255 character errors (10.59%) and 13/32
English word errors (40.63%), equal to the fixed raw draft. This control gives
0% relative error reduction against the product target of at least 20%.

The ASCEND reference SHA-256 is
`420797b269212b9fba5ce7ab18419cbb30f1c3bb0cfbdce3572846563ab74fb2` and the
fixed draft SHA-256 is
`8d7f789607c88ef0874772b46b622f1ce5feb223ecda83c0a695fba043fb808c`.
The Ollama profile, `measure-bounded.py`, `control.swift`, raw responses and
resource measurements are under `.cache/evaluation/qwen06-q4-correction-20261217/`.

An experimental Ollama template placed the empty `<think>` section in the
assistant prompt before generation. With the same Q4 weights, 4,096-token
context and Q8 KV settings, none of the 12 dictation responses emitted a
reasoning marker. Five proposals failed the guard and one accepted proposal
changed punctuation. The meeting returned valid ordered paragraphs in 2.959 s.
It retained all original text. Both modes still scored 27/255 CER and 13/32
English WER. Dictation requests took 0.616 s at the median and 0.669 s at the
maximum. In this run observed host pressure was level 1. The template resolved
the observed formatting failure. The candidate yielded 0% error reduction on
this control. The template and scores are in `Modelfile.prefill` and
`control-prefill-summary.json` in the same experiment directory.

### Apple Silicon speaker analysis threads (2026-12-17)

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

### Encoder-only Flash Attention paired Q5 screen (2026-12-17)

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

### Reusing Whisper's language-detection encoding (2026-12-17)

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
failure during language preparation. [Build patch](../cmake/whisper-reuse-language-encoder.patch)

### Reusing Whisper encoding for immediate retries (2026-12-17)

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

### File retry policy timing and quality screen (2026-12-17)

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

### Encoder Flash Attention with both reuse paths (2026-12-17)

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

### Silero CPU thread count on one hour of PCM (2026-12-17)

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

### Flash Attention and three-beam retry on a complete meeting (2026-12-17)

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

### HY-MT1.5-1.8B bilingual translation screen (2026-12-17)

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

### Whisper duration-bucketed encoder context (2026-12-17)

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

### Single-thread Whisper beam token processing (2026-12-17)

The probe ran Whisper's two per-token beam candidate and logits loops on one
CPU thread instead of creating worker threads for each token. Model compute
threads, five-beam search and encoder reuse were fixed. On five offline ASCEND
recordings, delivery took 45.10 s in the baseline and 46.71 s in the probe.
Time inside retry calls rose from 9.99 to 10.76 s. Each pair delivered
byte-identical JSON, and observed memory pressure stayed at level 1. The
measured candidate did not improve delivery time. The source, `serial-beam.py`
and raw results are under `.cache/evaluation/retry-policy-20261217/`.

### ERes2Net embedding thread count on M2 Pro (2026-12-17)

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

### Final translations under queue saturation (2026-12-17)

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

### Source interruption in the translation pipe (2026-12-17)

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

### Scoring a published file-task transcript (2026-12-17)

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

### Single-speaker paragraph DER bound on two far-field meetings (2026-12-17)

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

### Three- versus five-beam retry on the complete R8007 meeting (2026-12-17)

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

### Real-model translation queue saturation check (2026-12-17)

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

### SepFormer WSJ0-3Mix on short far-field Mandarin clips (2026-12-17)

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

### Linking separated tracks to meeting speakers (2026-12-17)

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

### Paused Qwen3-ASR MLX quantization comparison (2026-12-18)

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
