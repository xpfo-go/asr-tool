# 听写显示、去混响与模型精度

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Long dictation display and streaming latency (2026-12-20)

**Problem.** A prompt response in the first minute does not guarantee that
the floating panel can keep up later. Separate the time spent waiting for
speech evidence, native processing, display work and stop handling. Keep
the existing 53 development inputs frozen. All speech here comes from the
[previous bilingual comparison](21-streaming.md#bilingual-streaming-models-on-mac-2026-12-20).
No new reference, validation or acceptance material was used.

### Mac floating panel

On M2 Pro 16 GB, 606 of 611 main-thread samples during a slow update
were in NSString boundingRect. Each partial measured the complete
document with unlimited height even though the viewport stops at 116
points. The panel now uses its maximum height above 256 characters or
768 UTF-8 bytes, measures smaller updates as before and reevaluates the
size after a revision. This display shortcut can leave extra room for
very narrow glyphs. It never truncates the editable destination or the
selectable text. The controller also reuses the same transcript for
insertion and panel display during a render.

Compiled both versions of FloatingPanel with swiftc -O. Concatenated
existing X-ASR endpoint text from the 20 mixed, single-channel far and
mobile replays, repeating for the longer history. At each offset preloaded
the prefix and applied the following 100 provisional events including
endpoints. Measured update and displayIfNeeded in an off-screen AppKit
window, excluding input construction and the UTF-8 equality check after
every event. Wall times in ms, nearest-rank P95. One pass per version,
with some CPU load from decoder runs.

| Approximate history | Characters before updates | Before median / P95 | After median / P95 |
| --- | ---: | ---: | ---: |
| Start | 0 | 1.86 / 2.98 | 1.28 / 1.90 |
| 30 minutes | 10,560 | 1,154.45 / 1,182.92 | 4.65 / 5.02 |
| 120 minutes | 42,390 | stopped before completion | 9.98 / 10.84 |

Stopped the old executable after collecting the 30-minute measurements.
The updated panel reached the bottom at all three lengths. An experimental
append-only text storage path was faster but changed laid-out document
heights, so it was discarded. These are isolated UI costs. They exclude
the microphone, input field accessibility writes, compositing and the
rest of the application. The two-hour live requirement remains open.

### Decoder alternatives on unchanged audio

Used the [X-ASR model card](https://huggingface.co/GilgameshWind/X-ASR-zh-en)
greedy setting, [sherpa-onnx blank penalty](https://github.com/k2-fsa/sherpa-onnx/blob/v1.13.8/sherpa-onnx/csrc/online-transducer-greedy-search-decoder.cc)
of 1 instead of 0, and separately four-path modified beam search. The
older blank penalty trial used a different recognizer. Same pinned
480 ms INT8 weights, continuous mode, 160 ms packets, two CPU threads,
2.4/1.6/10 s endpoints, network denied, no correction or second model.
All 26 control provisional streams matched the prior native service
event for event. Raw endpoints only. Opening counts use received sample
time and the existing aligned first two characters through endpoint,
including missing and negative cases in the denominator. The 461 units
come from the 20 non-English-only clips. Withdrawals include all 26.

| Configuration | Mixed CER | Far CER | Mobile CER | English WER | ≤700 ms | ≤1 s | Withdrawn |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Greedy | 14.20% | 19.58% | 4.16% | 18.32% | 18 | 126 | 0 |
| Blank penalty 1 | 13.24% | 18.28% | 4.04% | 18.62% | 19 | 133 | 0 |
| Four paths | 14.15% | 20.05% | 5.32% | 17.72% | 17 | 123 | 486 |

With blank penalty, mixed deletions fell from 370 to 237 and insertions
rose from 179 to 206. Six mixed recordings improved, four worsened and
one tied. Far-field insertions rose from 14 to 29, mobile from 16 to 20.
For a separate diagnostic, aligned fact_review tokens per recording by
Levenshtein distance. Unmatched reference numeric/calendar cues fell
from 17 to 15 of 226 and unmatched negation cues from 8 to 7 of 105.
Unmatched output numeric/calendar cues increased from 15 to 19. Negation
extras stayed at 3. These are literal cues including colloquial uses of
“一”, not verified fact errors. No automatic reference correction.
Unpaced processing totals were 87.94, 87.55 and 105.93 s in table order.
Final flush plus queue drain P95 was 56.4, 55.5 and 74.6 ms respectively
(linear percentile, 26 runs each). Queue used a no-op reviewer. Background
load varied. Keep the greedy default given the insertion and revision
costs and minimal gain in early correct text.

**One early preview.** Simulated an isolated 640 ms snapshot ending three
160 ms packets after the first packet with Silero probability ≥0.5.
Rechecked the trigger on only the available prefix. Used the current
model and normal end padding in a temporary stream. Never fed this
padding into the continuous recognizer. Tried only once at startup,
within the first 12 s, before any nonempty preview. On 20 recordings,
12 yielded an extra preview. Stable first annotated openings by 700 ms
rose from 1 to 2 of 20, with 19 additional characters withdrawn and
roughly 56 ms extra inference per attempt excluded from this optimistic
clock. One recording had no eligible trigger within the budget. No
deployment. Changing the decoding strategy again is unlikely to close
the gap without earlier reliable token emissions.

### Paced native timing

The desktop helper formerly sent each whole packet at its start, up to
160 ms early. It now waits for the last sample of the actual packet using
an absolute steady-clock deadline. STOP and QUIT still interrupt that
wait. This affects paced replay only. Earlier estimates based on received
sample counts still apply. Wall-clock onset measurements from the old
helper should not be pooled with these results.

Ran the 20 non-English-only openings with network denied, the original
X-ASR configuration and the new helper. Set time zero on receipt of
run_start, excluding model and file loading. Stopped after the first
preview with at least two normalized characters. All 32 provisional
events before STOP matched the corresponding unpaced prefixes. For
stability, used the full-recording endpoints from the control instead
of the early-stop finals. Matched their aligned openings back to the
timed events by received sample count.

| Interval | Median | P95 |
| --- | ---: | ---: |
| Annotated onset to audio packet end needed for any text | 1,080 ms | 1,584 ms |
| That packet end to first nonempty event at pipe reader | 45.8 ms | 49.5 ms |
| Annotated onset to any nonempty event | 1,128.8 ms | 1,631.3 ms |
| STOP command to run_end in these short replays | 44.9 ms | 47.8 ms |

Linear percentiles, one run per recording. Of 20 first openings, 12
matched through endpoint and only 1 arrived by 700 ms. All eight misses
remain in the denominator. The long wait precedes the first nonempty
result. This does not isolate learned emission delay from chunk scheduling,
right context or onset annotation uncertainty. It excludes Swift display,
actual device buffering and hardware release. No microphone target is
claimed. Next prioritize models with evidence of early stable emissions
and mixed-language accuracy before additional decoder or UI tuning.

Local evidence in `.cache/evaluation/live-latency-20261220/` includes
`panel.py`, `main.swift`, `old.swift`, `sample.txt`, `old.log`, `new.log`,
`build.py`, `run.py`, `summary.log`, `paired.py`, `paired.log`, `quick.py`,
`quick.log`, `clock.py`, `clock.log` and `onsets.log`. See the
[desktop checks](../../04-testing/records/04-2026-12-20.md#2026-12-20-长时间听写悬浮窗与原速回放).

## Bilingual token boundaries in continuous dictation (2026-12-20)

**Problem.** Shortening the wait for text must also preserve negation and
readable English. A native endpoint can occur inside an English word or
immediately before a punctuation mark. The old desktop always inserted a
line break, even when the model explicitly encoded a continuation.

### Screening existing streaming alternatives

Used the [same 26 development recordings and raw scoring](21-streaming.md#bilingual-streaming-models-on-mac-2026-12-20)
with network denied. Two CPU threads, 16 kHz mono, 160 ms packets,
greedy search, continuous state, same endpoint policy and tail padding,
no postprocessing, no speaker analysis. No change to the 53 development
inputs. The published chunk lengths are not first-correct-text delays.

- [Icefall streaming Zipformer large](https://github.com/k2-fsa/icefall/blob/master/egs/multi_zh-hans/ASR/RESULTS.md)
  reports WenetSpeech test-meeting CER of 8.13% for CTC and 7.91% for
  the transducer. Used Apache-2.0 sherpa-onnx INT8 conversions for
  [CTC](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-ctc-zh-int8-2025-06-30/tree/3717d18b4a5ed7f0988942e50aa17ec92a44af06)
  and [transducer](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30/tree/a65c41b60ff6b0a4da38b0e64eabf038861c2318).
  Verified file digests and used the exported 32-frame shift, 45-frame
  input. On the first mixed, far and mobile recording in the existing
  order, control CER was 14.99/18.91/5.26%, CTC 69.51/22.80/10.72%,
  transducer 73.90/21.76/7.02%. Respectively 4, 4 and 8 of 57 openings
  matched by 700 ms. Both Chinese variants missed 65 English words by
  edit count on the mixed recording versus 19 for the control. Ended
  this screen after those three pairs. No generalization claim.
- The [NVIDIA 3.5 streaming model card](https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b)
  lists Mandarin CER around 19–21% for the first set of FLEURS results.
  An earlier local offline screen also regressed substantially. Deferred
  another deployment. [VibeVoice streaming](https://huggingface.co/microsoft/VibeVoice-ASR-Streaming-1.5B)
  includes speaker-attributed decoding outside the live dictation scope.
  Neither was measured here.
- Tested the [unpunctuated bilingual export](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-x-asr-480ms-streaming-zipformer-transducer-zh-en-int8-2026-06-05.tar.bz2)
  of X-ASR 480 ms INT8, Apache-2.0. Verified archive SHA-256
  `14919f03b74d9001fc8f2689c2ab1ea42c436db269e8c809144492f41612bfff`.
  Same 48-frame shift and 61-frame input. Separate weights and vocabulary,
  so differences cannot be attributed solely to punctuation.

| Raw endpoints | Mixed CER | Far CER | Mobile CER | English WER | ≤700 ms | ≤1 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Current punctuated | 14.20% | 19.58% | 4.16% | 18.32% | 18/461 | 126/461 |
| Unpunctuated | 13.02% | 18.37% | 4.10% | 20.12% | 35/461 | 161/461 |

Both had zero normalized preview withdrawals. Received audio time is an
optimistic proxy including missed openings in the denominator. Only
1 of 20 first openings met 700 ms for either model. Unpaced compute
was 87.94 and 87.03 s respectively, excluding model load. Unpunctuated
mixed errors improved on nine recordings, tied on one and worsened on
one. It lost punctuation and English case. Unmatched literal mixed
negation cues rose from 4 to 9 of 54. Four new mismatches were 非 in
非常, so the cue count overstates actual negation failures. In the same
recording the reference and the current version contain 算不算 and
所以我就不去健身房. The alternative produced SOMETIMES in the first
passage and skipped a substantial stretch including the second phrase.
A human ruling is pending. No change to the official score or default
model. Further latency work needs a materially different approach.

### Desktop delivery without changing recognition

The [sherpa-onnx transducer result](https://github.com/k2-fsa/sherpa-onnx/blob/v1.13.8/sherpa-onnx/csrc/online-recognizer-transducer-impl.h)
keeps individual pieces before removing spaces from the rendered text.
Verified the first piece on all 247 endpoints from the pinned punctuated
model. If a word-start space is absent after a Latin letter, an initial
Latin continuation or apostrophe can stay attached. Also attach initial
sentence punctuation to the previous text. Only the X-ASR continuous
path sets the optional join hint. A reset without continuity, an empty
predecessor or an edited neighboring utterance breaks the link. Swift
retains the original per-utterance text for raw evaluation. No dictionary,
extra decoding pass, speaker model or timing adjustment.

| Desktop output | Visible boundaries before | Punctuation at a new line removed | Joined English fragments | Changed files |
| --- | ---: | ---: | ---: | ---: |
| Mixed | 111 | 16 | 5 | 9/11 |
| Far | 42 | 8 | 0 | 5/6 |
| Mobile | 37 | 7 | 0 | 3/3 |
| English | 22 | 14 | 1 | 6/6 |

All 26 event streams reproduced the original provisional text, IDs,
revisions and timings. With correction off, removing only newlines left
identical UTF-8 after every event. Delivered mixed English word edits
fell from 268 to 261 of 839, improving four recordings without a
regression. English-only word edits fell from 61 to 59 of 333. Mixed,
far and mobile CER were unchanged. The display preserves don't,
materials, technology, learning and Metal across cuts. Joining sw and
impool still produces swimpool where the reference has swimming pool.
This change cannot restore missing speech.

[Release app and regression checks](../../04-testing/records/04-2026-12-20.md#2026-12-20-连续听写的跨段英文与标点).
Local evidence in `.cache/evaluation/early-mono-20261220/` includes
`icefall.md`, `screen_score.log`, `plain_score.log`, `compare.log`,
`tokens/stderr.log`, `native.py`, `native.log`, `main.swift`, `display.log`,
`effects.py`, `effects.log`, `app.log`, `full-ctest.log` and `swift.log`.

## Mono speech gaps and calendar review (2026-12-20)

**Question.** Can a second listen recover words missed inside a continuous
recording? Reused 35 of the 53 frozen development inputs (13,209.44 s).
Checked media, primary outputs and existing reference manifests. No new
cases, edited references, speaker attribution or language model cleanup.
Original Qwen3-ASR 1.7B 8-bit drafts use fixed 60 s windows and a Chinese
hint for Mandarin and mixed speech, automatic language for English.

Used Qwen3-ForcedAligner 0.6B 8-bit at 80 ms resolution. 234 of 237
windows aligned. Excluded the three unaligned interiors. Independently
ran the existing Silero 6.2.0 CPU detector continuously on each mono WAV.
Look for at least 0.50 s between tokens, including recording edges, with
at least 0.48 s of 32 ms frames scoring 0.5 or higher. Replay every
candidate with two seconds of context on each side, same ASR and language,
network denied. 906.78 s of excerpts took 66.58 s summed decoding time,
excluding preparation, alignment and model load. Four candidates crossed
internal window cuts, one touched a recording edge. A speech detection
can reflect timing error, background voices, a pause or a disfluency.

Require two primary tokens on each side to occur uniquely and in order
in the short decode. Insert any intervening words for offline diagnosis
only. Compare complete transcripts against unchanged references. Original
counts were also checked on the untouched text.

| Development group | Candidates | Anchored | Nonempty | Original → diagnostic edits |
|---|---:|---:|---:|---:|
| Single-channel far field, 6 | 8 | 6 | 1 | 315 → 315 chars |
| Mixed conversation, 11 | 12 | 8 | 1 | 688 → 692 chars |
| Mandarin finance video, 6 | 0 | 0 | 0 | 116 → 116 chars |
| Phone conversation, 3 | 39 | 24 | 0 | 1,223 → 1,223 chars |
| Earnings calls, 3 | 117 | 93 | 1 | 907 → 906 words |
| English read, 6 | 2 | 2 | 0 | 15 → 15 words |

Of 133 anchored cases, 130 supplied nothing new. The far-field addition
increased insertions by two, the mixed addition was “have”, and the
call addition was “June”. Do not insert these words or issue 178 alerts.
The detector cannot find omissions whose neighbouring tokens absorb the
time. Stop tuning thresholds or clip lengths on these inputs.

### Calendar comparison and cross-cut playback

In the optional file check, recognize English month names even without
a day number, weekdays, common short forms and today/yesterday/tomorrow.
Compare qualifiers on a shared weekday too. Ambiguous words such as
“may” and “march” need additional context. Names, verbs, abbreviations,
relative dates and errors common to both models remain unresolved.
Use the existing number tag. Borrow token times along with text across
group boundaries. For a missing primary span, require both neighbouring
times for a focused clip. For a timed replacement keep the existing
local playback if only borrowed context is unavailable.

Reconstructed actual archive paragraphs and compared the same local
drafts before and after. All 16 prior Whisper alerts on 26 recordings
retained identical owners, text, categories and clips. Calls went from
8 to 9, mixed stayed at 7, English read at 0 and video at 1. A separate
OpenMOSS research comparison on 26 recordings retained all 21 alerts.
The comparisons share 17 recordings. The date issue motivated the change
and is a regression case. No independent estimate of precision or recall.

In downmixed 4386541, “35% higher than” ran into “We executed” at 120 s.
Whisper, the excerpt decode and supplied reference include “June”.
Keep this pending listening. The original draft and scores are unchanged.
The new clip covers 117.760–123.280 s, including context on both sides.
See [export checks](../../04-testing/records/04-2026-12-20.md#2026-12-20-英文日期与跨窗回听).

Local evidence in `.cache/evaluation/mono-gaps-20261220/` includes
`verify.py`, `align.py`, `vadrun.py`, `find.py`, `hear.py`, `recover.log`,
`stats.log`, `before.py`, `check.py`, `after3.log` and `clipfinal.log`.

## Single-channel dereverberation (2026-12-20)

**Question.** Can removing late room reflections reduce missed speech in
ordinary recordings? Used [NARA-WPE](https://github.com/fgnt/nara_wpe),
the open implementation of weighted prediction error based on Yoshioka
and Nakatani (IEEE TASLP 2012, 20(10), 2707–2720). Installed version
0.0.11 (MIT) only in the ignored experiment directory. Existing NumPy
2.2.6 and SciPy 1.18.1. No weight download, application dependency,
microphone array, reference signal or user-specific tuning.

Processed the complete 16 kHz float32 mono waveform. Hann STFT with
512-sample frames and 128-sample hop. One channel, default 10 taps,
3-frame delay and 3 iterations. Split frequency bins for memory only.
Verified transform round-trip within 1e-5 before filtering, finite output
and identical sample count after inversion. No gain normalization or
PCM clipping. Paired original and processed decoding in alternating
order per recording under OS network denial on M2 Pro 16 GB. Same
loaded Qwen3-ASR 1.7B 8-bit, temperature zero, fixed 60 s cuts, sample
ranges, token budgets and language settings as the gap study. Every
original transcript reproduced exactly. No speaker analysis or editing.

| Development group | Errors | Deletions | Insertions | Better / tied / worse | Worst file | Preprocess s | Decode s |
|---|---:|---:|---:|---:|---:|---:|---:|
| Far field, 6 single-channel excerpts | 315 → 318 / 2,150 chars | 228 → 226 | 18 → 25 | 3 / 2 / 1 | 32.52 → 32.25% | 3.93 | 27.37 → 27.40 |
| Mixed, 11 | 688 → 677 / 6,361 chars | 225 → 220 | 146 → 148 | 2 / 7 / 2 | 18.22 → 18.22% | 11.58 | 61.02 → 60.85 |
| English read, 6 | 15 → 14 / 333 words | 1 → 1 | 1 → 1 | 1 / 5 / 0 | 7.55 → 7.55% | 1.85 | 9.85 → 9.75 |

Mixed CER fell from 10.82% to 10.64%, above the 10% meeting and 8%
dictation targets. One file (spk12 ses3) accounts for 15 fewer edits,
including a change between Han phonetics and repeated “bla”. The other
ten files together added four. English-only word errors went from 204
to 205 of 839 despite deletions falling from 77 to 73. Far-field CER
rose from 14.65% to 14.79%. A changed 不 in R8007 M8010 warrants listening.
No new fact or generalization claim. No measured room impulse response,
independent validation, or conclusion about other enhancement methods.

One pass per condition. Timings exclude model load and export, include
the preprocessing round-trip check in the separate preparation column,
and lack thermal controls. Peak MLX allocation 4,146,462,696 bytes.
Keep unfiltered input. Do not tune WPE on these files or spend full phone
and earnings reruns on this setting. Evidence under the same local
`mono-gaps-20261220/` directory includes `clean.py`, `clean.log`,
`decode_clean.py`, `wpe.log`, `score_wpe.py` and `score_wpe.log`.

## Single-channel speech enhancement with GTCRN (2026-12-20)

Compared the same 23 inputs with [GTCRN, ICASSP 2024](https://ieeexplore.ieee.org/document/10448310)
via [sherpa-onnx](https://k2-fsa.github.io/sherpa/onnx/speech-enhancement/models.html#gtcrn-simple)
1.13.8. The [upstream code](https://github.com/Xiaobin-Rong/gtcrn)
has an MIT license. The 523 KiB ONNX release stayed in the experiment
cache. No redistribution decision. Model SHA-256
`e77603ac0c23dac3227dd2d7135b3a585cbee2679048aecfa886657d3ae1b534`.

Run one CPU thread on each complete original 16 kHz mono float waveform.
Append 512 silent samples for the final frame, crop back to the original
sample count and check finite values. A four-second central correlation
check peaked at zero lag on all 23 within ±1,024 samples. No gain or
clipping, no stacking with WPE. Reuse the freshly reproduced unfiltered
Qwen controls above. Same ASR model, language, budgets, windows and
network denial. Judge full development transcripts. Separately project
deletions to the original quiet and overlap groups using the
[earlier RMS method](20-omission.md#offline-gain-and-missed-utterances-2026-12-20).
This does not quantify input noise or identify who spoke a given word.

| Development group | Errors | Deletions | Insertions | Better / tied / worse | Worst file | Denoise s | Decode s |
|---|---:|---:|---:|---:|---:|---:|---:|
| Far field, 6 single-channel excerpts | 315 → 323 / 2,150 chars | 228 → 230 | 18 → 21 | 3 / 0 / 3 | 32.52 → 31.17% | 15.25 | 27.14 |
| Mixed, 11 | 688 → 676 / 6,361 chars | 225 → 216 | 146 → 149 | 5 / 0 / 6 | 18.22 → 17.76% | 40.06 | 61.08 |
| English read, 6 | 15 → 22 / 333 words | 1 → 3 | 1 → 2 | 0 / 2 / 4 | 7.55 → 11.32% | 7.29 | 9.82 |

Mixed English edits fell from 204 to 201 of 839, deletions 77 to 73.
On the lower RMS quartile, original → WPE → GTCRN deletions were
63 → 63 → 56 of 1,325 mixed characters, and 1 → 1 → 1 of 275 far-field
characters. Far-field utterances with some overlap accounted for
216 → 213 → 214 deletions of 1,134 characters. These groups use the
original audio levels, unchanged labels and reference order throughout.

Although quiet mixed speech lost fewer characters, six mixed recordings
regressed. The comparisons include “needn't” vs “needed”, name spelling
and a possible extra 不. Pending listening. Far-field CER rose to 15.02%
and English reading WER to 6.61%. Filtering is slow relative to decoding.
The two stages ran partly concurrently across different files, so do
not sum their timers as end-to-end latency. Keep the original input,
stop tuning enhancement on these recordings and return to model quality.
Local files in `mono-gaps-20261220/` include `gt.py`, `gt.log`,
`decode_gt.py`, `gtasr.log`, `score_gt.py`, `score_gt.log` and `weak.log`.

## Sentence playback at an unaligned final token (2026-12-20)

**User problem.** Three windows in the [gap study](#mono-speech-gaps-and-calendar-review-2026-12-20)
required playing a whole minute to locate a sentence. Ran the pinned
Qwen3-ForcedAligner again on these three original mono intervals. One
final token began exactly at 60.00 s. Two ended at 60.16 and 60.24 s.
Each earlier timestamp was in range. In a diagnostic with an extra second
of silence, two windows passed and one still failed. With the following
second of real speech all three still extended past the cut. No padding
or borrowed audio is needed for the shipped source change.

Keep the original complete-text and monotonicity checks. If only the
last token violates the timing limit, starts no later than the end and
has a finite ordered span, keep the timed prefix as partial playback.
Store the final token without a timestamp. Split only where the following
word has a verified start. A final untimed word stays in the last
paragraph. Invalid sequences, multiple overruns, text changes or missing
prefix still get full-window playback. The strict scoring API still
rejects partial alignments. Meeting mode preserves these sentence ranges
with unknown speakers. Do not infer a person's identity from the prefix.

Reassembled archive paragraphs for the same 35 recordings, with the
same ASR windows and 234 unchanged full alignments. All original text
and timestamps in the ASR windows were retained. The three formerly
window-only intervals supplied 489 timed tokens. Their three untimed
tails are still present in the raw text.

| Source | Interval s | Timed tokens | Paragraphs | Longest playback s |
|---|---:|---:|---:|---:|
| SpeechIO Mo78NorEv-A-1 | 0–60 | 216 | 1 → 8 | 14.80 |
| Earnings-21 4367318 | 720–780 | 133 | 1 → 6 | 15.20 |
| Same call | 1440–1500 | 140 | 1 → 15 | 7.92 |

Overall paragraph count went from 1,993 to 2,019. The independent
Whisper and OpenMOSS comparisons retained 17 and 21 alerts respectively.
The only changed alert interval was the amount near 720 s. Including
the newly timed word after the cut extended the clip from
716.960–721.520 to 716.960–722.960 s. These results measure navigability
and source integrity. No claim about true word onset accuracy.
See [native file, Swift and Agent checks](../../04-testing/records/04-2026-12-20.md#2026-12-20-末词越界时的分句回听).
Local evidence under `.cache/evaluation/mono-precision-20261220/`
includes `original/`, `seek.py`, `seek.log`, `archive.py` and `archive.log`.

## Decoder precision on mono recordings (2026-12-20)

**Question.** Does the deployed 8-bit conversion cause enough English
omissions or factual errors to justify the full BF16 memory cost?

Used the [MLX 8-bit](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit)
and [MLX BF16](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-bf16/tree/e1f6c266914abc5a46e8756e02580f834a6cf8a7)
exports of Qwen3-ASR 1.7B. Both cards identify the same upstream
checkpoint family, Apache-2.0 and MLX Audio 0.3.1 conversion. The
BF16 file hash agrees between the Hugging Face and ModelScope manifests.

| Weight format | Bytes | SHA-256 |
|---|---:|---|
| 8-bit | 2,463,307,541 | `bf304b009cc7eca79283056f787b44c952d24ac22cec787b39732bba3c23c13c` |
| BF16 | 4,076,186,653 | `2f080a3b769ae469aeaaa2dcb9e13a94141e54c9e6d5a7aa63392e0dc5a51789` |

Checked vocabulary, merges, tokenizer, prompts, generation configuration
and preprocessing hashes. Model configurations differ only in the two
quantization entries (affine, group size 64). Direct safetensors comparison
found all 397 audio tower tensors and 113 other BF16 tensors byte-identical.
The remaining 197 decoder tensors are stored as 8-bit values with scales
and biases in the current model. This compares two released exports on the
same machine. It does not test a quantized acoustic encoder.

On M2 Pro 16 GB, ran separate network-denied MLX 0.32.5 processes with
MLX Audio 0.6.12 and a 256 MiB allocator cache. Load once per format.
Reused 29 frozen development inputs, no reference text, extra prompts,
speaker assignment, cleanup or filtering in inference. Fixed 60 s bounds,
greedy decoding, automatic language on English and Chinese on other files.
Verified source, reference and output hashes, all 67 window ranges and
budgets, sample coverage and completeness. The 8-bit pass reproduced
each stored window exactly. Both exports completed without repetition
flags. Compare chronological full files against original references.

| Group | 8-bit → BF16 errors | Delete | Insert | Better / tied / worse | Worst file | Decode s |
|---|---:|---:|---:|---:|---:|---:|
| Single-channel far field, 6 | 315 → 309 / 2,150 chars | 228 → 227 | 18 → 20 | 3 / 3 / 0 | 32.52 → 31.71% | 26.69 → 39.09 |
| Mixed conversation, 11 | 688 → 693 / 6,361 chars | 225 → 227 | 146 → 149 | 1 / 7 / 3 | 18.22 → 18.22% | 59.51 → 82.57 |
| Finance video, 6 | 116 → 113 / 5,057 chars | 21 → 21 | 12 → 11 | 1 / 5 / 0 | 3.92 → 3.92% | 71.66 → 100.50 |
| English read, 6 | 15 → 15 / 333 words | 1 → 1 | 1 → 1 | 0 / 6 / 0 | 7.55 → 7.55% | 9.77 → 13.43 |

Mixed English word edits rose from 204 to 207 of 839. Deletions stayed
at 77. On the existing English alignment no previously deleted position
became an exact hit. Mixed lower-volume deletions fell from 63 to 62
of 1,325 characters, while far-field deletions on utterances with
overlap fell from 216 to 215 of 1,134. Mixed CER is 10.82% vs 10.89%,
above both the 10% meeting and 8% dictation targets.

In spk12 ses4, 8-bit “不是开了吗” and BF16 “开了嘛” differ on a negation
cue. A rhetorical question can carry different nuance. The entire video
gain came from gIvg5f_U7PE-0 near 187–194 s. The reference has 就近,
8-bit 旧金山, BF16 就近, Whisper 就今 and OpenMOSS 旧京. The earlier
mention of 旧金山 around 148 s is in a different decode window. No
assumption of context leakage or adjudication from model agreement.
Keep both cases pending listening. No change to official references.

All 29 BF16 decodes took longer. Totals were 167.63 vs 235.59 s
(+40.54%), load 1.24 vs 1.96 s and peak MLX allocation 3.86 vs
5.36 GiB. One run per file, 8-bit first, no thermal controls, weight
download active during part of the 8-bit pass. Timings exclude file
setup, model verification, alignment, secondary checks and delivery.
Peak MLX allocation is separate from total system memory.

**Decision.** Keep the 8-bit model. No new user installation or default
change. Neither missed mixed speech nor overlapping speech improved
consistently enough to justify more precision or longer trials on phone
calls. Prioritize a different acoustic model with published code-switching
evidence over more decoder precision settings. No independent acceptance
inputs opened. Local evidence in `.cache/evaluation/mono-precision-20261220/`
includes `hf.json`, `tensors.py`, `tensors.log`, `run.py`, `q8.log`,
`bf16.log`, `metrics_compare.py` and `finalmetrics.log`.

## MiMo on mono office recordings (2026-12-20)

**Question.** After the Qwen decoder precision comparison, can a
different acoustic encoder preserve more mixed English and concurrent
speech without adding wrong words? The [MiMo model card](https://huggingface.co/XiaomiMiMo/MiMo-V2.5-ASR/tree/cb2325e0a1fc8c2f61f315246bd0057fdc63bbd3)
recommends automatic language selection for code switching. Its public
claims motivated this screen. They do not establish performance of a
4-bit conversion on this Mac.

**Local implementation.** MLX 0.32.5 and mlx-audio 0.6.12. Verified
the [decoder](https://huggingface.co/mlx-community/MiMo-V2.5-ASR-MLX/tree/69813f0d57fb9bb5328735c4e907a4558b47d341)
(4-bit, group size 64) and [audio tokenizer](https://huggingface.co/mlx-community/MiMo-Audio-Tokenizer/tree/6d451ed9a73024b4d33b87afa69e0dfd40d8f306)
against the pinned repository manifests. The two weight SHA-256 values
are `b96730328d6af2a412cf49e181734bb9f1060c7e64d76884723734a5d25bb01c`
and `7ce3493b01ac8b2c873256cdfe26ad049ea521b290cf65532afcfb1c9661a5c1`.
The upstream ASR card says MIT, the conversion metadata and license file
say Apache-2.0 and the conversion card also points to upstream terms.
Review redistribution separately. No third-party installation changes.

**Fair input.** Same mono PCM, 60 s nonoverlapping windows and primary
Qwen drafts as the previous comparison. Resample each file from 16 to
24 kHz once with scipy.signal.resample_poly. Preserve original sample
bounds. Follow the [upstream input recipe](https://github.com/XiaomiMiMo/MiMo-V2.5-ASR/blob/main/src/mimo_audio/mimo_audio.py)
by encoding 30 s chunks independently inside each window, merging a
terminal fragment shorter than 960 samples, concatenating codes and
padding the last group once. The eight codebooks represent one channel.
Use the fixed instruction 将音频内容转换成文字格式 and the upstream
automatic assistant prefix `<think>\n\n</think>\n` without a language
tag. Two separate network-denied processes with strict local loading
kept audio and text models out of memory at different times. Use greedy
MLX sampling, EOS or EOT required, budget max(64, floor(32 × seconds)).
No reference text, prompt tuning, secondary correction or speaker cues
in decoding. This tests a local implementation, not official CUDA scores.

**Prompt controls.** With the actual tokenizer, the stock automatic
ending decoded to ` thinking\n\n response\n<chinese>`. The explicit
English suffix decoded to `<ely work all>`. For the experiment, check
and remove the language suffix of the correctly encoded Chinese prefix.
Verified all text IDs, fillers, speech codes and empty slots against a
separate construction of the reference input on 67 main and 9 control
windows. On the first window of the lexicographically first file of
each group, unsplit codes exactly matched the installed encoder.
On those same four full files the errors were as follows.

| Group | MLX auto, whole window | Corrected auto, whole window | Corrected auto, 30 s encoding | Qwen |
|---|---:|---:|---:|---:|
| Mixed speech, 387 chars | 49 | 53 | 48 | 52 |
| Single-channel far field, 386 chars | 61 | 60 | 58 | 56 |
| Mandarin video, 901 chars | 31 | 29 | 29 | 28 |
| English read, 58 words | 3 | 3 | 3 | 2 |

The prompt correction alone had inconsistent effects. Keep the
preselected upstream input scheme for the full comparison. No
per-recording choice between modes.

**Whole-file results.** Compared the archived 1.7B 8-bit Qwen runs
(Chinese for Mandarin and mixed speech, automatic for English) with
MiMo on the same 29 development recordings. Checked original source,
reference and result provenance, exact sample coverage, 67 stop tokens
(all EOS), token budgets and output reconstruction. Neither run raised
an exact repetition flag. No new recordings or changes to references.

| Group | Qwen → MiMo edits | CER or English WER | Delete / insert / substitute | Files better / tied / worse | Worst file |
|---|---:|---:|---:|---:|---:|
| Mixed, 11 | 688 → 751 / 6,361 | 10.82 → 11.81% | 225/146/317 → 222/197/332 | 4 / 1 / 6 | 18.22 → 18.22% |
| Single-channel far field, 6 | 315 → 430 / 2,150 | 14.65 → 20.00% | 228/18/69 → 344/19/67 | 1 / 0 / 5 | 32.52 → 33.06% |
| Mandarin finance video, 6 | 116 → 123 / 5,057 | 2.29 → 2.43% | 21/12/83 → 19/14/90 | 1 / 0 / 5 | 3.92 → 4.39% |
| English read, 6 | 15 → 22 / 333 | 4.50 → 6.61% | 1/1/13 → 4/3/15 | 0 / 2 / 4 | 7.55 → 11.32% |

Lower-volume mixed deletions fell from 63 to 45 out of 1,325 characters.
Other mixed deletions rose from 162 to 177. Mixed English word errors
rose from 204 to 216 of 839 (deletions 77 → 66, insertions 42 → 58,
substitutions 85 → 92). In one whole-file word alignment, 13 previously
deleted words became exact hits and seven hits became deletions.
Recovered words included “Leiden” and “when I was in”, while “Harbin”
and two occurrences of “facility” lost exact matches. Words of at least
six letters matched at 215 → 218 of 242 positions. This is a length
diagnostic, not a terminology score.

Deletions on far-field utterances touching overlap rose from 216 to 305
of 1,134 characters. Fully deleted reference units of length ≥3 rose
from 9 to 14 of 121, versus zero in both mixed runs out of 213 units.
Unmatched mixed negation cues rose from 2 to 3 of 54, extras fell from
2 to 0. Two of 81 Chinese numeral characters lost alignment vs zero
previously. Character matches cannot adjudicate amounts or meaning.

**Listening evidence.** Reused the product fact comparison with the
alternative window text and the Qwen playback index. Ten differences
(5 negation, 2 number, 3 language) produced ten sample-verified clips.
In ASCEND spk12 ses2 at 226.80–231.60 s, both Qwen and Whisper produced
“needn't”, MiMo produced “needed”, the reference says “needs”. A model
vote would hide this discrepancy. Keep pending human review. No text
replaced and no candidate presented as a human finding.

**Cost and decision.** On 3,244.84 s of mono audio, Qwen took 167.63 s
vs MiMo 455.60 s including resampling and 76.86 s of acoustic encoding
(2.72×). MLX allocation peaked at 3.86 GiB for Qwen, 3.89 and 4.86 GiB
in separate MiMo processes. These are single runs on the same M2 Pro
under varying load. Timings exclude model load, verification, persisted
intermediate files between stages, playback alignment and delivery.
Keep Qwen. No default switch, dual-decoder deployment or prompt sweep.
The low-volume gain does not justify more insertions and missing turns
elsewhere. The mixed meeting and dictation gaps remain 0.82 and 2.82
percentage points. Local evidence in
`.cache/evaluation/mono-model-20261220/` includes pinned manifests,
`fetch.py`, `mimo.py`, `encode.py`, `decoder.py`, `prompt_check.log`,
`exact.log`, `compare.log`, `diagnose.log`, `listen.log` and `listen/`.
Removed only the two temporary weight files after verification.
