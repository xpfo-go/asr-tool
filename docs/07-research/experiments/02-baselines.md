# 语言提示、分窗、参考数据与指标

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Window Ablation and Convergence Decision (2026-12-21)

This paired ablation used the same current MLX adapter, the same Qwen3-ASR
1.7B 8-bit weight, the same audio, and the same scorer. Only the fixed window
length changed. The Mandarin long-form case had 42 character errors with both
60-second and 120-second windows. The 60-second run used 4.06 GiB peak sampled
process-tree memory and 14.34 seconds of inference. The 120-second run used
4.62 GiB and 14.66 seconds.

The Chinese-dominant code-switch case was decoded with the product's Chinese
language hint. Both window lengths had 97 character errors. English word error
rate was 23.71% with 60 seconds and 25.77% with 120 seconds. Inference took
7.04 and 7.33 seconds, with 4.09 and 4.61 GiB peak memory respectively.

The 60-second window remains the product candidate. The two cases are a
development ablation and do not establish independent generalization or a
global quality threshold. A new window policy should be reconsidered only if
multiple new sources reproduce a cross-window omission and a paired treatment
shows a net gain in text, key facts, and delivery cost. Raw outputs and hashes
are in `.cache/evaluation/convergence-ablation-20261221/result.json`.

## Qwen Language-Hint Ablation and Default (2026-12-21)

This ablation reused seven frozen development sources with the same Qwen3-ASR
1.7B 8-bit model, 60-second windows, temperature zero, no speaker analysis,
and the same scorer. Only the requested language hint changed between `auto`
and `Chinese`. Raw JSON outputs and the scored result are in
`.cache/evaluation/language-ablation-20261221/result.json`.

| Source | `auto` CER | `Chinese` CER | `auto` English WER | `Chinese` English WER |
| --- | ---: | ---: | ---: | ---: |
| FLEURS Mandarin replay | 5.52% | 5.52% | 66.67% | 66.67% |
| ASCEND spk12 ses3 mixed | 55.90% | 13.62% | 104.12% | 23.71% |
| ASCEND spk12 ses1 mixed | 14.47% | 13.44% | 27.69% | 23.08% |
| ASCEND spk7 ses2 mixed | 62.99% | 10.17% | 72.58% | 17.74% |
| CoVoST English QA 05 | 6.90% | 6.90% | 7.27% | 7.27% |
| CoVoST English QA 00 | 1.14% | 1.14% | 3.45% | 3.45% |
| CoVoST English QA 10 | 3.10% | 3.10% | 7.55% | 7.55% |

On all three mixed sources, `Chinese` improved CER, with the largest gain
coming from `auto` translating Mandarin content into English. On the three
pure English clips, the measured text and English WER were unchanged. This is
still a development ablation, not independent validation, and it does not
prove that every English recording is safe under a Chinese hint.

The product decision is to make an omitted language on Qwen file tasks use
`zh`, while preserving explicit `-l auto` for English-led or unknown speech.
Whisper tasks keep their historical automatic-language default. This removes
the high-cost failure mode for the project's Mandarin-led office workflow
without hiding the user's ability to select English or automatic detection.
The source change is in `src/tasks/file_task_command.cpp`. The frozen
`build-file-final-20261221` package and installed applications were not
overwritten, so a new package build is required before this default reaches a
trial bundle.

### First-window text language routing screen (2026-12-21)

**Question.** Could macOS `NLLanguageRecognizer` inspect the first window's
Chinese-prompt Qwen draft and automatically choose `Chinese` or `auto`, so a
user does not need to know the recording's dominant language? This is a
diagnostic over already-decoded frozen development outputs. No audio was
added, no ASR was rerun, and no product code or official reference changed.

The probe examined the first window text from one Mandarin FLEURS recording,
three ASCEND code-switch recordings, three short CoVoST English recordings,
and one long Earnings21 English call. It classified the Mandarin recording
as `zh-Hans`, all four English recordings as `en`, and only one of the three
mixed recordings as `zh-Hans`. The other two mixed recordings were labeled
`en`. This test measures the system language detector on ASR text, not the
underlying audio. A first-window label also cannot establish the language of
the rest of a long recording.

For the two mixed recordings labeled `en`, the already-scored same-audio
language ablation shows what an `en` to `auto` route would select relative to
the current Mandarin-led `Chinese` hint:

| ASCEND source | Detector label | `auto` CER | `Chinese` CER | Difference if routed to `auto` |
| --- | --- | ---: | ---: | ---: |
| spk12 ses1 | `en` | 14.47% | 13.44% | 4 more character errors |
| spk7 ses2 | `en` | 62.99% | 10.17% | 187 more character errors |

The mixed recording labeled `zh-Hans` (spk12 ses3) scored 55.90% CER with
`auto` and 13.62% with `Chinese`, so its detected label would route to the
lower-error condition on this sample. The detector therefore separated the
three mixed examples inconsistently, and the wrong route carried a large
content risk on one of them. These are reused development examples and do not
estimate real-world routing accuracy. The recognizer and ASR text are also
not independent evidence of what was spoken.

**Decision.** Do not add first-window language routing. Keep `zh` as the
omitted-language default for Mandarin-led Qwen file tasks and retain explicit
`-l auto` for English-led or unknown recordings. A safe automatic router
would need independent, representative validation and an uncertainty path
that avoids translating Mandarin code-switch speech. Given the current
evidence and the already documented long-English boundary, further tuning on
these same development samples has no decision value.

Probe source and output are in
`.cache/evaluation/language-ablation-20261221/nl-language-probe.swift` and
`nl-language-probe.log`; paired ASR scores are in `result.json` in the same
directory.

## Long English Boundary for the Language Default (2026-12-21)

The previous language-hint ablation did not include a long English call. This
paired check reused the 1,720.8-second Earnings21 mono recording
`earnings21-mono-4367318-dev` with the same Qwen3-ASR 1.7B 8-bit weight,
60-second non-overlapping windows, temperature zero, no speaker analysis, and
the same official reference. Only `auto` versus `Chinese` changed. Both tasks
completed successfully from the same audio hash.

| Hint | Paragraphs | Reference words | Word errors | English WER | Elapsed |
| --- | ---: | ---: | ---: | ---: | ---: |
| `auto` | 266 | 4,298 | 385 | **8.96%** | 98.23 s |
| `Chinese` | 243 | 4,298 | 808 | **18.80%** | 95.82 s |

The Chinese hint caused 423 additional English-word errors, mainly deletions.
The small elapsed-time difference was not controlled and has no product
significance. This is a single already-seen development recording, so it is a
boundary check rather than independent validation. It does establish that the
Chinese default is unsuitable for English-led files. The product rule remains
`zh` for omitted language on the Mandarin-led office path, with explicit
`-l auto` for English-led or unknown recordings. No automatic language router
is added on this evidence because the mixed-language `auto` failures show that
Qwen's own language label cannot reliably distinguish a Mandarin-led code-switch
from an English-led recording.

Raw outputs and the task databases are in
`.cache/evaluation/langzh-english-long-20261221/`. The reference and source
fingerprints are unchanged.

## Language-Default Candidate Package Verification (2026-12-21)

The source change was packaged separately as
`build-file-langzh-20261221`, using the existing local Qwen runtime and
offline build dependencies. The previous `build-file-final-20261221` package
and installed applications were left untouched. `asr-file verify` passed code
signing, the SHA-256 manifest, model links, MLX imports, FFmpeg and FFprobe.

On one frozen mixed-language recording, a real CLI task without `-l` produced
`settings.language=Chinese`, while a second task with `-l auto` produced
`settings.language=auto`. Both tasks succeeded and returned complete saved
drafts. The same two calls through the package's MCP entry returned
`qwen_language_mode=zh` and `qwen_language_mode=auto`, with both tasks in the
`succeeded` state. These are package and routing checks. They do not establish
independent recording quality or replace the pending office acceptance.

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
