# 静音、内存与长文件耗时

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Digital-silence hallucination in the live pipeline (2026-12-17)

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

## CTranslate2 OPUS runtime screen (2026-12-17)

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

## File PCM lifetime before decoding (2026-12-17)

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

## Shared file PCM buffer for preprocessing (2026-12-17)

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

## File Whisper load order on macOS (2026-12-17)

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

## Encoder Flash Attention with DTW (2026-12-17)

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

## Local Whisper Turbo Q8-to-Q5 conversion (2026-12-17)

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

## Reading file PCM by decode window (2026-12-17)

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

## Memory-mapped PCM for Silero preprocessing (2026-12-17)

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

## Mapped PCM in the macOS file pipeline (2026-12-17)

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

## Whisper Turbo Q5 after mapped preprocessing (2026-12-17)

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

## Mixed-language terminology control on ASCEND (2026-12-17)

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

## Qwen3 0.6B Q4 correction candidate (2026-12-17)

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
