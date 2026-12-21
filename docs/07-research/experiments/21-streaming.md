# 开发集审计、停顿与双语听写

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Frozen development-set audio audit sample (2026-12-20)

**Question.** After stopping repeated decoder and preprocessing tuning,
estimate which existing reference disagreements merit source-audio review.
Use an auditable sample that includes correct-as-scored units, then sample
the remaining error types separately. This is diagnostic work on frozen
development audio, not another dataset addition or an independent test.

**Frozen draw.** Applied `tests/evaluation/mono_audit.py` to the existing
11-file ASCEND mono mixed-speech `quality-q8-60` run. The verified
population contains 213 reference units. With seed `20261220`, sampled 25
uniformly at random before inspecting their outcomes. Ten of these units
match the baseline output under the existing alignment. Separately selected
three units from each remaining deletion, insertion, substitution, and
multiple-error stratum, for 37 clips total and 174.65 seconds of audio.
The unreviewed stratum populations were 22 deletions, 5 insertions, 25
substitutions, and 87 multiple-error units. Because the error strata are
oversampled, their counts cannot estimate the corpus-wide cause rate.

Each selected item was checked against the frozen manifest and source
audio. Existing Whisper Turbo and FireRed AED outputs are retained as
separate-architecture comparison candidates, not votes. The audio-only
clips are separated from the mapping containing transcript and model text
in `.cache/evaluation/mono-review-20261220/packet/`. Draw SHA-256 is
`bee52f8d3577fb0fdaa173702a52ecf06a47ebff8ff3d7a147349788cc8fbc2f`.
packet SHA-256 is
`3a8412e97448bf52b9c555c24d10a9a3cd774df8c5e7488a1553b4b055d9c074`.

**Status and limits.** The blind audio batch is prepared, but source
listening and the two-reviewer adjudication have not been completed. No
reference, original score, or official CER was changed. Until review is
complete, candidate disagreement does not establish whether the audio,
reference, or any decoder is correct. Any resulting diagnostic score must
be reported separately from the official score and cannot establish
generalization beyond this repeatedly used development set.

## Qwen3-ASR upstream implementation check (2026-12-20)

**Question.** Is a newer Apple Silicon inference implementation available
that warrants replacing or rerunning the current local candidate?

The isolated evaluation environment contains `mlx-audio` 0.6.12. Retrieved
the current upstream `main` versions of its Qwen3-ASR implementation,
configuration, and batched-ASR tests. Each file has the same SHA-256 as the
corresponding `v0.6.12` tag. The upstream
[Qwen3-ASR repository](https://github.com/QwenLM/Qwen3-ASR) continues to
document the 0.6B and 1.7B model family. Its
[streaming inference instructions](https://github.com/QwenLM/Qwen3-ASR#streaming-inference)
specify the vLLM backend, which is not a drop-in native MLX path for this
Mac product.

The matching file SHA-256 values were `6aea07428dd7152e9068e22d47fa4a2f66eb4c492500b5e6a248729058da2bce`
for `qwen3_asr.py`, `3140f69885ecc9ee2682c8aa3c815d479299ee42bfcce241955d678c1ca9015c`
for `config.py`, and `f014f3ef89c450c4c644f7b476b32cedae617cc238ca08307bb4f44992e05c0d`
for `test_qwen3_asr_batched.py`.

**Decision.** No newer Qwen3-ASR MLX implementation was found in the
upstream files checked, so do not spend the next iteration redownloading or
repeating the same model comparison. Retain the measured local Qwen 1.7B
offline candidate and the existing separate real-time recognizer. Revisit
when upstream changes the ASR implementation, publishes a new model family,
or provides a supported Apple Silicon streaming backend. This source check
does not show that current recognition meets product targets.

## Paired two-window decoding (2026-12-20)

The [four-window run](20-omission.md#fixed-window-batch-decoding-2026-12-20) had a
historical timing control. This follow-up alternated sequential and
two-window order by recording within one loaded Qwen3-ASR 1.7B 8-bit
process. Same MLX Audio 0.6.12, greedy decoding, language, source and
60 s windows. Group only two complete windows, decode remainders
sequentially. The 14 eligible development files contain 204 windows.
Nine shorter mixed recordings did not run. Python socket connections
were blocked and Hugging Face offline flags set. This harness does not
establish OS-wide network isolation. No new audio, cleanup or relabeling.

| Source | Decode seconds | Errors | Delete | Insert | Changed windows |
| --- | ---: | ---: | ---: | ---: | ---: |
| RAMC mono phones, 3 | 313.10 → 230.57 | 1223 → 1227 / 22217 chars | 302 → 305 | 358 → 360 | 31/97 |
| Earnings-21 mono calls, 2 | 182.27 → 134.90 | 689 → 697 / 7922 words | 264 → 265 | 113 → 120 | 11/54 |
| Earnings-21 downmix, 1 | 63.86 → 46.58 | 218 → 218 / 2715 words | 89 → 89 | 39 → 38 | 6/19 |
| ASCEND mixed, 2 | 22.32 → 19.32 | 312 → 311 / 2722 chars | 105 → 106 | 74 → 71 | 2/8 |
| SpeechIO finance, 6 | 69.13 → 57.33 | 116 → 117 / 5057 chars | 21 → 21 | 12 → 13 | 4/26 |

Checked source, reference and baseline hashes, coverage, budgets and
the exact sequential transcript for every file. All 14 decoded faster,
650.68 → 488.70 s summed (24.89% less time). MLX peak 4,177,975,588 →
4,187,641,408 bytes. One pass per setting, no load controls or export,
alignment, speaker analysis or startup costs. Two files improved, eight
tied and four regressed. Mixed English errors and deletions stayed at
78 and 27 of 368. The largest regression was 4384683 (+8 words).
Its eight lost literal MONEY matches include overlapping tags. At
240–300 s, “$3.91 billion” became “3.91 billion dollars” and “$364 day”
became “364 day”. Symbol differences and units preclude treating these
as eight changed values. The automated comparison issued no alerts.
No human adjudication. Keep sequential decoding and stop batch-width
experiments. Evidence in `.cache/evaluation/batch2-20261220/` includes
`pair.py`, `manifest.json`, `score.py`, `score.log` and paired results.
The runner uses the archived `terms-20261219/resume/fast.py` implementation.

## Pauses before forced live cuts (2026-12-20)

Tested a causal alternative to extending the maximum duration or globally
lowering the trailing silence threshold. Retain native bilingual Zipformer
endpoint rules. Once at least 5 s and a nonempty preview have arrived,
also end the utterance when the last 320 ms have under 1% of the current
utterance's mean square power. No future input. The same resident 0.6B
8-bit Chinese Qwen reviewer and Swift fact checks were used in both arms.
Replayed existing 16 kHz mono development inputs in 160 ms packets without
pacing. Used archived controls, no boost, speakers or text correction.
Verified hashes, final IDs, zero-only skipped gaps and displayed texts.

| Development replays | Endpoints | Internal cuts | Endpoint errors | Delivered errors | Delivered deletions / insertions | Stable within 700 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ASCEND 11 | 133 → 183 | 103 → 79 | 1825 → 1775 | 1339 → 1289 / 6361 | 665/132 → 642/124 | 40 → 29 / 213 |
| AliMeeting single channel 6 | 68 → 69 | 55 → 52 | 845 → 838 | 723 → 711 / 2150 | 619/16 → 606/17 | 9 → 8 / 147 |

Internal cuts exclude the last endpoint and fall strictly inside a
reference unit. Opening stability uses the first two aligned characters
through the streaming endpoint and audio time, excluding inference and
rendering delay. On mixed speech 6 improved and 5 regressed. The biggest
gain was spk12 ses3 (−55), the biggest loss spk20 ses4 (+39). English
errors fell 339 → 321 but deletions rose 162 → 169 / 839. Withdrawn
preview characters rose 492 → 549. One accelerated replay queue fallback
on spk20 ses3. Far-field had three gains, two ties and one loss (M8010,
+16), with one failed review on M8004 in both arms. Do not adopt.
Keep all subsequent comparisons on the original segmentation. Local
evidence in `.cache/evaluation/pause-live-20261220/` includes `build.py`,
`pause.cpp`, `replay.py`, `measure.py`, `score.log`, `base/` and `pause/`.

## Spoken English negatives in live review (2026-12-20)

**Problem.** The bilingual Zipformer emits English words without normal
punctuation. Both review layers could miss the negation in “WE DONT
APPROVE” yet reject “We don't approve”. The previous Swift implementation
failed five new assertions including removal of the negative, and the
native test failed on a matching contraction. These guard tests measure
specific behavior, not the frequency of meaning changes in speech.

**Source build.** Treat common unpunctuated English negative contractions
as protected streaming content. Only the optional resident Qwen reviewer
opts into recovering an apostrophe. Compare the source spelling with a
corresponding apostrophized form when an English subject pronoun and the
following word agree. Match whole words and preserve the rest of the fact
checks and the edit bound. Keep the streaming and reviewed strings in
the engine event. Matching is internal only. Do not rewrite a draft with
a regex. No new model calls, post-editing, vocabulary, gain, endpoint
changes or file retry changes. The strict live path and Swift cleanup
also protect bare forms against deletion. The relaxation is disabled for
the default Whisper reviewer. A bare form can be an ordinary word such
as “cant” or “wont”, so conservative rejection can still occur.

**Paired replay.** Rebuilt the native desktop service and rendered both
event logs with the respective Swift Transcript and LightCorrection.
Verified checksums of mono sources and engine binaries, identity of
every provisional event except elapsed time, plus identical endpoint
times, IDs, original text and full acoustic review hypotheses. Compared
unpaced engine runs with archived original-segmentation controls. No queue
or deadline fallback in the paired runs. A failed review on M8004 was
unchanged. Both runs used the same network-denied Qwen 0.6B 8-bit worker.

| Development audio | Changed endpoints | Delivered errors | Delete / insert / substitute | English errors / deletions |
| --- | ---: | ---: | ---: | ---: |
| ASCEND 11 | 2/133 | 1339 → 1318 / 6361 | 665/132/542 → 661/127/530 | 339/162 → 331/158 of 839 |
| AliMeeting single channel 6 | 0/68 | 723 → 723 / 2150 | 619/16/88 → 619/16/88 | Not a mixed-speech test |

Only spk7 ses2 (51 → 43 edits, 15 → 12 English errors) and spk20 ses3
(55 → 42, 15 → 10) changed. The former gained one character deletion.
The worst mixed recording remains spk20 ses1 at 96/266. The reviewer
recovered “I can't agree” and “I don't have” as well as surrounding words.
It still produced “d a” for the annotated “diet”. The reduction includes
all surrounding changes and apostrophe spelling. It does not prove that
all changes preserved meaning or that 99% of critical facts are correct.
The unchanged streaming endpoint CER is 1825/6361. Delivered mixed CER
21.05% → 20.72% still misses the 8% near-mic goal on this replay proxy.
Two development examples motivated this change. Keep it in the opt-in
path and stop tuning on these examples.

Local evidence in `.cache/evaluation/pause-live-20261220/` includes
`before.log`, `swift-before.log`, `check_live.py`, `repair/`, `delivery.py`,
`delivery.log`, `app.py` and `app.log`. The original desktop engine is
archived in `dictation-20261220/Test.app`. The live worker is under
`live-review-20261219/实时`. See [desktop checks](../../04-testing/03-acceptance-records.md).

## Continuous bilingual streaming (2026-12-20)

**Problem.** A microphone user can speak across several recognition
boundaries. The original desktop engine pads every endpoint with one
second of silence, drains the decoder and starts a fresh stream. This
discards acoustic history even when the speaker is continuing a sentence.
Keep the existing endpoint rules, 160 ms replay packets, original gain,
empty terminology, bilingual int8 Zipformer and optional network-denied
Qwen3-ASR 0.6B 8-bit reviewer. No text correction or speaker analysis.

**Mechanism.** Follow sherpa-onnx v1.13.8
[transducer reset](https://github.com/k2-fsa/sherpa-onnx/blob/v1.13.8/sherpa-onnx/csrc/online-recognizer-transducer-impl.h#L392-L440),
[feature offsets](https://github.com/k2-fsa/sherpa-onnx/blob/v1.13.8/sherpa-onnx/csrc/online-stream.cc#L49-L55)
and [Zipformer step](https://github.com/k2-fsa/sherpa-onnx/blob/v1.13.8/sherpa-onnx/csrc/online-zipformer-transducer-model.h).
The measured encoder reads 39 feature frames and advances by 32 at
10 ms each. For each decoded step, assign 5,120 samples to review.
Keep lookahead in the preview stream and carry its raw PCM into the
next review. Check the encoder hash before enabling this mode. Verified
the offsets against native result start_time in the instrumented run.
At stop or the 20 s safety limit drain all real samples once. Keep the
old default. No changes to the English model, CLI or offline settings.

**Evidence.** Frozen development inputs only. The 11 ASCEND and six
AliMeeting single-channel replays reuse the previous contraction-repair
control. For each of the same three RAMC phone conversations use the
prefix ending 150 ms into the first annotated gap of at least 300 ms
after 120 s of audio. Prefix lengths are 120.606, 123.418 and 150.025 s.
Validate source hashes, maintain the same annotated units in each pair,
and score the streaming endpoints and the actual Swift transcript
separately. The mobile prefix uses only those original reference units.
No official references, independent validation or acceptance inputs
changed. Each cell below compares restart with reset at all endpoints.

| Group | Endpoint errors / chars | Endpoint deletions / insertions | Delivered errors / chars | Delivered deletions / insertions | Improved / tied / worse deliveries |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mixed | 1825 → 1656 / 6361 | 996/108 → 883/133 | 1318 → 1198 / 6361 | 661/127 → 583/151 | 8 / 1 / 2 |
| Far-field | 845 → 607 / 2150 | 738/11 → 482/18 | 723 → 542 / 2150 | 619/16 → 424/17 | 5 / 0 / 1 |
| Mobile | 175 → 127 / 1561 | 88/15 → 44/17 | 113 → 102 / 1561 | 48/16 → 38/19 | 2 / 0 / 1 |

Project a whole-transcript character alignment onto the original units.
Keep the **restart** boundaries fixed for both arms. A crossing unit
contains a baseline internal cut strictly within its time interval.
These are utterance-level diagnostics. Alignment choices and concurrent
speech can move errors between units.

| Group | Endpoint edits in crossing units | Other endpoint edits | Stable by 700 ms | Stable by 1 s | Withdrawn characters |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mixed | 1031 → 883 / 3665 | 794 → 773 | 40 → 46 / 213 | 95 → 99 / 213 | 492 → 516 |
| Far-field | 590 → 357 / 1317 | 255 → 250 | 9 → 19 / 147 | 39 → 50 / 147 | 353 → 236 |
| Mobile | 104 → 62 / 611 | 71 → 65 | 26 → 52 / 101 | 67 → 71 / 101 | 34 → 65 |

Stable means the first two aligned characters survive to the streaming
endpoint, using one for a one-character unit. Use received samples,
including lookahead, to time visibility. Unpaced audio time is an
optimistic proxy. It cannot establish wall-clock P95. Among far-field
units containing at least three characters, the count of wholly deleted
units fell from 23 to 17 after review.

**Counterexamples.** English endpoint errors/deletions fell from
437/221 to 413/215. After review, English errors fell from 331 to
317 of 839 but deletions rose from 158 to 166. Mixed spk20 ses3 went
from 42 to 101 delivered errors, including the loss of a negative
expression present in the previous delivery. M8019 rose from 50 to 67
and RAMC 1434 from 30 to 40. Even the best aggregate change leaves
far-field endpoint CER at 28.23% against the 15% target. Mixed endpoint
CER is 26.03% against the 8% near-mic goal on this proxy. Never infer
a semantic pass from these character scores.

**Alternative.** Reset only at the existing 10 s length limit and
restart at earlier endpoints. Delivered errors were 1346 mixed,
527 far-field and 90 mobile. This helped Mandarin but increased mixed
English deletions to 186 and mixed withdrawals to 642. Do not add
a second switch or tune the silence thresholds. Keep continuous mode
opt-in for Mandarin. Next isolate the mismatch between delayed streaming
tokens and the raw review boundary, with English omissions, negations
and insertions as constraints.

**Where English is lost.** On the 11 mixed replays, score each complete
stream in utterance order. The unfiltered reviewer column is diagnostic
only. It includes proposals that violate the existing safeguards.

| Stage | English errors / 839 | English deletions | Character edits / 6361 |
| --- | ---: | ---: | ---: |
| Streaming endpoint | 437 → 413 | 221 → 215 | 1825 → 1656 |
| Full reviewer candidate | 269 → 275 | 135 → 134 | 1040 → 1040 |
| Accepted or retained engine final | 324 → 314 | 154 → 164 | 1275 → 1200 |
| Swift display | 331 → 317 | 158 → 166 | 1318 → 1198 |

The deletion regression first appears at selection. In spk20 ses3,
the review contains “I don't have” but the corresponding streaming
segment has no matching negative. The conflict correctly prevented
an automatic change in polarity. The previous segmentation retained
that phrase. This does not settle the disputed audio or justify
bypassing the guard. Boundaries changed and global alignments can
shift, so these differences cannot count individual causes.

Local evidence under `.cache/evaluation/stream-reset-20261220/` includes
the upstream source excerpts, `original-engine`, `build.py`, `measure.py`,
`mobile.py`, `forced-score.log`, `product-score.log`, `edge.py`,
`silence-fixed2.log`, `final-score.log`, `release/`, `repeat.log` and
`english.log`. The table retains the first full run of the final build.
All 20 provisional streams matched the instrumented experiment in text,
timestamps and revisions. On RAMC 1422 one full queue during unpaced
replay retained the streaming text for 122.56–132.80 s. That changed
one delivery from 33 to 34 edits. A separate repeat with no fallback
reproduced 33, or 101/1561 across mobile clips. Keep both observations.
M8004 had one empty review failure in both arms.
[Desktop checks](../../04-testing/03-acceptance-records.md).

## Reviewing dictation disagreements (2026-12-20)

**Question.** Can the two acoustic results better cover an English
phrase at a live boundary without introducing numbers or changing a
negative? Reuse only the same 20 mono recordings and the verified
[continuous control](#continuous-bilingual-streaming-2026-12-20).
No test-set additions, relabeling, LLM cleanup, speaker attribution or
new inference service.

**Boundary experiment.** Align the complete normalized streaming and
reviewer texts with one whole-recording character alignment. For equal
characters compare which segment emitted them. On ASCEND the streaming
owner came later for 53, earlier for 3, and matched for 4709 characters.
Repeated text can move this count. It does not estimate a true sample
delay. Tested one physical step of the verified encoder (320 ms) as a
fixed earlier review boundary, carrying the remaining PCM to the next
review and flushing the tail at stop. No model or guard changes. Compared
every provisional ID, revision, received sample clock and text. Checked
that the review spans are contiguous apart from digital silence.
Unpaced playback on M2 Pro, original gain, no prompt vocabulary.

| Development inputs | Delivered edits | Character deletion / insertion | English errors / deletions |
| --- | ---: | ---: | ---: |
| ASCEND mixed 11 | 1198 → 1233 / 6361 | 583/151 → 591/143 | 317/166 → 333/178 of 839 |
| AliMeeting single channel 6 | 542 → 530 / 2150 | 424/17 → 405/26 | — |
| RAMC phone prefixes 3 | 102 → 107 / 1561 | 38/19 → 46/23 | — |

All three streaming texts retained their respective aggregate error
counts. The shifted run had no queue fallback or failed review. Control
had one of each across RAMC and AliMeeting. The mixed example spk20 ses3
improved from 101 to 84 edits but the overall effect went the other way.
Mixed cross-boundary matches now had 56 later reviewer characters vs
4 later streaming characters. Do not tune the offset. Keep the existing
continuous implementation.

**Desktop change.** Use the existing final event and the two original
acoustic texts. The optional Qwen path retains differing passages in
memory for a read-only post-stop comparison. Compare the same categories
as the Swift fact guard and normalize anchored English contractions.
Count English word tokens with optional internal apostrophes. An early
two-sided word count mismatch of at least two flagged 77 of 240
continuous endpoints including cases where more English was already
delivered. Limit that hint to cases where at least one acoustic version
has two or more additional English words relative to the result. This
cannot detect all substitutions or errors shared by both systems.
Ordinary words containing a numeral can still cause false alerts.
Group by timestamp and allow filtering. No change to accepted text,
clipboard actions, input insertion or correction context. Only counts
are included in normal diagnostics. Drop alternate data on interrupted
input and failed sessions. Clear the prior window on next start.

**Evidence.** Replayed both segmentation modes through Swift with
collection enabled. Verified identical display text on all 40 logs and
reconstructed each from its individual utterances. For each flagged
endpoint separately replace only its display line with each distinct
alternative, leaving all other delivered text fixed. Recompute full-file
edits against the unchanged reference. The four columns on the right
partition flagged endpoints by direction of nonzero edit changes.
A partial review can have two alternatives.

| Mode and inputs | Flagged / endpoints | Fewer only | More only | Both directions | Tied only |
| --- | ---: | ---: | ---: | ---: | ---: |
| Continuous mixed | 31/137 | 20 | 8 | 2 | 1 |
| Continuous far-field | 22/59 | 16 | 2 | 3 | 1 |
| Continuous mobile | 7/44 | 4 | 3 | 0 | 0 |
| Restart mixed | 47/133 | 32 | 8 | 7 | 0 |
| Restart far-field | 18/68 | 9 | 4 | 4 | 1 |
| Restart mobile | 12/43 | 7 | 1 | 3 | 1 |

Of 13 English omission hints on continuous mixed speech, 11 had an
alternative reducing English word edits and one had an alternative
increasing them. Restart mixed had 13 and 4 respectively among 21 hints.
These are retrospective diagnostics, not a fact accuracy estimate or
a selection policy. Candidate substitutions have not been applied.
The user must judge the original meaning. No claims of measured time
saved or improved recognition. See [desktop replay](../../04-testing/03-acceptance-records.md).

Local evidence in `.cache/evaluation/phrase-guard-20261220/` includes
`lag.py`, `align.log`, `build.py`, `replaylag.py`, `lag-score.log`,
`flags.sh`, `main.swift`, `summary.log`, `impact.py`, `impact.log`,
`app.py` and `paced.log`. Logs contain transcript text. Keep local.

## English dictation on Mac (2026-12-20)

The bilingual stream can omit long English phrases. A Chinese prompt can
also translate words that the user spoke in English. We compared the
[Qwen3-ASR language choices](https://github.com/QwenLM/Qwen3-ASR)
with an explicit English path using the existing
[sherpa-onnx English Zipformer](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-en-2023-06-26)
(int8, Apache-2.0 on the model card, about 70 MB extra). Reused local
MLX Audio 0.6.12, Qwen3-ASR 0.6B 8-bit and the existing C++ and Swift
review checks. No text correction, labels changed or new recordings.
All results use development audio. No automatic language switching shipped.

### Changing only the review prompt

With the bilingual stream, select endpoints containing at least two
ASCII word runs and more such runs than Han characters. Replay the same
PCM with Chinese, automatic and English prompts, alternating decode order
at the same token budget. The Chinese candidate and baseline delivery
were reproduced for all 120 selected endpoints across two segmentation
modes (30 per mode in 11 ASCEND recordings and 30 per mode in six CoVoST
readings). No selected endpoints in six single-channel AliMeeting clips
or three RAMC excerpts. For ASCEND, counts below use 6,361 characters
and 839 English words, in Chinese / automatic / English prompt order.

| Segmentation | Delivered character errors | English word errors | English deletions | English insertions |
| --- | --- | --- | --- | --- |
| Restart | 1318 / 1335 / 1342 | 331 / 335 / 339 | 158 / 142 / 142 | 27 / 51 / 54 |
| Continuous | 1198 / 1185 / 1235 | 317 / 316 / 333 | 166 / 152 / 148 | 34 / 55 / 59 |

Some Chinese was translated into English. Requiring two consecutive
English-looking endpoints before switching to English selected zero and
one mixed endpoints respectively, with no improvement. CoVoST errors
fell from 53 to 45 and 49 to 36. Requiring consecutive ASCII endpoints
with two or more words selected 195 endpoints on the calls below.
Delivered errors fell from 3703 to 3649. Empty drafts cannot trigger
this rule. Stop tuning the switch.

### Changing the stream and review together

Compare restart bilingual Zipformer with Chinese Qwen review against
English Zipformer with English Qwen review. For the controlled call
comparison both replay drivers wait before submitting more than 20 s
of outstanding PCM. The one-second stop deadline stays enabled. Endpoints
are determined by each model. CoVoST bilingual Qwen used the normal
driver with no fallback. Each row reports whole-recording word edits
summed over the group using the existing metrics.py normalization.
Candidate joins use only returned review text, including empty results.
The C++ and final columns include fallback. The final column uses the
desktop transcript logic. No candidate-only score is a delivered score.

| Group and mode | Draft | Candidate | C++ final | Desktop | Desktop deletions / insertions |
| --- | ---: | ---: | ---: | ---: | --- |
| CoVoST, 333 words, bilingual Qwen | 135 | 36 | 53 | 53 | 26 / 2 |
| CoVoST, English Qwen | 109 | 17 | 32 | 32 | 3 / 3 |
| Earnings-21, 10637 words, bilingual Qwen | 4777 | 1737 | 3548 | 3703 | 2367 / 262 |
| Earnings-21, English Qwen | 3620 | 1354 | 2229 | 2481 | 447 / 618 |
| Earnings-21, English service under accelerated input | 3620 | 2095 | 2379 | 2599 | 455 / 633 |

The six reading pairs in ID order (00, 05, 10, 15, 20, 25) were
5→6, 13→10, 5→2, 20→2, 5→10, 5→2. Draft deletions fell from 67 to 14
and insertions rose from 8 to 21. The default bilingual Whisper Turbo
control on accelerated input had 99 edits, with 14 of 33 endpoints
hitting the stop deadline. This is a stress result. See the
[paired real-time desktop replays](../../04-testing/records/04-2026-12-20.md#2026-12-20-纯英文听写)
for the two readings also run at audio speed. The call baseline is the
optional bilingual Qwen mode. We did not run default Whisper on all calls.

| Full call, 4294.644 s total | Words | Bilingual Qwen | English Qwen | English service accelerated | Queue full |
| --- | ---: | ---: | ---: | ---: | ---: |
| 4386541 stereo downmix | 2715 | 1069 | 824 | 830 | 5 |
| 4384683 native mono | 3599 | 1241 | 819 | 917 | 23 |
| 4367318 native mono | 4323 | 1393 | 838 | 852 | 4 |

Draft deletions fell from 2979 to 431, insertions rose from 273 to 749.
Empty drafts fell from 206/628 to 13/450. Segmentation changed and some
empty spans can be silence. There were three and one failed reviews,
respectively. Controlled desktop WER fell from 34.81% to 23.32%.
The unmodified English service matched every provisional event excluding
observation time, and delivered identical text for all six readings.
During accelerated calls it kept the draft on 32 queue overflows and
one failed review, delivering 24.43% WER. Elapsed call totals from START
to run_end were 226.04, 190.14 and 189.82 s in table order. Host load
varied. These timings do not measure microphone latency or establish a
speedup. Neither mode has passed independent acceptance.

### Where the remaining errors occur

In the controlled English calls, 81 of 450 endpoints hit the C++
protected-content check, 19 exceeded its edit limit, 40 fell back at
the Swift check and one review failed. The other 309 used review text
in whole or part. Reconstructing final text from the recorded events
and the Swift check matched the desktop outputs. Keep both checks.
An unfiltered candidate can introduce a different amount or negation.

The existing office_facts.py literal screen aligned 1286 mentions,
including contractions and negation cues. Bilingual and English controlled
delivery matched 487 and 617 respectively, including 31→44/47 negation
cues, 86→121/209 dates, 3→10/77 money mentions, 32→41/83 people,
42→44/97 organizations and 38→39/116 abbreviations. Both matched 0/50
years. Literal differences do not establish factual errors.

A separate sensitivity check used office_facts.literal on both sides,
then the Whisper EnglishNumberNormalizer from Transformers 5.27.1 on
both sides. Controlled English delivery changed from 2500/10642 to
2113/10575 word edits on these two diagnostic tokenizations. Among
mentions with matching immediate left and right neighbors and a
nonempty aligned span, 22/25 years, 19/28 money mentions and 8/10
percentages matched after normalization. These subsets are selective.
The normalizer can conflate different expressions. Original WER remains
2481/10637. Keep disputed content pending human review.

A follow-up simulation (`anchored_digits.py`, `anchored_digits.log`)
tested standalone unsigned digit tokens between two unique, matching
English words. When the intervening draft words normalized to the same
value, restore the spoken form to the candidate and run both unchanged
guards. Original delivery was reproduced before applying this change.
Eleven matches affected four endpoints. Call errors changed by 0, −5
and −10 in table order under both replay schedules. Literal mention
totals stayed at 617 and 598, respectively. No matches on the six
readings. The small benefit does not justify shipping a new normalizer
or loosening fact checks. Return to bilingual first-pass recognition.

Local evidence under `.cache/evaluation/language-live-20261220/` includes
`prepare.py`, `decode.py`, `score.py`, `overall.log`, `sustained.log`,
`callscore.log`, `drain.cpp`, `office.py`, `special.py`, `native.py`,
`default.py`, `delivery.py`, `final.log`, `gates.cpp`, `facts.py`,
`facts.log`, `check_digits.py` and `anchors.log`. Logs include text.
Keep them local. To replay with the built service, use the current
live configuration and English model, then pass
`--qwen-review --english-dictation --replay WAV --replay-realtime`.
Send START after ready and QUIT after run_end. Omit the English flag for
bilingual Qwen or both review flags for the default Whisper path.

## Bilingual streaming models on Mac (2026-12-20)

**Decision.** Offer the punctuated 480 ms X-ASR stream with continuous
encoder state as a separate Mac dictation option. Keep the current default.
The new path makes fewer mixed-language errors and fewer revisions. It
often takes longer to show the correct opening. Use the existing English
mode for English-only speech. No new audio, edited references, speaker
analysis, text correction or tuning on individual recordings.

### Model choice and controls

- Consulted the [X-ASR model card](https://huggingface.co/GilgameshWind/X-ASR-zh-en)
  and [project](https://github.com/Gilgamesh-J/X-ASR). The card reports
  greedy WenetSpeech meeting CER of 12.04% at 160 ms and 9.31% at
  480 ms. These figures are for a different evaluation. We tested the
  [sherpa-onnx release](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models)
  dated 2026-06-05, punctuated INT8, greedy search. The release API
  archive hashes were verified before extraction. The two archives had
  SHA-256 `8a6fca056e1a342546edd78be4d50274e2c01898e7b8ae8fc336f6410319c399`
  and `fa5f63d618e5a01526e275a358bb7772e403f84808a4769fba52cffd8160bf74`.
- Tested [streaming bilingual Paraformer](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-paraformer-bilingual-zh-en)
  at revision `8e40c43232a1c5c66c82111efc5820d3accca11b` with verified
  INT8 encoder and decoder, greedy search. Both candidates use existing
  sherpa-onnx 1.13.8 on CPU. Both model cards list Apache-2.0. Only
  X-ASR 480 ms has a product configuration and optional installer.
- Reused 26 development recordings (2,225.54 s), delivered as 16 kHz
  mono PCM in 160 ms packets. Two CPU threads, 2.4/1.6/10 s endpoint
  policy, original levels, no hotwords, network denied for the native
  first-pass screen. The control used the product bilingual Zipformer
  with four modified beam paths. Its preview events matched the earlier
  restart service in text, revision, sample times and IDs on all inputs.
  All arms first used restart at endpoints. Models determined their own
  cuts. For continuity, keep encoder state and carry the unconsumed tail.
  The pinned [Zipformer2 runtime](https://github.com/k2-fsa/sherpa-onnx/blob/v1.13.8/sherpa-onnx/csrc/online-zipformer2-transducer-model.h)
  uses the model's decode_chunk_len for the shift. The 480 ms export
  advances 48 frames with 61-frame input. The original model advances
  32. Each sample enters the stream once. Padding is confined to flush.

### First pass

These are whole-recording edit rates with the original normalization.
ASCEND has 6,361 characters, AliMeeting 2,150, RAMC 1,561 and CoVoST
333 words. The six AliMeeting clips use one channel. The three RAMC
inputs are the same mobile conversation excerpts as the earlier study.

| Recognizer | ASCEND mixed CER | AliMeeting far CER | RAMC CER | CoVoST English WER | Mixed English deletions / insertions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Current restart | 28.69% | 39.30% | 11.21% | 40.54% | 221 / 24 |
| Paraformer | 27.17% | 22.47% | 9.03% | 52.55% | 144 / 43 |
| X-ASR 160 ms | 18.08% | 22.47% | 5.70% | 20.42% | 104 / 45 |
| X-ASR 480 ms | 16.22% | 20.09% | 5.25% | 17.72% | 92 / 46 |
| Current continuous | 26.03% | 28.23% | 8.14% | 36.04% | 215 / 23 |
| X-ASR 480 ms continuous | 14.20% | 19.58% | 4.16% | 18.32% | 80 / 53 |

Restart runs took 105.74, 102.22, 218.24 and 109.92 seconds in table
order, excluding initial model load. Peak process RSS was 430, 528,
488 and 545 MiB respectively. These are unpaced observations with
concurrent work, unsuitable for small speed comparisons. X-ASR 160 ms
delivered fewer correct early mixed openings than the control while
using more time. No further chunk search for this release.

### What the desktop delivers

| Mode | Mixed errors | Far errors | Mobile errors | English word errors |
| --- | ---: | ---: | ---: | ---: |
| Original restart + bilingual Qwen | 1318 | 723 | 113 | 53 |
| Original continuous + bilingual Qwen | 1198 | 542 | 102 | 49 |
| X-ASR continuous + bilingual Qwen, experiment | 1025 | 397 | 88 | 29 |
| X-ASR continuous direct, product option | 903 | 421 | 65 | 61 |

The second pass helped far-field and English readings but increased
mixed and mobile errors. In the experimental Qwen arm, accelerated
input triggered seven full queues and two failed reviews. The earlier
continuous control includes a mobile queue fallback and a far-field
failure. Use the first-pass table to isolate acoustic differences.
The direct service matched the experiment's complete provisional
stream on all 26 recordings. All 247 final texts and intervals matched
their corresponding endpoints. No revisions or deadline fallbacks.
Swift delivery was verified separately with text correction off.

Against the previous continuous Qwen delivery the direct mode improved
7/11 mixed, 5/6 far and 3/3 mobile clips. The worst clips were spk12
ses4 (22.35%), M8010 (40.65%) and RAMC 1434 (5.26%). English-only
readings regressed on four of six. Mixed English word edits fell from
317 to 268 of 839. Deletions fell from 166 to 80 and insertions rose
from 34 to 53. In a global alignment, fully deleted reference units
of at least three characters changed from 17 to 14 of 121 far-field
units and from zero to one of 213 mixed units (a short hesitation,
spk7 ses3). Among seven mixed English negation cues, unmatched cues
fell from two to one, but extra cues rose from zero to two. Literal
cue matching cannot establish intended meaning. Leave disputes pending.

### Onset and stability

Use received PCM time including lookahead. Count the first two normalized
characters of each reference unit only when aligned, contiguous and
stable through the endpoint. Unmatched and negative-delay openings
remain in the denominator. These are retrospective audio-clock proxies,
not actual UI latencies. Within 700 ms the previous continuous stream
had 46/213 mixed, 19/147 far, 52/101 mobile. X-ASR continuous had
9/213, 3/147 and 6/101. Normalized withdrawn suffix characters across
these three groups fell from 817 to zero. Later display can itself
reduce withdrawals. Neither path demonstrates the 700 ms P95 target.

A causal simulation showed early previews from the original continuous
stream until the first X-ASR event or earlier endpoint. Across the 20
recordings median time from first labeled onset to any nonempty text
fell from 1.08 to 0.88 s. Stable openings within 700 ms stayed at
18/461 and 18 extra characters were withdrawn. Do not ship a second
resident recognizer for this effect.

Local evidence under `.cache/evaluation/bilingual-first-20261220/`
includes model metadata, `getx.py`, `fetch.py`, `bench.cpp`, `trial.cpp`,
`test.py`, `full.py`, `native.py`, `report.py`, `results.log`, `paired.py`,
`paired-final.log`, `quality.py`, `quality.log` and `app.log`. Keep text
and audio local. For the shipping path use [setup and replay](../../05-usage/macOS.md#中英混说原稿听写)
and [desktop checks](../../04-testing/records/04-2026-12-20.md#2026-12-20-中英混说原稿听写).
