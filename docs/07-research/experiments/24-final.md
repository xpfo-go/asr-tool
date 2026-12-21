# 静音、双路恢复、交付候选与金额核听

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Digital silence in local Qwen drafts (2026-12-20)

**Failure.** With 1.7B 8-bit and a forced language, decoding a window
of all-zero samples can create words without any speech. Used the
unmodified model offline at 16 kHz for one sample, 100 ms, 1 s, 20 s
and 60 s. Chinese returned “嗯。” five times. English returned “Okay.”
four times and a sentence recommending a camera at 60 s. Automatic
language gave five empty results. These are deterministic input checks,
outside the frozen development corpus.

**Change.** Skip generation only when every input sample in the current
attempt is zero. Preserve that window with no text or language, zero
generated tokens, normal coverage and callbacks. Check again on split
retries. The live reviewer now warms up on a one-second buffer with a
single nonzero sample before signaling readiness. No amplitude threshold,
new VAD, filtering of phrases or change to nonzero audio.

**Result.** Nonempty results fell from 10/15 to 0/15. A 121 s native
Chinese task with a real mixed speech window surrounded by digital
silence lost both fake paragraphs. All seven speech paragraphs retained
their text and playback ranges. Inference time was 4.99 → 3.73 s in
one pair. The same shortcut applied to none of 237 archived windows
in 35 real development recordings. Do not infer improved corpus CER,
noise handling, or protection against hallucinations within speech.
[Native and live checks](../../04-testing/records/04-2026-12-20.md#2026-12-20-全零静音窗口).

## Speaker hints for mono interruptions (2026-12-20)

**Question.** When a short interruption breaks a word or phrase in the
transcript, can a listener follow the original speaker without assigning
the interjection to the wrong person? The [current speaker review](22-meetings.md#whole-recording-speaker-review-2026-12-20)
deliberately abstains over simultaneous speech. In six far-field excerpts
201 equal characters lack an owner, 200 in reference units touching
overlap. The three phone calls have 504 equal characters without an owner.
Keep all nine original references, including the unresolved RAMC 1422
identity discrepancy. No training, new recordings or blind evaluation.

**Controls.** Reconstructed all nine stored Qwen meeting outputs with
unchanged 1.7B 8-bit Chinese text and confirmed the current paragraph
attributions. Reused the [joint model](22-meetings.md#joint-mono-meeting-drafts-2026-12-20)
outputs from whole far-field excerpts and independent 300 s mobile blocks.
Do not transfer local numbers directly. Align normalized text in order
and count equal characters only for intersecting paragraph times. Map
joint IDs to Qwen IDs only on mutual majority support from already named
non-overlap paragraphs. Try a majority of matching characters in an
unnamed overlap paragraph. Separately require the entire phrase to occur
under only one local speaker. The continuity-only control requires the
same assigned speaker on both sides within the existing 500 ms grouping
gap. The continuous-turn version also requires a single acoustic turn
crossing both edges and no intervening sentence boundary.

The following scores **simulate accepting every suggestion**. Each row
uses the same Qwen text, time ranges, paragraph IDs and overlap flags.
No change to any existing named speaker. cpCER includes unassigned text.
DER uses the original zero collar with overlaps. Wrong counts use equal
characters and the full-file cpCER permutation. Neither this alignment
nor a model agreement establishes ownership of a decision.

| Diagnostic | Far cpCER / DER | Far wrong | Phone cpCER / DER | Phone wrong |
|---|---:|---:|---:|---:|
| Original | 35.26 / 30.01% | 7 | 24.51 / 24.83% | 3,041 |
| Same neighbouring speaker | 33.12 / 29.15% | 7 | 23.61 / 24.47% | 3,045 |
| Continuous turn | 33.12 / 29.15% | 7 | 23.69 / 24.53% | 3,042 |
| Continuous turn without internal commas or clause breaks | 35.16 / 30.00% | 7 | 24.36 / 24.77% | 3,041 |
| Full joint pass, aligned majority | 18.65 / 22.86% | 12 | 21.27 / 23.49% | 3,051 |
| Full joint pass, unique exact phrase | 24.09 / 25.37% | 8 | 21.58 / 23.60% | 3,045 |
| Exact phrase plus continuous turn | 34.05 / 29.53% | 7 | 23.71 / 24.54% | 3,041 |
| 12 s local pass, mapped IDs plus continuous turn | 34.05 / 29.53% | 7 | 23.73 / 24.55% | 3,041 |
| 12 s local pass, phrase and both edges in one utterance | 34.33 / 29.62% | 7 | 23.86 / 24.57% | 3,041 |

**Selected listening aid.** Use the last row. Run the pinned OpenMOSS
model only on a 12 s interval centred around each qualifying paragraph
and clamped to the recording. Require an utterance spanning both
neighbours to include the entire normalized phrase with one character
from each edge. Reject competing local speakers containing the same
phrase at that time. The suggested number comes only from the two
neighbours. No alignment dependency, transfer of clip identities or
recursive use of suggestions. Keep it separate from the speaker field.

| Recording | Reviewed / suggested | Extra equal characters with matching owner if accepted |
|---|---:|---:|
| M8004 | 2 / 1 | 2 |
| M8010 | 2 / 2 | 6 |
| M8011 | 2 / 1 | 1 |
| M8018, M8019, M8020 | 0 / 0 | 0 |
| RAMC 1422 | 1 / 1 | 3 |
| RAMC 1434 | 20 / 14 | 54 |
| RAMC 1447 | 5 / 4 | 14 |

The local pass took 10.85 s and 40.52 s of generation, respectively,
vs 39.19 s and 564.28 s for the two archived full passes. One model load
took 1.42 s after file verification. Different runs under uncontrolled
load, excluding the original pipeline. Most gains are concentrated in
one mobile call. Accepting all 23 hints would increase mobile confusion
from 635.44 to 636.10 s and false alarm from 104.99 to 105.14 s, even
though no additional equal characters were counted as wrongly assigned.
This is insufficient evidence for automatic attribution.

**Product boundary.** Optional install for Chinese file meetings. Keep
actual DER, cpCER, chronological CER (14.65% far and 5.50% phone) and
all missing speech unchanged. No new live dependencies. This does not
recover the nine missing far-field utterances. Prioritize independently
recognizing simultaneous voices over further label heuristics. See
[delivery](../../04-testing/records/04-2026-12-20.md#2026-12-20-重叠发言的说话人提示).
Local records in `.cache/evaluation/mono-continuity-20261220/` include
`screen.py`, `paired.py`, `prep.py`, `crops.py`, `short_check.py`, their
logs and the pinned input hashes. Only local draft and PCM data were
used for selection and generation. References are for scoring only.

## Two-stream recovery on mono meetings (2026-12-20)

Can offline separation recover a complete interruption without sacrificing
the rest of the conversation? Rechecked six frozen AliMeeting single-channel
excerpts (457.93 s). These are array channels, with no other channel at
inference. They provide limited evidence for ordinary Mac microphones.

Compared the archived 8 kHz MossFormer2 output with
[SepFormer](https://arxiv.org/abs/2010.13154) using the Apache-2.0
[SpeechBrain WHAMR 16 kHz checkpoint](https://huggingface.co/speechbrain/sepformer-whamr16k/tree/21a5b500c6f52fddc387c5d9e5fb13ffd6f039c5).
Its English simulated noise and reverb benchmark cannot predict Mandarin
recognition. Verified weight hashes and loaded tensors only. M2 Pro, MPS,
74 blocks of 12 s at a 6 s stride, identical stitching, exact output lengths.
For overlap-only use, select the higher-energy track per region, match
the summed level to the original and fade at both edges over 10 ms.
Verified the primary mix unchanged and the second stream silent elsewhere.
Current acoustic turns activate 35 regions (43.386 s), up from 27
(35.725 s) with the older turns. M8018, M8019 and M8020 now activate.
Both models use the same current mask. Qwen 1.7B 8-bit Chinese, 60 s
fixed windows per track, temperature zero, network denied.

[MeetEval](https://github.com/fgnt/meeteval) ORC uses the reference to
choose the stream for every reference unit. This optimistic diagnostic
cannot deliver a single ordered draft or determine who spoke. The original
single-stream CER remains 315/2150 (14.65%, D/I/S 228/18/69). ORC breaks
some alignment ties differently. Last column counts literal matches of
entire reference units of at least three characters in either output,
irrespective of time or identity, grouped by any overlap in the unit.

| Input | ORC errors / 2150 | ORC D / I / S | Files better / tied / worse | Solo / 56, overlapping / 65 |
| --- | ---: | ---: | ---: | ---: |
| Original | 315 | 231 / 21 / 63 | 0 / 6 / 0 | 36, 11 |
| MossFormer2, previous mask | 301 | 163 / 26 / 112 | 1 / 3 / 2 | 36, 14 |
| MossFormer2, current mask | 304 | 144 / 27 / 133 | 1 / 1 / 4 | 36, 12 |
| SepFormer, current mask | 331 | 167 / 23 / 141 | 2 / 0 / 4 | 36, 9 |
| MossFormer2, full time | 699 | 81 / 479 / 139 | 0 / 0 / 6 | 31, 13 |
| SepFormer, full time | 1241 | 71 / 950 / 220 | 0 / 0 / 6 | 29, 13 |

M8010 alone contributed a gain of 32 errors with the current MossFormer2
mask. The other five combined rose from 195 to 216. SepFormer rose to
238 on those five. The six-clip totals for separation plus masked decoding
were 131.19 + 39.23 s and 141.47 + 64.75 s respectively, versus 28.19 s
for archived raw decoding. These timings reuse cached stages and exclude
speaker detection, model setup and delivery. The SepFormer second stream
on M8011 reached 1749 tokens and required a split retry, included in time.
Maximum reported SepFormer process RSS was 596 MB. MLX peak allocations
reached 4.15 GB across the new decodes. These are different measurements.

**Timing check.** Of nine reference units deleted in a whole-file alignment,
only masked MossFormer2 returned one full normalized string, “嗯公交”.
On M8010, Qwen forced alignment put “公交” at 48.08–48.40 s in both the
original and modified primary track. The new “嗯” lies at 47.76–48.08 s.
The reference contains “公交啊” within N_SPK8054's longer turn, “嗯” by
N_SPK8055 at 47.83–48.21 s and “嗯公交” by N_SPK8050 at 48.37–49.22 s.
Track two has no matching phrase. The 80 ms aligner cannot determine
identity. This may join adjacent utterances. Leave it for human review.
No independent recovery established, no correction to the reference.

Stop blind two-track merging and mask tuning. Retain manual review.
No change to the shipped text, DER, cpCER or speaker hints. Revisit with
evidence for stable target-speaker recognition across sources. Local files
in `.cache/evaluation/mono-extraction-20261220/` include `get.py`, `sep.py`,
`prepare.py`, `rec.py`, `timing.py`, `score_sep.py` and corresponding logs.

## Previous-window context in raw mono ASR (2026-12-20)

**User problem.** Can a phrase survive a minute boundary without losing
English, negation or numbers? The earlier [Whisper history comparison](05-mixed.md#automatic-history-prompt)
motivated a direct test on Qwen. Used the [Qwen3-ASR context interface](https://github.com/QwenLM/Qwen3-ASR)
via [MLX Audio](https://github.com/Blaizzy/mlx-audio/blob/v0.6.12/mlx_audio/stt/models/qwen3_asr/qwen3_asr.py).
The entire preceding successful window of this condition becomes the next
system prompt, reset on every file. No prior draft on the first window,
no reference text, no new vocabulary, no editing. This tests a local
hypothesis about context, not an upstream recommendation or a new default.

**Controls.** Alternated order by recording in one network-denied process
on M2 Pro 16 GB. Repeated both decodes on the same PCM for all 23 frozen
Chinese-hint inputs in these three groups. Qwen3-ASR 1.7B 8-bit,
MLX 0.32.5, mlx-audio 0.6.12, 60 s fixed, temperature zero, same budgets,
no speaker model. Every no-history window reproduced the saved baseline.
All 23 first windows matched. All 38 cuts and sample counts were identical.
Three one-window mixed files are unchanged controls. Validate original
reference checksums separately after recognition. No validation data.

| Group | Baseline → history CER | D / I / S before → after | Better / tied / worse | Worst CER | Decode seconds |
| --- | --- | --- | --- | --- | --- |
| ASCEND, 11 mixed | 688 → 697 / 6361 (10.82 → 10.96%) | 225 / 146 / 317 → 227 / 150 / 320 | 2 / 5 / 4 | 18.22 → 18.22% | 63.55 → 66.02 |
| SpeechIO, 6 financial video excerpts | 116 → 108 / 5057 (2.29 → 2.14%) | 21 / 12 / 83 → 20 / 12 / 76 | 3 / 1 / 2 | 3.92 → 4.16% | 76.62 → 80.27 |
| AliMeeting, 6 single-channel excerpts | 315 → 318 / 2150 (14.65 → 14.79%) | 228 / 18 / 69 → 227 / 23 / 68 | 3 / 1 / 2 | 32.52 → 32.25% | 28.84 → 30.00 |

Peak MLX allocations across the process reached 4.15 GB. Timings are
one pass excluding setup and delivery. No generation retries, repetition
flags or exact normalized suffix/prefix copies of four or more characters.
No direct test here of errors caused by deliberately misleading context.
Far-field deletions in units involving overlap fell from 216 to 215.
English errors on the mixed files rose from 204 to 210 out of 839 words,
including 77 → 75 deletions and 42 → 48 insertions. In one word alignment
four matches were gained and four lost. The mixed CER misses the 10%
goal under both settings.

**Meaning and playback.** Comparing the two outputs flagged three
negation differences and one switch of language, no numeric alert.
The M8020 change includes a repeated “不错”. A negation tag alone cannot
establish a changed meaning. On ASCEND spk12 ses2 at about 228.96 s,
the baseline writes “needn't”, history writes “needed”, and the original
reference has “needs”. The ordinary second-pass Whisper also writes
“needn't”, so the shipped comparison has no warning here. Leave unresolved.
The [keyword playback check](../../04-testing/records/04-2026-12-20.md#2026-12-20-mcp-关键词检索与原音核对)
uses the native task result with the baseline windows unchanged.

**Decision.** Retain independent windows. The video gain does not transfer
to mixed conversation or meetings. Avoid tuning how many words to carry.
The video excerpts come from only three sources. Separately track
early correct text and end-of-speech latency on existing streaming
replays. Local evidence in `.cache/evaluation/mono-history-20261220/`
includes `run.py`, `check.py`, their logs, `*.plain`, `*.history`,
`native.json`, `run.trace`, `agent.py`, `agent.log` and `review.wav`.

## Live omissions and quiet boost on X-ASR (2026-12-20)

**Where words disappear.** Compared the 11 mixed-language files from
the [offline context control](#previous-window-context-in-raw-mono-asr-2026-12-20)
with [punctuated X-ASR](https://huggingface.co/GilgameshWind/X-ASR-zh-en)
480 ms continuous replay. Same 16 kHz mono PCM hashes and original
references. Independently align each file's English word sequence to the
same reference positions with JiWER. Count a deletion where the alignment
consumes only a reference word. Repeated words, compact spellings, numerals,
translation and transcription variants can change this alignment.

| Desktop live vs offline | Offline matched | Offline deleted | Offline substituted |
| --- | ---: | ---: | ---: |
| Live matched | 590 | 20 | 19 |
| Live deleted | 36 | 42 | 5 |
| Live substituted | 51 | 15 | 61 |

Across 839 reference positions, delivered live English errors were
83 deletions, 51 insertions and 127 substitutions (261 total), offline
77, 42 and 85 (204 total). The larger difference is substitutions.
The 126 live endpoint strings survived unchanged into final events,
including four empty strings. The existing Swift spacing policy changes
the literal space-joined endpoint score from 268 to 261 errors. No change
to mixed CER (903/6361, 14.20%, vs offline 688/6361, 10.82%).
Of 36 live deletions matched offline, 20 occur in spk12 ses4. Live
deleted 44/404 English positions in reference units crossing an endpoint
and 39/435 in other units. A whole unit can contain several words. This
does not locate a cut within a specific word or establish causality.

Among the original 213 mixed reference units, 2/42 starting with Latin
letters and 7/171 others had their aligned opening by 700 ms. 15 and 49
respectively were missing or changed. The first two normalized characters
must match through endpoint. The replay clock is received audio time,
excluding device capture and display. These observations do not measure
a microphone P95.

**Same service, one switch.** Two consecutive empty endpoints at
15.36–21.12 s on spk12 ses4 overlapped labelled speech. Tested the
existing causal [quiet preview](../../../adapters/recognition/zipformer/streaming.cpp) on all 26 previous
streaming inputs. This was the only changed option. Same native binary
(`1d8569dd34205a364630d6c2510100435df2b25c25ba91f4003b799a77598f3b`),
same pinned model, no network, no speaker analysis, second recognition
or text correction. Used archived unboosted events and replayed with
`--x-asr --boost-quiet`. Reconstructed the actual Swift transcript for
both runs, checked final texts against endpoints, and scored the delivered
text including its join policy. Timing proxies still use provisional
events, as in the earlier startup measurements.

| Audio | Unboosted → boosted errors | Better / tied / worse | Empty finals | Correct openings by 1 s |
| --- | --- | --- | --- | --- |
| 11 mixed | 903 → 889 / 6361 (14.20 → 13.98% CER) | 3 / 5 / 3 | 4 → 2 | 62 → 61 / 213 |
| 6 single-channel far | 421 → 416 / 2150 (19.58 → 19.35% CER) | 2 / 2 / 2 | 4 → 5 | 25 → 25 / 147 |
| 3 phone excerpts | 65 → 69 / 1561 (4.16 → 4.42% CER) | 1 / 0 / 2 | 1 → 1 | 39 → 39 / 101 |
| 6 English reading | 59 → 58 / 333 (17.72 → 17.42% WER) | 1 / 4 / 1 | 0 → 0 | unmeasured |

Both settings reached 18/461 by 700 ms and 1/20 on first openings only.
Missing or changed openings increased from 152 to 159. Neither had
normalized preview withdrawals. Single unpaced runs excluding startup
took 90.70 and 102.61 s in different sessions. Do not interpret the
difference as isolated gain-control overhead. Literal unmatched output
negation cues rose from 3 to 4 and numeric/calendar cues from 15 to 16.
These include tokenization differences and require listening.

Boost gained six English matches and lost four. Of the original 83 live
deletions it restored three, all matched offline. It restored none of the
42 joint deletions. Total mixed English errors remained 261. In spk12
ses4, “sports I recently” reappeared, but “suitable place” became
“stupid place” and “hiking” was rendered as “hacking”. Both the reference
and unboosted live transcript contain “suitable”. Preserve the discrepancy
for human review. There is no evidence to turn this on by default or
to use gain as a latency fix. The mixed result remains above the 8%
dictation target, and this replay does not establish near-mic accuracy.
Prioritize recognizers with early stable bilingual emissions and lower
substitution rates. Avoid further gain and endpoint tuning.

Local records in `.cache/evaluation/mono-history-20261220/` include
`live.py`, `boost.py`, `boost_score.py`, `gain_words.py`, full logs and
`boost/`. Controls are in `early-mono-20261220/native/`. Use the full
`boost_score.log` after all 26 completions. No new development inputs.

## Streaming precision and Voxtral on Mac (2026-12-20)

**Question.** Can a local streaming recognizer reduce English word
substitutions in Mandarin conversations while delivering the opening
sooner? Reused the fixed mono development recordings, unchanged references
and [scorer](../../../evaluation/metrics/metrics.py). No speaker inference,
editing, vocabulary or language model correction. Runs on M2 Pro 16 GB
with inference network access denied. For X-ASR, score the actual Swift
text including punctuation and word continuations. The [CLI parity
check](../../04-testing/records/04-2026-12-20.md#2026-12-20-命令行中英混说原稿)
covers the same 26 recordings.

### Same recognizer at higher precision

Compared the pinned INT8 [X-ASR](https://huggingface.co/GilgameshWind/X-ASR-zh-en)
with the matching [sherpa-onnx floating-point export](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-x-asr-480ms-streaming-zipformer-transducer-zh-en-punct-2026-06-05.tar.bz2),
archive SHA-256 `7e82f0a26f2bf8630141ebec658760b0fa585575fea2fee3d8edc4d3cb637b88`.
Decoder and tokens were byte-identical. Only the encoder and joiner
weights changed, with the corresponding names and checksums in a
separate helper. Same 480 ms punctuated stream, two CPU threads, greedy
search, original gain, continuous endpoints and 160 ms packets. Reused
the [prior native control](#live-omissions-and-quiet-boost-on-x-asr-2026-12-20)
with the same PCM hashes. Timings are unpaced observations from separate
runs, excluding startup. Host load varied.

| Original metric | INT8 errors | FP32 errors | Better / tied / worse files |
| --- | ---: | ---: | ---: |
| Mixed CER | 903/6361 | 895/6361 | 5 / 2 / 4 |
| Far mono CER | 421/2150 | 394/2150 | 4 / 1 / 1 |
| Mobile CER | 65/1561 | 63/1561 | 1 / 2 / 0 |
| English WER | 59/333 | 57/333 | 2 / 4 / 0 |

On the 839 mixed English words, deletions / insertions / substitutions
went from 83 / 51 / 127 to 87 / 50 / 129. Across all files, 17/226
numerical or calendar cues remained unmatched in both runs. Unmatched
reference negatives changed from 7 to 6 of 105. Both added 15 unmatched
number cues and three negatives. Literal cues are prompts for review,
not verified changes in meaning.

Count the [first two normalized characters](../../../evaluation/validation/onset_audit.py)
stable through the endpoint, using received samples. Keep every missed
or changed opening in the denominator. Of 461 reference units in 20
non-English-only recordings, 18 met 700 ms in each arm. Within 1 s
126 became 125. For the first unit in each recording only 1/20 met
700 ms in either arm. Neither withdrew normalized preview characters.
This optimistic clock excludes capture, computation and display. The
26 inputs total 2,225.54 s. Processing took 90.70 vs 157.11 s. Keep INT8
for the optional mixed mode. The far-field improvement alone leaves
18.33% CER against the difficult meeting target of 15%.

### Independent architecture screen

[Mistral](https://huggingface.co/mistralai/Voxtral-Mini-4B-Realtime-2602)
recommends 480 ms delay. Used the Apache-2.0 [MLX 4-bit conversion](https://huggingface.co/mlx-community/Voxtral-Mini-4B-Realtime-2602-4bit/tree/fdebf7b2af834a1db4b8a3c99ab7480b333adf9e),
weights SHA-256 `6f59b425d8a1ceb2de795454558be63937cf75b59f9c9bc77accd85aaf32af05`.
Used mlx-audio 0.6.12, mlx 0.32.5, temperature zero and the native
streaming session. Selected the first existing input per group before
inference. Feed 2,560 samples per step with a final short packet, decode
up to four tokens per step, close and drain. Each stream consumed every
sample, stayed below its token limit and matched the complete token
decode byte for byte. No reference input to inference.

| Recording | X-ASR INT8 errors | Voxtral errors | Audio s | Voxtral processing s | Of which drain s |
| --- | ---: | ---: | ---: | ---: | ---: |
| ASCEND spk12 ses1 | 58/387 | 185/387 | 58.46 | 99.67 | 2.43 |
| AliMeeting M8004, single channel | 73/386 | 133/386 | 82.04 | 142.41 | 2.45 |
| RAMC 1434 excerpt | 27/513 | 100/513 | 120.61 | 213.23 | 2.96 |
| CoVoST English QA 00, words | 5/58 | 4/58 | 34.30 | 69.87 | 2.64 |

The mixed transcript contained only English. Mixed character deletions
rose from 15 to 161, and seven reference numeric cues and one negative
were unmatched vs zero for X-ASR. Mobile deletions rose from 9 to 78.
Some far-field text used traditional characters. In a separate diagnostic
only, applying ICU 79.1 Traditional-Simplified to **both** sides in memory
reduced Voxtral far errors to 120/386. The X-ASR score and both models'
other two CER scores stayed unchanged. No reference or output was edited.

Voxtral emits deltas without comparable segment boundaries. For this
screen alone allow whole-file alignment for both models, keeping each
update's received-sample time. Of 57 non-English-only openings, X-ASR
matched 4 by 700 ms and 17 by 1 s. Voxtral matched 0 and 8. The model
delay parameter cannot serve as microphone latency. MLX peak allocation
reached 5.88 GB. Even without pacing, 295.41 s of audio took 525.17 s
after loading. Other jobs overlapped and the Mac ran on battery.
These results describe this port and configuration only. Stop here given
the mixed-language omission, regressions on both conversations and
observed backlog. No rollout or further delay sweep.

Local evidence in `.cache/evaluation/mono-stream-20261220/` includes
`manifest.py`, `manifest.json`, `getfp.py`, `build.py`, `float.py`,
`float_score.py`, `fp-score.log`, `download_vox.py`, `vox.py`, `v480/`,
`v480.log`, `vox_score.py`, `vox-score.log`, `script_variants.py` and
`script-variants.log`. The earlier control is in `early-mono-20261220/native/`.
The frozen 53-input development pool and independent splits are unchanged.

### Where mixed English errors occur

Used the same 11 ASCEND files, the verified no-history offline Qwen
drafts and the X-ASR INT8 CLI output matching Swift. Aligned English words
in chronological order per file. Classified reference words by neighbouring
Han characters **within the same reference utterance**, ignoring punctuation,
digits without letters and the unknown token. Reconstructed all 839 English
positions in the same order as the original scorer. These counts include
deletions and substitutions only. Insertions have no reference position.

| Han neighbour | Positions | Qwen offline D + S | X-ASR live D + S |
| --- | ---: | ---: | ---: |
| Right only, English leading into Chinese | 89 | 18 + 10 | 17 + 19 |
| Left only | 152 | 10 + 21 | 14 + 28 |
| Both sides | 80 | 7 + 8 | 5 + 11 |
| Neither | 518 | 42 + 46 | 47 + 69 |

Right-only vs neither was 31.46% vs 16.99% offline and 40.45% vs
22.39% live. Recomputed with each speaker removed in turn. The direction
held in all three subsets for both models. These subsets share recordings.
There are only three speakers and the groups differ in vocabulary and
utterance position. The association does not establish an acoustic cause.

**Spacing diagnostic.** Independently aligned the concatenated English
characters per file. Mark an unmatched reference position only if two
adjacent words separated by whitespace match one complete word on the
other side, or vice versa, with every character aligned contiguously and
all involved reference words unmatched in the word alignment. This
found 24/162 offline and 21/210 live D + S positions, including 7/28
and 8/36 respectively in the right-only group. Repeated “smart phone”
vs “smartphone” in spk20 ses4 contributes 6 offline and 7 live pairs.
For spk20 excluded, the right-only group still had 17/61 and 23/61
unmatched, with 2 and 1 spacing candidates. Repetitions and alternate
alignments make the diagnostic uncertain. Do not infer a transcription
error, an annotation error or equal meaning from spelling alone.

Keep the original 204 and 261 word edits including 42 and 51 insertions,
and the original 688 and 903 mixed character edits. No dictionary,
reference rewrite, score adjustment or special-case model rule. Use the
same breakdown as a secondary check of future general code-switch models.
Local scripts and logs beside the precision runs are `switch.py`,
`spacing.py`, `position_counts.py`, `switch.log`, `spacing.log` and
`positions.log`.

## Offline candidate cut (2026-12-20)

**Decision.** Retain the Mac Qwen3-ASR 1.7B 8-bit 60 s candidate.
Close general model and window selection. All scores below use frozen
development audio, original references and whole-file scoring. Network
denied during inference. Same mono 16 kHz samples, fixed independent
windows including tails, no vocabulary, editing or speaker processing.
Qwen used a Chinese hint except for automatic English. Other models
used bilingual greedy recognition. Timings from concurrent jobs are
unsuitable for speed rankings.

| Raw errors | Qwen 60 s | Qwen 30 s | X-ASR offline 30 s | Auden 30 s | Auden 10 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| 11 mixed / 6361 chars | 688 | 702 | 813 | 1351 | 1474 |
| 6 single-channel far / 2150 chars | 315 | 306 | 386 | 442 | 446 |
| 6 financial videos / 5057 chars | 116 | 121 | 161 | 146 | 197 |
| 6 English readings / 333 words | 15 | 15 | 51 | 128 | 49 |
| 3 full phone conversations / 22217 chars | 1223 | untested | 1458 | untested | untested |

Only compare architectures at matched 30 s boundaries. Qwen 30 s
improved four far excerpts and tied two, but worsened aggregate mixed
and video errors. [Offline X-ASR](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-x-asr-zipformer-transducer-zh-en-punct-int8-2026-06-03.tar.bz2)
failed the first 60 s input with an encoder reshape error in sherpa-onnx
1.13.8. The pinned 30 s run completed all 315 windows. This export is
separate from the real-time model.

[Auden](https://huggingface.co/AudenAI/auden-asr-zh-en/tree/ffaa81cfb7c70bc51e897c8eb27b971257ad54ba)
reports 8924 h of code-switch training including TALCS. Used strict
safetensors loading and [upstream](https://github.com/AudenAI/Auden/tree/d02ac3f47be35a9f7dc38903d5c93fbada43fad3)
greedy decoding with PyTorch 2.6 CPU. Local port uses the upstream
export formulas for Swoosh, omits training-only k2 dependencies and
uses kaldi-native-fbank 1.24.0 with matching feature settings. No
upstream CUDA parity claim. Shortening to 10 s reduced English deletions
from 101 to 23 but raised mixed deletions from 920 to 1000. Excluded
[ASCEND-trained Whisper](https://huggingface.co/timliau/whisper-small-zh-en-code-switching)
as evidence of cross-source generalization.

Mixed English D/I/S for Qwen 60, Qwen 30, X-ASR 30 and Auden 30 were
77/42/85, 76/39/87, 64/43/127 and 152/28/125. For the 89 English
positions with a Han neighbour on the right only, unmatched counts
were 28, 27, 34 and 32. Unmatched numeric/calendar cues among 90 were
5, 4, 1 and 17. Unmatched negatives among 54 were 2, 2, 3 and 7.
Spelling and spacing affect counts. In two financial video excerpts
“D C E P” and “DCEP” illustrate why word errors alone can mislead.

**Acoustic routing.** [Mega-ASR](https://arxiv.org/abs/2605.19833),
[MLX port](https://huggingface.co/mlx-community/Mega-ASR-bf16/tree/58b2aa4ed62343871f6dba78a4f71db015406152),
mlx-audio 0.6.12. Reused the identical local BF16 checkpoint after
hash verification. At 60 s the router exceeded its 850-position
embedding. The unchanged 0.5 threshold chose 37/315 short windows
(10 far, 26 phone, one English, zero mixed or video). For a paired
diagnostic retain the production draft outside the 27 affected minute
windows. Within them decode all 52 portions with unadapted BF16 first.
Replace only the 37 selected outputs using the same backbone plus LoRA.
Avoid repeated BF16 merge/unmerge. One M8010 attempt repeated “地铁”
to the 960-token cap. The first harness rejected a split retry to
keep boundaries fixed. Reproduced the failure, recorded it and retained
the unadapted result in that position.

Full affected-file scores, original → matched BF16 → routed with fallback:
four far excerpts 251 → 247 → 244 / 1593, RAMC 1434 483 → 506 → 526 /
7882, English QA 25 1 → 2 → 2 / 55. Far deletions were unchanged at
187 between the matched controls. Mobile insertions rose from 103 to
128. No automatic routing. No change to model defaults, original
scores or independent data.

Local evidence in `.cache/evaluation/mono-offline-20261220/` includes
`raw60.py`, `x60.err`, `raw.py`, `windows.json`, `q30.py`, `results.py`,
`complete.log`, `auden_port.py`, `auden_test.py`, `more_scores.py`,
`auden-score.log`, `auden10-score.log`, `route.py`, `routes.json`,
`routed_first.py`, `routed.py`, `routed.log`, `route_score.py` and
`route-score.log`. No model weights included in the repository.

## Comparing saved drafts without a third recognition pass (2026-12-20)

**Question.** Can a person with two drafts find a disagreement that the optional
Whisper review missed, without changing the transcript or running ASR again?

On the frozen 11 ASCEND development recordings, verify audio, manifest,
reference and output hashes in the existing Chinese-prompt, automatic-language
and Whisper runs. Compare the same primary Qwen 1.7B 8-bit 60 s windows with
each alternate using the existing fact comparison rules. No reference was
used to choose a draft or resolve a disagreement.

| Alternate | Number | Negation | Chinese vs English phrase |
| --- | ---: | ---: | ---: |
| Whisper | 1 | 2 | 4 |
| Qwen automatic language | 0 | 1 | 2 |

One language cue is a name written in Chinese vs Latin letters in both
comparisons. The automatic-language draft also exposes another phrase and a
negative contraction, but misses the numeric cue and both other negation
cues. These are cue counts, not estimates of fact accuracy or false alarm
rates. A different language setting of the same model is not independent
corroboration. Keep the existing optional Whisper pass and support explicit
comparison of saved drafts. Do not add a third automatic recognition pass.

In a separate check of the aligned product output for spk12 ses2,
the existing Whisper review had flagged paragraphs 8 and 17. Both it and
the Chinese-prompt draft contain “needn't”. The automatic draft has “needed”
and the supplied reference says “needs”. The comparison adds paragraph 26,
226.800–231.600 s for listening, preserving both existing cue indices.
No adjudication or reference edit. See the [round trip](../../04-testing/records/04-2026-12-20.md#2026-12-20-保存稿件对照与只读回听).
Local evidence in `.cache/evaluation/product-facts-20261220/` includes
`check.py`, `check.log`, `review.json`, `swift-final.log`, `audio.py` and `audio.log`.

## File-backed mono PCM and retry progress (2026-12-20)

**Decision.** Keep the 60 s window, local Qwen 1.7B 8-bit and forced alignment.
For 16 kHz mono signed 16-bit WAV in fixed-window mode, read the requested
frames with the standard library WAV reader. Convert each span to float32
using the same 32768 divisor as mlx-audio 0.6.12. Re-seek for split retries,
alignment and local review. Pass speaker analysis bounded blocks on stdin.
The native diarizer still collects its input. Stereo, compressed, resampled
and pause-based paths retain the previous full decoder. A truncated PCM
window fails instead of delivering a shortened draft.

**Input-only control.** On the same 60/120 min concatenations, read each
file twice in 60 s blocks in a fresh network-denied MLX process per
configuration. No model loaded. Concatenated float32 SHA-256 matched
between readers on both passes. Peak MLX allocation for the audio loop
was 219.73 and 439.45 MiB before, 7.34 MiB for both after. The two
passes took 0.35 vs 0.34 s and 0.63 vs 0.70 s. The small difference is
not evidence of improved throughput.

**Full paired control.** RAMC 1447, 1,938.35 s of continuous mono speech.
Same recording hash, Chinese hint, local models, CLI task and aligner.
The second run is a fresh retry after intentional cancellation. Its 33
windows, entire text, 308 paragraphs, alignment tokens, source and
subtitle bytes matched. Only timing fields differed. The run with the
new reader reduced MLX peak allocation by 120,209,408 bytes. Sampled
process-tree RSS increased by 49.51 MiB. The two memory measures are
not additive. RSS samples every 200 ms include shared pages and can miss
short peaks. Time increased by 5.27 s. Keep the bounded input allocation
without claiming faster decoding or lower total resident memory.

| Input | Task seconds | Decode seconds | RTF | MLX peak MiB | Sampled process tree peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| RAMC 1447, previous | 145.01 | 109.47 | 0.07481 | 3984.43 | 2506.94 |
| RAMC 1447, current retry | 150.28 | 114.24 | 0.07753 | 3869.79 | 2556.45 |
| 60 min assembled | 276.27 | 213.36 | 0.07674 | 3869.79 | 2743.58 |
| 120 min assembled | 560.37 | 437.81 | 0.07783 | 3869.79 | 2515.50 |

**Duration checks.** From the 32 fixed development files in the previous
offline window manifest, recheck hashes, sort by descending frame count
and concatenate without repeats, trimming the last source at the requested
duration. Both inputs start at RAMC 1447. The 60 min input uses two
calls, the 120 min input uses three calls and seven existing excerpts from
other groups. Their common first hour has identical windows, token timing
and all 626 paragraphs. Task timing ends at CLI completion excluding later
retrieval and export. One observation each on the M2 Pro 16 GB, concurrent
test/build activity and a shorter desktop run during the long tests.
No direct speed comparison with the old Whisper experiments. These
concatenations are delivery stress checks, not real continuous meetings,
independent validation, speaker scoring, or evidence of ASR correctness.

**Compatibility.** Stereo 44.1 kHz WAV, MP3 and AAC/M4A derivatives of
M8004 all selected the previous decoder and produced samples. On the
original 82.04 s mono excerpt, the native speaker child received the
windowed input and reproduced all nine initial turns. Ninety-five
embedding vectors were identical for sliced vs fully materialized PCM.
This does not establish speaker accuracy. See the
[delivery record](../../04-testing/records/04-2026-12-20.md#2026-12-20-长文件交付和从头重试).
The local work directory is `.cache/evaluation/product-long-20261220/`.

## 2026-12-20 金额与百分比核对的实际成本

**问题。** 两版文字有时只在金额中共享一个词，例如 million。常规对齐会将该词两侧拆成两个缺少足够上下文的差异。试验目标是查找遗漏的关键事实，同时控制核听负担。保持单路 Qwen3-ASR 1.7B 8-bit、60 秒独立窗、原稿、参考和评分不变。复用既有开发输入。

**同条件比较。** 重建已有窗口和段落时间，校验录音、运行清单与参考指纹。26 份 Whisper 对照、26 份研究用 OpenMOSS 对照共享 17 份输入，共 35 份录音。支持任意单词或单字作为对齐依据时，多 19 条提示，包括把“特别”的“别”当作否定，把“一点儿一点”当作数字变化。没有继续放宽。

第二个候选保留原来的左右上下文要求，仅当中间有一个孤立的共同词、同一个原稿段落内两侧数值表示存在金额或百分比差异时合并比较。仍沿用 16 个词元的差异长度上限，不扩展否定或语言提示。以下为提示条数。不同对照复用录音，不能相加当成独立样本。

| 对照 | 录音数 | 现有规则 | 候选 |
| --- | ---: | ---: | ---: |
| Whisper 英文电话会议 | 3 | 9 | 10 |
| Whisper 中文视频 | 6 | 1 | 2 |
| Whisper 混说与英文朗读 | 17 | 7 | 7 |
| OpenMOSS 手机、远场、混说与视频 | 26 | 21 | 21 |
| 同一 Qwen 改用自动语言 | 11 | 3 | 3 |
| 同架构 BF16 | 29 | 1 | 1 |

**回放核对。** 两个新增位置用已装 CLI 同版本的试用包内程序从头执行原音识别、对齐、Whisper 核对。任务工作进程自行禁网。中文首次额外套用外层沙盒导致嵌套沙盒启动被拒，使用任务重试入口、仅保留程序自带的禁网保护后成功。两份文件共 259 段，窗口、定位、正文与原稿相同。8 处提示通过 MCP 任务和稿件入口共 16 次取音，均与原文件对应采样一致。两处新增提示通过桌面定位。

| 录音与原音区间 | 分歧 | 公开参考的证据 |
| --- | --- | --- |
| 英文电话会议 4384683，302.480–309.840 秒 | 原稿 7.5 million dollars，复核另有 7% | 参考为 $7.5 million，未写 7% |
| 中文视频 gIvg5f_U7PE 第 0 段，118.400–124.640 秒 | 原稿“九十九对九百分之一”，复核“99 对 9%” | 参考与原稿写法相同，断句和实际含义待人工复核 |

**取舍。** 上述两处均无法证明原稿有误。Whisper 提示逐条完整播放的总时长从 98.64 秒增至 112.24 秒，未去重叠，也未计入操作时间。现有规则已提示的内容中，4386541 的 June、4367318 的 million 和 4384683 的否定在公开参考中能找到对应证据。同一会议另一处金额参考为不可辨，不能直接采用另一版的 $1.8 million。参考相符仅作诊断，不裁决实际发音。未更新原稿、参考、CER 或事实正确率。缺少净收益，归档候选，保留现有可选核对。

本机记录在 `.cache/evaluation/product-trust-20261220/`。保留 `original.py`、`candidate.patch`、`qwen/asr/`、`short.log`、`audit.py`、`audit.log`、`compare.py`、`full.log`、`clips.py`、`clips.log` 和两份任务输出。归档后用候选运行目录复算，两份对照日志逐字节一致。候选含三项额外单元测试，合计 417 项评测测试通过。恢复现有版后 414 项通过，试用包校验不变。

## X-ASR input cadence (2026-12-20)

The earlier paced run put most of the delay before the first nonempty
event in the audio needed by the streaming path. To check how much the
application could recover by feeding smaller packets, replayed the same
20 mono openings with the current native StreamingTranscriber, X-ASR
480 ms INT8 and the same decoder settings. Verified the WAV hashes
against the paced logs. Skipped identical full 160 ms packets of digital
silence, retained the first nonzero packet in full and varied only the
subsequent push size. Each prefix extended one second beyond the prior
last provisional event before STOP, subject to available audio. No final
flush, networking, microphone or real-time pacing.

| Input after the first packet | Median | Linear P95 | Within 700 ms | Within 1 s |
| --- | ---: | ---: | ---: | ---: |
| 160 ms | 1,080 ms | 1,584 ms | 2/20 | 4/20 |
| 10 ms | 1,070 ms | 1,574 ms | 2/20 | 4/20 |

Intervals run from annotated onset to the last input sample needed for
any text. All 20 improved by 10 ms. Median improvements were 1,080 to
1,070 ms on 11 ASCEND openings, 880 to 870 ms on six single-channel
AliMeeting openings and 1,328 to 1,318 ms on three RAMC openings.
Paired preview text, reason, revision and utterance ID matched throughout.
The 160 ms condition reproduced all 20 historical first-text sample
positions. Historical preview prefixes matched in 19 cases. The remaining
ASCEND spk20 ses1 preview differed in punctuation and spacing ("啊， 我"
versus "啊我" in both new runs).

Keep production cadence unchanged. The 10 ms gain leaves both threshold
counts unchanged. This test does not time rendering, establish a correct
first phrase or isolate the model's internal delay. In the separate paced
check just 1/20 openings had a matching two-character start by 700 ms
that survived finalization. Neither check establishes microphone acceptance.
Local evidence is in `.cache/evaluation/first-lag-20261220/` in
`paired.py`, `probe.cpp`, `paired.log` and `result.json`.

## AAC padding beyond the last playable sample (2026-12-20)

**Question.** Can an ordinary compressed recording create an extra
utterance at a minute boundary? The fixed 60 s decoder previously saw
all decoded samples. The archive bounded playback to the audio track,
but a nonempty tail with no remaining playable time was appended to
the preceding paragraph. The digital-zero safeguard cannot catch
nonzero encoder padding.

**Reproduction.** Used the first 60 s of one existing mono file per
source (AliMeeting, ASCEND, RAMC, SpeechIO and Earnings-21). Encoded
each using FFmpeg AAC at 96 kb/s, separately at 16, 44.1 and 48 kHz.
All 15 declared a 60 s track. The corresponding 16 kHz decodes had
512, 6 and 171 extra samples. Input fingerprints and the SHA-256 of
each playable PCM prefix were recorded before the change. These are
controlled derivatives of frozen inputs, not 15 new recordings.

**Decoder check.** Sent only the extra samples through the original
Qwen3-ASR 1.7B 8-bit window decoder, offline, without any text filter.
All 12 nonzero tails produced “嗯。” with a Chinese hint and “Okay.”
with English. The three ASCEND tails were zero and produced no text.
Automatic language returned no text for any tail. This measures the
effect of giving padding its own window. It does not estimate how often
ordinary recordings contain fabricated content.

**Fix.** The Qwen file worker checks decoded length first, including
the existing allowance of one AAC frame plus 1 ms for rounding.
For MP4-family AAC with declared duration it then exposes only the
playable prefix to ASR, alignment and speaker analysis, rounding the
track duration to 16 kHz samples and never extending a shorter decode.
No threshold on volume or phrase length. No silence or word removal.
Unchanged input paths for WAV, MP3 and lossless ALAC. No attempt to
guess the duration of an undeclared stream. Both models and the 60 s
policy remain frozen.

| Full task, old and new on identical input | Tail samples removed | Old extra output | New extra output |
| --- | ---: | --- | --- |
| AliMeeting 16 kHz | 512 | 嗯。 | none |
| ASCEND 16 kHz | 512 | none | none |
| RAMC 48 kHz | 171 | 嗯。 | none |
| SpeechIO 44.1 kHz | 6 | 嗯。 | none |
| Earnings-21 48 kHz, forced English | 171 | Okay. | none |

These paired native tasks covered 44 delivered paragraphs. The original
first window, including token count, and its playback entries matched
exactly. All JSON paragraph fields, SRT and VTT matched after accounting
only for the four extra suffixes. RAMC already ended with “嗯。” in
the first window, which remained intact. The five single-run wall times
totalled 42.40 s before and 41.82 s after, without controlled load.
No speed claim. All 14,400,000 playable samples across the 15 encodes
matched the original decoded prefixes. A positive control retained a
32-sample tail after the minute. This does not establish transcription
accuracy on very short in-track speech.

See [desktop and MCP checks](../../04-testing/records/03-2026-12-20.md#2026-12-20-aac-尾帧与可回听原稿).
Evidence in `.cache/evaluation/mono-tail-20261220/` includes `encode.py`,
`cases.json`, `tail.py`, `before.log`, `pcm.py`, `native.py`, `old.log`,
`new.log`, `summary.py` and the original and revised task outputs.
Official references and corpus scores are unchanged.

## Cohere Transcribe 2 Nano screen (2026-12-21)

**Question.** Does the new 450M Cohere Transcribe 2 Nano MLX implementation
justify reopening local model selection? Used the publisher's Apache-2.0
checkpoint at immutable revision
`d99838e261282b5198596c33d7a106ca66230ff0`, `mlx-audio` 0.6.12 and MLX
0.32.5. Inference was local and offline after download. The candidate used
verbatim mode and its documented 35-second quiet-boundary chunking. Qwen
baselines used the existing 60-second Chinese or automatic-language settings.
This is a practical pipeline screen, not a model-only ablation with matched
window boundaries. Each recording was decoded once, so timing is exploratory.

| Frozen development recording | Qwen errors / CER | Nano errors / CER | Nano change |
| --- | ---: | ---: | ---: |
| FLEURS Mandarin read speech, 779 chars | 43 / 5.52% | 48 / 6.16% | +5 errors |
| ASCEND code-switch, 712 chars | 97 / 13.62% | 107 / 15.03% | +10 errors |
| SpeechIO Mandarin conference, 901 chars | 28 / 3.11% | 69 / 7.66% | +41 errors |
| CoVoST English read speech, 264 chars | 3 / 1.14% | 7 / 2.65% | +4 errors |

The mixed recording's English-word WER was 27.8% for Nano auto versus 23.7%
for Qwen Chinese. A same-model language ablation changed Nano from 107 to
110 character errors and from 27 to 30 English-word errors when changing
auto to `zh`. This one recording does not support a mixed-language default
change. Nano's observed decode time ranged from 0.15 to 0.30 of the saved
Qwen runs, but run dates and machine load were not controlled, so no speed
claim follows.

**Decision.** Stop this candidate screen and retain Qwen3-ASR 1.7B 8-bit
with its existing 60-second policy. Nano was worse on all four sampled
sources, including a 2.47x character-error rate on the conference excerpt.
The speed lead does not offset lower accuracy for this product. Do not
integrate Nano or spend more time tuning its language mode. The four-recording
screen is not an independent generalization result and says nothing about
long English calls or live use. Preserve raw outputs and scoring in
`.cache/evaluation/cohere-nano-screen-20261221/summary.json`, with the
replay script in the same directory. The checkpoint was removed after
scoring to recover 874 MiB. Official references and original scores were
not modified.
