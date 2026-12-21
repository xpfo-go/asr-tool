# 语音归一化、翻译事件与故障恢复

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Literature-guided Review Diagnostics (2026-10-16)

`decoding_reviews` records original/candidate text, uncalibrated model scores,
selection, and rejection reasons in JSON only. It does not add a manual selection
step or change the delivered transcript. Paired checks on five public replays and
the authorized private meeting preserved text, segments, speaker turns, and
accepted corrections exactly. The private text difference remains 20.94%.
See [research and bounded keyword-spotting results](../literature.md).

## Offline Audio Normalization (2026-10-16)

The subsequent offline change levels audio and unions original/normalized VAD
coverage while retaining original PCM for speakers. Across 11 public development
cases, R8001 CER improves from 64.20% to 54.24%, three AMI excerpts improve from
27.75% to 26.14% weighted WER, and all four nonspeech controls emit no text.
The authorized private comparison improves from 20.94% to 20.44%. Text attribution
has mixed public outcomes. Full paired metrics, failed variants, resource costs,
and limitations are in [the accuracy record](../meeting-accuracy.md#offline-volume-normalization-and-speech-coverage).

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
