# 低音量听写、单声道会议与双语复核

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Resident Mac dictation review (2026-12-19)

**Question.** Can a local second acoustic pass reduce lost words in
Mandarin-dominant code switching while retaining live previews and a
one-second finalization budget? Reuse the bilingual streaming Zipformer,
[Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) and
[MLX Audio](https://github.com/Blaizzy/mlx-audio) 0.6.12 with MLX 0.32.5.
No speaker work, LLM, glossary, reference changes or new evaluation inputs.

### Model choice

Replay identical recorded endpoints (mono PCM16 at 16 kHz, rounded native
times clipped at EOF). Chinese language hint, 8-bit, temperature zero, at
most 20 s and 640 tokens per call with the existing proportional budget.
The guard column simulates the native edit and protected-content check
against each original streaming string. Timing covers model calls after
load. Omit startup, queue, UI and stop deadlines in this screen.

| Frozen development audio | Native finals | Model | Unguarded errors | Guarded errors | Median / P95 seconds |
| --- | ---: | --- | ---: | ---: | ---: |
| ASCEND, 19 endpoints, 955 chars | 241 | 1.7B | 138 | 202 | 0.625 / 0.979 |
| Same | 241 | 0.6B | 175 | 202 | 0.297 / 0.393 |
| AliMeeting single channel, 31 endpoints, 1,062 chars | 475 | 1.7B | 242 | 415 | 0.525 / 0.816 |
| Same | 475 | 0.6B | 257 | 425 | 0.241 / 0.339 |

Choose 0.6B for an optional live path. On the three AliMeeting extracts
R8001_M8004_MS801, R8007_M8010_MS803, R8009_M8018_MS809, simulated errors
went from 212/163/100 to 177/160/88. These are cropped endpoint estimates.
Unconstrained text risks changes to numbers, negation and meaning. The
larger model retains an advantage offline. No broadening of edit limits.

### Delivered mixed speech

Replay the three ASCEND cases from the preceding baseline through the
desktop service with `--qwen-review -p '' --replay AUDIO --replay-realtime`.
After ready, send START and read through run_end, then QUIT. Check the
ordered IDs, start, end and original text against the native logs.
All 19 endpoints identical. All finalized exactly once, 13 accepted,
6 rejected, no backlog fallback, deadline or worker failure. Independently
replay the same files in the isolated Swift app with `-correctionMode off
--qwen-review --replay-realtime --replay AUDIO --replay-output OUTPUT`.
Zero correction requests and no input target. The three displayed transcripts
matched the joined engine finals exactly after Swift fact checks.

| ASCEND | Native → trial errors | First nonempty after onset, native → trial | Engine stop → end, native → trial | Trial app stop → stable |
| --- | ---: | ---: | ---: | ---: |
| spk12-ses1 | 110 → 109 / 387 | 0.958 → 0.960 s | 1.005 → 0.240 s | 218 ms |
| spk7-ses2 | 78 → 51 / 354 | 0.319 → 0.319 s | 0.801 → 0.224 s | 240 ms |
| spk7-ses3 | 53 → 42 / 214 | 0.309 → 0.317 s | 0.864 → 0.408 s | 416 ms |

Total CER 241/955 (25.24%) → 202/955 (21.15%). Deletions 117 → 77,
insertions 29 → 37, substitutions 95 → 88, English word errors 67 → 56
of 144. Initial streaming errors 236. The first case gained only one
character. The second gained 27 but added seven insertions. No evidence
of a faster correct first word. The first visible event can be wrong.
160 ms packets sent at packet start. Single runs, uncontrolled load,
overlapping work on the host, no microphone, no P95 or release claim.
The 8% mixed dictation criterion remains unmet on this proxy. The trial
does not establish semantic fidelity, long-session stability, actual
insertion or independent generalization. Keep the default unchanged.
Next prioritize preview omissions and spurious additions across existing
recordings. Do not tune the guard to the six rejected endpoints.

Cache under `.cache/evaluation/live-review-20261219/`: decode.py, score.py,
score.log, paced.py, desktop.py, compare.py, compare.log, desktop.log,
restart.py and worker logs. Versions and weights checked at setup, live
weights rechecked at startup. Cache limit 256 MiB, total process memory
and cold-start cost unmeasured. The review worker runs with network denied.

## Quiet microphone previews (2026-12-19)

**Problem.** The desktop streaming recognizer can omit whole stretches of
low-level speech. Ten empty initial endpoints in the first three existing
AliMeeting excerpts included speech. Several had RMS around −48 dBFS.
There were also loud empty intervals. Level alone cannot identify speech.

Kept the frozen development inputs and official references. Reused 11 ASCEND
mixed recordings and the six previously prepared single-channel AliMeeting
excerpts (one channel of an array, no other input). Validated sources with
the mono manifest and continuous_replay. Unpaced 160 ms packets, int8
bilingual Zipformer, four active paths, two CPU threads and the same endpoint
rules, language and prompt as before. The first three mixed and first three
far-field baseline endpoint ranges and texts matched the pre-existing logs.
These are development comparisons, with no new recordings or claims about
microphone or independent test performance.

Compared the [Sherpa ONNX 1.13.8 online decoder](https://github.com/k2-fsa/sherpa-onnx/blob/v1.13.8/sherpa-onnx/c-api/c-api.h)
blank penalty of 1 versus default 0, then a separate standard causal peak
follower with instantaneous attack, 12 dB/s release, 0.25 full-scale target
and at most 8× gain. The unrestricted follower regressed the earlier three
mixed examples from 236 to 247 errors. The product trial waits one second
at startup and after a peak of 0.125 or more before increasing gain. It
uses no future input. No per-recording rules or joint tuning. Only the
streaming model sees the adjusted copy. The original waveform goes to
review, but endpoints may move, affecting review context.

| Streaming preview | Reference chars | Errors | Deletions | Insertions | Empty / all endpoints | Withdrawn chars |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Far-field, original | 2,150 | 845 | 738 | 11 | 21/68 | 353 |
| Far-field, blank penalty | 2,150 | 725 | 572 | 20 | 12/63 | 244 |
| Far-field, unrestricted gain | 2,150 | 614 | 471 | 17 | 6/55 | 276 |
| Far-field, gated gain | 2,150 | 631 | 497 | 17 | 6/55 | 331 |
| Mixed, original | 6,361 | 1,825 | 996 | 108 | 0/133 | 492 |
| Mixed, blank penalty | 6,361 | 1,752 | 743 | 177 | 1/131 | 777 |
| Mixed, unrestricted gain | 6,361 | 1,833 | 1,015 | 118 | 1/135 | 560 |
| Mixed, gated gain | 6,361 | 1,814 | 1,006 | 120 | 0/133 | 490 |

Withdrawals count the normalized suffix removed at each text update.
Reject blank penalty for this trial due to mixed insertions and rewrites.
Use gated gain only as an explicit low-level option. Mixed CER at original
levels changed only 28.69% → 28.52%. One spk12 case increased by 18 errors.
Do not claim faster correct first words. In an amplitude-only control on
the same three mixed examples, multiply float samples by 10^(−30/20)
before decoding. Gated gain cut errors from 557 to 278 of 955, deletions
500 → 165, empty endpoints 15 → 0, insertions 7 → 28. Even the improved
result was worse than 236 errors at original level. No nonempty previews
in 16 s each of zeros, low-level white noise or 50 Hz hum, with or without
gain. These synthetic checks cannot exclude hallucinations on actual noise.

### Desktop review on the same excerpts

Run the desktop engine with `--qwen-review -p '' --replay AUDIO`, with
and without `--boost-quiet`. After ready send START and read through run_end
before QUIT. Unpaced. Check each set of endpoints against its preview log,
then pass delivered events through the Swift Transcript with fact protection
on and text correction off. No queue or deadline fallback. Each condition
had one empty review_failed on the same empty M8004 interval, retained in
scoring. An empty model response and a failed decode share that status.
Swift checks changed the M8004 output in both conditions. Score the Swift
result, including all omissions.

| Single-channel excerpt | Chars | Errors original → boost | Deletions | Insertions |
| --- | ---: | ---: | ---: | ---: |
| M8004 | 386 | 188 → 85 | 159 → 61 | 6 → 4 |
| M8010 | 369 | 160 → 165 | 147 → 155 | 1 → 0 |
| M8018 | 307 | 88 → 57 | 73 → 30 | 1 → 3 |
| M8011 | 601 | 166 → 146 | 150 → 119 | 0 → 5 |
| M8019 | 250 | 54 → 52 | 32 → 33 | 2 → 4 |
| M8020 | 237 | 76 → 29 | 70 → 19 | 4 → 5 |
| Total | 2,150 | 732 → 534 | 631 → 417 | 14 → 21 |

CER 34.05% → 24.84%. M8004 accounts for 103 of 198 fewer errors.
M8010 regressed. The difficult-meeting file target of 15% remains distant,
and this interim live regression screen cannot establish file delivery,
speaker attribution or semantic fidelity. Keep the option off by default.
Investigate lost overlapping speech with existing mono material before
spending more on gain thresholds.

Development cache `.cache/evaluation/preview-20261219/` holds the original
and candidate streams, score.log, attenuate.log, service.log, display.log,
desktop.log, scripts and isolated test app. The temporary harnesses alter
no installed runtime. The product changes are in the streaming front end,
desktop helper and Swift menu.

## Speaker attribution for mono Qwen drafts (2026-12-19)

A reader or Agent needs to find who said a line without changing the raw
ASR wording. The existing Qwen file mode has no speaker labels. Keep that
mode and the default recognizer intact. Add opt-in `--qwen-meeting -l zh`
and equivalent Mac and MCP entry points. No extra live inference.

Use the [same three phone recordings](18-mono.md#mono-phone-drafts-and-mac-file-tasks-2026-12-19)
and hash-checked 1.7B 8-bit Chinese drafts, 60 s windows, 94.5 minutes,
no prompts or text corrections. Reuse [Qwen3-ForcedAligner](https://github.com/QwenLM/Qwen3-ASR)
0.6B 8-bit (80 ms grid, 97/97 windows aligned) and the native
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) pipeline with
pyannote segmentation, ERes2Net, automatic clustering and the existing
local refinement. All stages see only the same 16 kHz mono recording.

### Paired diagnostic

For the control, label each existing playback paragraph as one unit.
This is a simulated baseline, since plain `--qwen` provides no labels.
For the candidate, label aligned tokens before grouping. Both require
at least 60% temporal support and no more than 20% from competitors.
Skip negative confidence except the unavailable sentinel. Abstain on
simultaneous turns. Neither reference words nor participant counts are
inputs. Group matching labels and overlap states within a sentence up to
15 s with gaps up to 0.5 s. Retain unaligned windows without labels.
Protect contiguous numeric and Latin identifiers across token boundaries.
No change to the stored ASR text or windows.

| Phone | Native turn DER | Paragraph → token DER | Paragraph → token cpCER incl. unknown | Token DER with forced count 2 |
| --- | ---: | ---: | ---: | ---: |
| 1434 | 25.65% | 51.79% → 22.61% | 82.77% → 31.20% | 42.54% |
| 1447 | 17.05% | 38.70% → 10.12% | 36.07% → 11.59% | 9.93% |
| 1422 | 45.51% | 53.18% → 46.48% | 48.24% → 43.71% | 46.54% |
| Pooled | — | 48.09% → 27.02% | 56.62% → 29.25% | 33.51% |

- Original CER stays 1,223 / 22,217 (5.50%), including nonlexical tags.
  For the separate cpCER diagnostic, 50 nonlexical reference events
  have no speaker ID (39 `[*]`, two `[+]`, eight laughter and one sonant).
  Exclude these only from speaker text streams. Use
  `metrics.speaker_text_scores` with one permutation per recording,
  adding unassigned output as insertions on top of assigned errors.
  Errors 12,540 → 6,478 over 22,147 units, including 4,273 → 772
  unassigned units. No reference edit or reordered speech.
- `evaluate.diarization_scores` on delivered paragraph intervals,
  zero collar, unknown treated as missing, 4,699.29 reference speaker
  seconds pooled. Miss 869.03 → 461.39 s, false alarm 697.41 → 104.17 s,
  **confusion increased** 693.40 → 704.38 s. Better timing and fewer
  abstentions explain much of the gain. 1434 has six automatic labels
  for two reference people. Forcing two clusters raised pooled cpCER
  to 44.16% and 1434 native DER to 45.48%. Reject fixed-count routing.
- 909 → 1,863 paragraphs, 76 → 251 with at most one normalized character.
  Of the latter system's paragraphs, 375 last under 0.5 s. Merging only
  touching same-speaker fragments with a short neighbor would remove
  just 22 rows. Keep paragraph IDs and provide Option-click playback
  context (up to 1.5 s per side). No extra audio in exported clips.
- No simultaneous speech is labeled here. The 143 predicted overlap
  paragraphs need review. The experiment cannot show recovery of
  competing voices, correct ownership of decisions or accuracy of
  human seek points. No recording meets the ordinary 10% DER gate.

### Unresolved identity discrepancy

For each of the first six five-minute bins, select up to six evenly
spaced reference turns of at least three seconds per ID, use the central
2.5 s of each, normalize embeddings and their mean. Compare to the
first bin by cosine similarity, separately with WeSpeaker ResNet34
and ERes2Net. On 1422 both favor crossed identities at 15–20 and
20–25 minutes. At 15–20 the matrices (first-bin rows) are
`[[.68,.92],[.86,.72]]` and `[[.33,.87],[.76,.26]]`. Both revert to
direct matching at 25–30 minutes. Neither other recording exhibits
this sustained pattern. Evidence from two models on the same channel
cannot adjudicate labels. Human listening pending. Keep the complete
score, no ID swaps or recording-specific rules.

### Delivery and decision

On M2 Pro 16 GB, a fresh network-denied 1447 file task took 216.66 s for
1,938.35 s (RTF 0.112), including 105.26 s of ASR. Sampled process-tree
RSS peaked at 3,107,717,120 bytes, excluding driver/ANE allocations.
MLX separately reported 4,177,975,588 bytes peak. Do not add these
measurements. One run with concurrent work, no controlled speed claim.
All 33 raw windows and the text match the speaker-free run. All 626
paragraphs match the diagnostic. See [integration results](../../04-testing/03-acceptance-records.md).

Keep the mode opt-in for retrieval and verification. No generalization
claim beyond these development inputs. Prioritize lost secondary speech
on existing mono recordings over more threshold or timestamp tuning.
Local cache `.cache/evaluation/dialog-20261219/` holds `align.py`,
`diarize.py`, `pair.py`, `score.py`, `protected.log`, `sanity.py`,
`sanity.log`, `product.py`, `long-stats.json` and integration logs.
The original data remain local under the previous research-only terms.

## Manual mono overlap review (2026-12-19)

A user can hear two people at once but only one utterance appears in the
draft. Offer a local listening aid for a selected interval. Keep the
unaltered ASR draft, speaker assignments, exported subtitles and Agent
reads unchanged. The independent track names A and B have no identity
across selections. This feature does not improve default ASR or DER.

### Reuse and decision rule

Use the previously pinned [MossFormer2 model and license information](10-overlap.md#mossformer2-two-speaker-separation-smoke-test-2026-12-17)
with ModelScope 1.30.0 and PyTorch 2.9.1. It estimates two outputs at
8 kHz. Keep a 16 kHz mono mixture for comparison. Use polyphase resampling
and scale each output to peak 0.5 before returning to 16 kHz. Qwen3-ASR
1.7B 8-bit MLX, Chinese, temperature zero, no prompts or correction,
same decoding policy on all three signals. Network denied on macOS.
This is the first desktop use of the existing experimental separation
path. It has separate local dependencies and runs only on demand.

Use non-overlapping 100 ms frames. Require the smaller raw peak to be at
least 10% of the larger. Undo per-output gain when comparing frame levels.
Require at least eight frames with both levels above 10% of their respective
90th percentiles, weaker at least 18% of stronger, and absolute normalized
cross-product below 0.3. Also require absolute whole-clip Pearson correlation
below 0.3. Silent, correlated or unsupported candidates return original
audio only. These are development heuristics, not calibrated confidence.

Reuse the existing [conservative text test](../../04-testing/benchmark/02-meetings.md#单声道双路分离对照)
after the acoustic check. Reject empty streams, a mixture shorter than
eight normalized characters, near-duplicates, or a single output covering
80% or more of the mixture by longest common subsequence. Cross-checked
the installed decision logic against the earlier implementation. The
desktop chooses up to 12 s around a paragraph, multiple links on longer
paragraphs, and clamps to the source. A source digest mismatch before or
after analysis prevents delivery. The UI initially hides unverified text.

### Same 50 development clips

Revalidated the two previous logs and all four waveform hashes per clip,
including original PCM against its parent. No new recordings. The
following diagnostic compares a single stream with a hypothetical
substitution of both estimates only on selected clips. As before,
match streams to people independently per clip, including insertions
for extra streams. These annotation-cut clips are unsuitable for
whole-recording identity or time-ordered CER claims.

| Group | Clips | Shown | Reference chars | Single stream errors | Selected two-stream errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| First batch | 36 | 12 | 2,446 | 941 | 640 |
| Second batch | 14 | 4 | 999 | 444 | 286 |
| No labeled concurrency | 20 | 0 | 1,225 | 100 | 100 |
| Peak two | 21 | 11 | 1,402 | 743 | 397 |
| Peak three | 9 | 5 | 818 | 542 | 429 |
| All | 50 | 16 | 3,445 | 1,385 | 926 |

The first two and following three rows are different partitions.
Deletions 958 → 581, insertions 248 → 147, substitutions 179 → 198.
Fifteen selected clips improved and one worsened. Each recording's pooled
matched-stream errors fell, but correct four-gram counts fell on four
selected clips. Across all clips, hits rose from 2,020/2,586 emitted
to 2,129/2,814. The previous conservative text rule without the acoustic
check gave **884** errors, better than 926. It also selected a clip with
no labeled concurrency. The additional check is useful for limiting
unneeded listening prompts. It is not a more accurate automatic merger.
Without the conservative text check the acoustic-plus-dedup rule had
832 errors, but one single-voice control went from 5 to 55 errors.

A separate rejected attempt added the original, scaled to peak 0.05,
to each estimate and repeated ASR on all 100 tracks. Look for clauses
of at least six normalized characters with three consecutive new
four-grams absent from both the mixture and the other output, after
the basic peak test. Requiring the clause also to appear in the
remixed decode reduced 107 proposals (15 complete reference matches)
to 37 (14 matches). The two runs share the same model. Even repeatability
does not justify inserting candidate facts.

### Fixed boundaries without reference-driven cuts

Use all six existing first-channel AliMeeting excerpts, 457.93 s. Verify
exact sample-prefix equality against the frozen files. Start at zero,
decode successive 12 s windows and the remaining tail, including windows
without acoustic triggers. The stored excerpt end was selected earlier
using utterances. The test does not simulate a user's click distribution.
The mixture-only short-window control has 321 errors over 2,150 characters,
including 234 deletions and 18 insertions. This differs from the long-file
60 s default. No changes to that default. Count distinct four-grams from
the proposed tracks absent from the entire corresponding short-window
mixture transcript. A match requires the same sequence in one reference
speaker's utterances intersecting the proposed interval. Deduplicate
within each recording. Keep all official reference text.

| Source | Windows | Acoustic pass | Both checks | New four-grams | Reference matches |
| --- | ---: | ---: | ---: | ---: | ---: |
| M8004 | 7 | 2 | 0 | 0 | 0 |
| M8010 | 6 | 4 | 4 | 116 | 49 |
| M8011 | 10 | 7 | 3 | 40 | 8 |
| M8018 | 6 | 0 | 0 | 0 | 0 |
| M8019 | 6 | 2 | 1 | 12 | 7 |
| M8020 | 6 | 0 | 0 | 0 | 0 |
| All | 41 | 15 | 8 | 168 | 64 |

Two of eight selected windows have zero new matches. A matching phrase
is not proof of new semantics, speaker identity or fact correctness.
A mismatch is not automatically hallucination. Do not promote the
candidates to the draft. Stop tuning this method on these recordings.

On M2 Pro 16 GB, separation on Metal took 79.73 s for all 41 windows
with the model resident. On the first 14 paired windows (156.545 s
including tails) four-thread CPU took 273.86 s vs MPS 28.39 s. Median
full-window time 19.75 vs 1.93 s. Ended the slower CPU run after the
paired subset. All 14 display decisions agreed, six windows passed the
acoustic check, one had different track text. Concurrent processes and
uncontrolled load. These times exclude cold loading, source checks,
Qwen and UI. The separate 5.73 s and 13.50 s adapter checks took 19.92 s
and 10.12 s end to end under load, with and without candidate ASR
respectively. Keep the action manual, cancelable and outside dictation.

[Setup and operation](../../05-usage/macOS.md#中文会议分路复听) ·
[Integration checks](../../04-testing/03-acceptance-records.md).
Local cache `.cache/evaluation/relisten-20261219/` contains the
`relisten.py`, `probe.py`, `confirm.py` diagnostics, `metal/grid.py`,
`metal/grid_asr.py`, `check.py`, `confirm.log` and `metal/audit.log`.
No model, transcript or waveform is distributed with the code.

## Bilingual file review (2026-12-19)

### Scope and decision

An English presentation can contain Mandarin questions. Automatic Qwen
sometimes renders those questions as English. Conversely a Chinese hint
can translate an English presentation. Offer an optional local check on
the English-oriented file path. Retain auto and explicit Chinese. Do not
change the 53 inputs, reference files, normalizers or held-out partitions.
All results below use exposed development recordings on an M2 Pro 16 GB.
No language model cleanup or transcript-derived vocabulary.

Reuse the [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) 1.7B 8-bit
MLX decoder and the existing [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)
bilingual Zipformer. The combination and thresholds are experimental.
An earlier script showed four false positives on English calls using
only the script mix of the Chinese retry. A second approach decoded four
tokens at three ten-second positions within each eligible window using
the same automatic model. The two affected windows gave Chinese/English/English
and English/English/English. A two-vote rule recovered neither. Stop
shortening the same recognizer's input.

### Selection and results

Use exactly the same mono 16 kHz samples and 60 s non-overlapping auto
windows. Only check windows of at least 15 s tagged English with Latin
text and no Han. A separate CPU recognizer must find at least 12 Han
characters before retrying with Chinese conditioning. Require one complete
unsplit retry covering exactly the requested samples, at least 12 Han,
at least three Latin runs, equal ordered digit strings including internal
decimal/group separators, and three or more distinct shared contiguous
Han trigrams covering at least half the candidate trigram positions by
count. A repeated trigram earns credit only once. This does not verify
spoken numbers, signs, units, names, negation or meaning. Never combine
fragments from the two recognizers. JSON keeps primary_text and each
replaced auto window in language_checks. Seek positions are computed
after selection.

| Development input | Automatic | Automatic + check | Chinese hint |
| --- | ---: | ---: | ---: |
| ASCEND 11 mixed CER, 6,361 chars | 1,186 (18.64%) | 693 (10.89%) | 688 (10.82%) |
| English word edits on the same 839 words | 312 | 199 | 204 |
| CoVoST 6 read replays WER, 333 words | 15 | 15 | 15 |
| Earnings21 native mono 4367318, 4,323 words | 421 | 421 | 843 |
| Earnings21 native mono 4384683, 3,599 words | 268 | 268 | 703 |
| Earnings21 stereo downmix 4386541, 2,715 words | 218 | 218 | 480 |

Native task replay of all 11 mixed recordings preserved the previous
auto text and original windows exactly. Deletions/insertions/substitutions
changed from 324/335/527 to 234/150/309. Only two files changed.
spk12-ses3 went from 398 to 92 edits and spk7-ses2 from 223 to 36.
Shared distinct trigrams over total candidate positions were 66/101
and 46/58 respectively. The new worst file is spk7-ses3 at 40/214
(18.69%). Mixed CER remains above the 10% goal. Prefer Chinese for
Mandarin-heavy material. An English-only recording incurs unnecessary
work in the new mode.

English controls reuse the verified existing primary transcripts and
time ranges. Ran the new native recognizer against all 73 call and
six reading windows. At most eight and three Han respectively. No
Chinese retry, identical texts including the four previous false positives.
This is a paired component check, not another end-to-end timing run.
After adding repetition and digit guards, replayed selection on all 81
eligible windows and reran both changed files in the Mac app. Same text.

### Cost and recovery

The isolated CPU passes took 289.96 s over 4,294.64 s of calls, 15.29 s
over 210.48 s of reading and 7.72 s over 116.78 s of affected mixed
windows. Some background activity, including other development tasks.
To avoid adding all of this time sequentially, run at most one local
CPU check while MLX decodes the next window. Keep the model, retries
and MLX memory access on the main thread. Send only the current bounded
PCM through a pipe. Retry or worker failure preserves the corresponding
primary and adds a warning. Cancellation remains terminal.

Same first four 60 s windows from each native mono call, once per order.
4384683 serial 33.09 s then pipelined 22.06 s. 4367318 pipelined
20.17 s then serial 28.70 s. All eight raw windows matched the original
run and all preview Han counts matched. Timings include inference and
CPU checks, exclude initial model load, alignment and export. Small
sample, uncontrolled host, some job overlap at the first transition.
These numbers cannot predict complete meeting delivery.

### Rejected alternative

On fixed 60 s windows, resampled the same waveform by 10/9 and 10/11
(including pitch change) and considered only identical token edits from
both additional passes relative to the main decode. Chinese hint on
ASCEND and SpeechIO, automatic on English reading. Mixed errors
688 → 709 slow, 733 fast, 668 if agreement edits applied. Six files
improved, two worsened, three tied. English word edits 204 → 186,
including 14 net edits from seven smartphone / smart phone boundaries
in one file. The agreement rule would delete 不是 before 开了吗 in
spk12-ses4. A simple protected-token filter gave 670. Finance errors
116/114/121/112 of 5,057, English read errors 15/15/13/15 of 333.
Two additional passes and a demonstrated negation loss rule out using
this as automatic correction.

An unrelated potential duplicate around 238–242 s in RAMC 1434 remains
unadjudicated. The reference contains two similar negated statements
around a short interjection. The aligned hypothesis contains one.
No rescoring or special case.

Local evidence under `.cache/evaluation/tempo-20261219` includes
`scores.log`, `langscore.log`, `witness.jsonl`, `checked.log`, `real2.log`,
`s1.log`, `more.log` and `final/`. Reproduce with the existing
`quality-large-mixed`, `quality-large-english` and `office-20261219-qwen`
development manifests. Run `asr-tool task run FILE --qwen -l zh-en`,
read the last status line, then `asr-tool task result TASK_ID`. Check
the source digest and primary_text against the prior auto output before
comparing the selected text. Do not tune this guard further on these
two examples. Independent generalization, semantic review and user
acceptance remain open.
