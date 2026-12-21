# 跨语言稳定性、远场归属与队列

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Streaming capture padding probe (2026-12-17)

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

## Eight-language streaming model screen (2026-12-17)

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
are recorded in [third-party notices](../../06-licensing/components.md). With cached weights,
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

## English spacing with a local frequency lexicon (2026-12-17)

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

## FireRed token boundaries as a spacing constraint (2026-12-17)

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

## Current full far-field meeting baseline (2026-12-17)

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

## Weak speaker evidence in the current meeting draft (2026-12-17)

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

## Translation queue deadline (2026-12-17)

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

## Translation queue under paced and burst input (2026-12-17)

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
