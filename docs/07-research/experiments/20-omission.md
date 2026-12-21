# 跨语言遗漏、局部复核和连续语音

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Three decoding candidates (2026-12-19)

The question was whether keeping alternatives in the original decoder
would recover missing English words. Same 1.7B 8-bit Qwen3-ASR, frozen
development audio and fixed 60 s cuts. Compared greedy decoding with
width three by cumulative log probability. No text correction or
reference-derived prompt. The width-one control matched the mixed and
English read text. Finance punctuation varied.

| Group | Greedy errors | Width three errors | Decode seconds |
|---|---:|---:|---:|
| ASCEND, Chinese prompt, 11 | 688/6361 | 663/6361 | 62.22 → 84.73 |
| SpeechIO finance, 6 | 116/5057 | 119/5057 | 72.83 → 98.34 |
| CoVoST English read, 6, words | 15/333 | 15/333 | 9.64 → 13.09 |

Mixed CER fell from 10.82% to 10.42%, still above 10%. Deletions,
insertions and substitutions went from 225/146/317 to 227/138/298.
English errors dropped from 204 to 196 of 839, with **77 deletions
in both**. Two files alone saved 18 and 13 character edits, including
fillers and word boundaries. No consistent improvement in other domains.
Keep greedy. Local evidence in `.cache/evaluation/terms-20261219/`
includes `beam.py`, `compare.py`, `score.py` and `scores.log`.

## Local disagreement review (2026-12-20)

A missing negation or amount can matter more than a small CER difference.
The optional file task `--check-facts` uses the existing independent
Whisper Turbo q8 path without speaker analysis. It compares nearby text
after the Qwen draft has been formed. It cannot adjudicate either ASR.
Source digests must match and durations must agree within 100 ms.
Only the comparison normalizes common spoken Chinese amounts, digit
sequences, decimals, percentages, signs, calendar and time units and
some English number forms. Keep anchors of at least two tokens on each
side of a difference of at most 16 tokens. Check the competing paragraph
within 5 s of the owner. Adjacent groups can borrow up to 16 tokens
across a gap of at most 1.5 s. The first affected primary position owns
the alert. No change to text, audio ranges, original references or scores.

Replayed existing paired hypotheses with matching source hashes.
The comparison uses original Qwen windows and Whisper paragraphs.
Cells count numeric / negation alerts. A paragraph may have several.

| Development group | First version | Extended comparison |
|---|---:|---:|
| Earnings-21, two mono and one downmix | 4 / 1 | 6 / 2 |
| ASCEND, 11 | 0 / 2 | 1 / 2 |
| English read, 6 | 0 / 0 | 0 / 0 |
| SpeechIO finance, 6 | 0 / 0 | 1 / 0 |

Of the new totals, native mono calls contributed 4 / 2 and downmix
2 / 0. A cross-window alert on 4367318 compares “1.7” with “$1.7
million”, with million in the reference. On 4384683 the reference
contains an inaudible span, so the second model's $1.8 million is
unverified. Both centuries flagged on the finance example occur in
nearby reference text. Repetition, segmentation, shorthand, homophones,
language changes and shared errors can all mislead this check. Counts
measure review workload only. No independent precision, recall or
evidence of meeting the 99% target.

Native tasks include playback alignment and a second full decoding.
The initial 1476.744 s phone task took 265.07 s and preserved all 25
windows of the original draft and delivered 222 paragraphs. Alerts on paragraphs
27, 61 and 193 can be opened directly from the first MCP page. Replaying
the updated comparison over aligned text additionally flags “Wanda’s”
versus “one day” at 192 and a repeated “not” at 194. Both remain
unresolved. Unit tests caught missed durations such as an entire “三天”
or “seven days” and false differences such as “two point five million”
and “2.5 million”. Keeping spoken English compounds together and
recognizing units recovered those omitted durations. The extra alert
at 192 illustrates a possible name versus duration false positive.
The resumed 216.01 s mixed file took 43.83 s and retained all 4
original Qwen windows. Whisper ran 11 review windows. Paragraph 15
has a possible negation change.
These are end-to-end timings without a paired latency control.
Leave the feature off by default. See the [native checks](../../04-testing/03-acceptance-records.md)
and `terms-20261219/{check.py,post.log,actual.py,resume/compare2.log,resume/units.log,resume/jump.log}`.

## Fixed-window batch decoding (2026-12-20)

Can a Mac user get a full draft sooner with no loss of wording?
Used the pinned [MLX Audio](https://github.com/Blaizzy/mlx-audio)
0.6.12 Qwen3-ASR batch implementation on M2 Pro 16 GB, network
denied, 1.7B 8-bit, temperature zero and identical language hints.
Use the private chunk call to avoid re-splitting audio. Group up
to four consecutive complete 60 s windows of one file with a 1,920
token budget per window. Use the original decoder for a final single
window and short tails. Verify waveform and source result digests,
sample coverage, all boundaries and completion before scoring.
No product dependency on the private API.

Within one loaded process, 4384683 first four minutes took 15.181,
10.746 and 8.200 s at widths 1, 2 and 4. Text, language and token
counts matched. In reverse order RAMC 1447 took 7.316, 9.067 and
12.119 s, with differences in two windows. ASCEND spk12 ses2 first
two minutes took 4.233 s at width two and 5.778 s sequentially,
with one changed window. These are individual runs.

| Frozen inputs | Sequential → batched errors | Text changed / windows | Decode seconds |
|---|---:|---:|---:|
| RAMC phones, 3 | 1223 → 1230 / 22217 chars | 22 / 97 | 319.41 → 184.14 |
| Earnings-21 native mono, 2 | 689 → 691 / 7922 words | 6 / 54 | 189.05 → 107.71 |
| Earnings-21 downmix, 1 | 218 → 220 / 2715 words | 4 / 19 | 66.43 → 37.55 |
| ASCEND mixed, 11 | 688 → 694 / 6361 chars | 3 / 23 | 62.22 → 54.75 |
| SpeechIO finance, 6 | 116 → 117 / 5057 chars | 4 / 26 | 72.83 → 48.72 |

Ran 14 files. Nine short mixed files have fewer than two complete
windows and reuse their sequential text and time in both columns.
The two eligible mixed recordings took 24.21 → 16.75 s. Full-file
sequential times come from saved baselines under uncontrolled host
load. These are inference times, excluding model load, speaker analysis,
alignment, review and export. Peak MLX bytes for the batch process
were 4,200,728,136, measured per file after resetting the peak.

RAMC deletions/insertions rose from 302/358 to 305/359. The largest
increase was 483 → 488 errors on 1434. Call deletions/insertions
went from 353/152 to 352/152, but name spellings and wording changed,
including “Curtis” versus “Kurt has”. Mixed deletions/insertions went
from 225/146 to 227/146, English errors 204 → 206 of 839 and English
deletions 77 → 78. Five of the six extra edits came from spk12 ses2.
The worst mixed rate stayed 39/214 on the short spk7 ses3. Finance
deletions/insertions went from 21/12 to 21/13. No human adjudication.
The wall-time gain is substantial, but none of these groups improved
raw recognition. Retain sequential decoding for files. No live changes.

Evidence in `.cache/evaluation/terms-20261219/resume/` includes
`batch.py`, `batch.log`, `fast.py`, `full.py`, `full.log`, `*-fast.json`,
`score_batch.py`, `changes.py` and `full-score.log`. Decode with the pinned
MLX environment and score separately with the evaluation environment.

## English omissions in mixed drafts (2026-12-20)

Reused the exact English word stream and JiWER alignment for all 11
ASCEND files. Group adjacent non-equal operations between matching words.
Count only the original deletion operations in each group. Compare
concatenated tokens without spaces to separate identical spelling from
possible lost wording. This is a diagnostic partition of the existing
score, with no rescoring or reference changes.

| English deletions by edit context | Greedy | Width three |
|---|---:|---:|
| Same letters when joined | 7 | 8 |
| One word with no English output in its edit group | 19 | 19 |
| Several words with no English output in their edit group | 19 | 16 |
| Other groups containing English output | 32 | 34 |
| All deletions | 77 | 77 |

In the greedy column, examples include “smart phone” versus “smartphone”
and “on line” versus “online”. Four of the 19 words in the multiword
row are “twenty thirty” and “twenty fifty”. The full spk12 ses2 transcript
has 2030 and 2050 at the same location. English-only scoring excludes
standalone digits and Chinese characters. On spk20 ses4, “when I was in”
before “elementary school” instead has Chinese text in the draft. Whether
this is language switching, a different sound or a lost phrase requires
the audio. Do not infer 77 lost meanings or silently discount edits.
Prioritize cross-language substitutions and genuine omissions over
word spacing in the next raw ASR comparison. See `resume/english.py`
and `resume/english.log` under the same local evidence directory.

## Cross-language phrase review (2026-12-20)

Can a second local recognizer restore missing English in Mandarin without
rewriting correct material? Kept the existing 53 development inputs frozen.
Controlled scoring uses the original reference, unchanged mixed CER and
the existing English-word JiWER alignment. On the 11 ASCEND files,
base Qwen3-ASR 1.7B 8-bit with a Chinese hint matched 677 English
positions of 839. Of 77 deletion positions, Whisper Turbo q8 matched
13, but lost 82 of the 677. The 0.6B Chinese run matched 7 and lost 35.
Positions are reference indices, so repeated words and alternative
alignments can change the counts. No conclusion about truth from voting.

### Compare context bias and no context

Used [MLX Audio](https://github.com/Blaizzy/mlx-audio) 0.6.12 hotwords
and the [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) context interface.
Unlike the prior annual report experiment, the source was an independent
decoder of the same audio. For each original 60 s window, extracted
English runs up to eight words from overlapping Whisper paragraphs.
Deduplicated without regard to case. Limited terms to 3–80 characters,
64 entries and 1,024 characters including delimiters. Kept short tails.
Compared to a rotated list from another file in the same group. For
finance rotate by two files to avoid the other part of the same video.
No references used in phrase selection. Applied the same treatment
even when the list was empty. This is a stress test, not evidence of
verbatim copying or a recommendation to supply arbitrary prompts.

Same media hashes, language, weights, temperature zero, token budgets
and sample boundaries. Alternated treatment order by file. The first
file per group also reproduced the archived empty-context windows and
text exactly. Network denied. One run each. Other CPU activity overlapped,
so no throughput conclusion. The 49 runs exclude cached baseline and
Whisper generation from timings.

| Development errors | Original | Same-waveform hints | Other-file hints |
|---|---:|---:|---:|
| 11 mixed, characters / 6361 | 688 | 774 | 694 |
| Mixed English words / 839 | 204 | 224 | 208 |
| 6 English read, words / 333 | 15 | 26 | 14 |
| 6 finance, characters / 5057 | 116 | 116 | 116 |

Mixed deletions/insertions went from 225/146 to 274/169 with same-file
hints. English deletions 77 → 76, but 24 previously matching positions
were lost and only two formerly deleted positions matched. The largest
regression was spk12 ses4, 158 → 217 character errors. On spk12 ses2,
“比如” became “不要” with same-file hints, while unrelated hints changed
“needn't” to “needed”. No automatic injection. Stop this line of work.

### Product decision

Reuse the existing local comparison only when requested. Between two
nearby matching anchors require at least two Chinese tokens versus at
least two English tokens, one script per side, in either direction.
Exclude purely numerical phrases from this label. The comparison
does not detect omissions without replacement or unanchored openings.
Names, transliterations and genuine switches may be legitimate.
Keep the optional label separate from the bilingual whole-window retry.

Four flagged differences on 11 mixed files with the original Qwen
windows. No additional language flags on three Earnings-21 calls, six
English read samples or six finance samples. Examples include a name in
two scripts, “或者 / for a”, “布拉… / blah…” and “回来我上 / when I was in”.
The reference contains “when I was in” and “或者” in their respective
phrases. Neither recognizer wins consistently. No automatic edit, new
inference pass beyond the optional Whisper check or change to CER.
Two examples also verified with real aligned desktop tasks, saved JSON,
MCP and audio retrieval. See [acceptance notes](../../04-testing/03-acceptance-records.md).

Evidence in `.cache/evaluation/phrases-20261220/` includes `pairs.py`,
`prepare.py`, frozen context manifests, `run.py`, `run.log`,
`context_score.py`, `score.log`, `product.log`, `verify.py`, `verify.log`,
`public/` and the isolated application. No independent validation claim.

## Streaming startup context (2026-12-20)

Followed up the earlier capture padding screen using the same mono PCM
in both conditions. In a local build only, fed 5,120 zero samples (320 ms)
to each newly opened bilingual Zipformer stream. No padding entered
the public audio clock or review audio. The encoder saw the extra
silence, so endpoint decisions could change. Replayed 160 ms packets
with network denied. All original events before run_end matched prior
unmodified runs. No gain, speaker processing or second-pass review.

| Group | Endpoint errors | Deletions / insertions | Stable opening by 1 s | Withdrawn characters |
|---|---:|---:|---:|---:|
| ASCEND 11 | 1825 → 1842 / 6361 | 996/108 → 963/135 | 95 → 91 / 213 | 492 → 826 |
| AliMeeting single channel 6 | 845 → 979 / 2150 | 738/11 → 910/7 | 39 → 35 / 147 | 353 → 259 |

Stable means the aligned first two characters remain through the
streaming endpoint in an overlapping interval. Count a single character
for one-character units. Used received sample time on unpaced replays
as an optimistic proxy. These are neither real-time wall delays nor
post-review finals. By 700 ms mixed openings fell from 40 to 31.
Single-channel empty endpoints increased from 21/68 to 44/89. The
largest regression was M8004 with 208 → 292 errors. Reject startup
padding. Test live policies against both first visibility and stability.
Local evidence under `phrases-20261220/` includes `priming.cpp`,
`preview.py`, `base/`, `prime/`, `live_score.py` and `live_score.log`.

## Clause review for live dictation (2026-12-20)

**User problem.** A disagreement on a number or a negation in one part
of an utterance could discard useful audio recognition elsewhere in it.
Kept the frozen development inputs, original references and normalization.
Reused the bilingual streaming Zipformer and the optional resident
[Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) 0.6B 8-bit MLX reviewer
on the M2 Pro, 16 GB. No text cleanup, prompt vocabulary or speaker analysis.

First separated streaming errors, reviewer output, native selection and
Swift protection. Of 133 mixed utterances, 87 survived both checks, 34
conflicted on protected content, 7 exceeded the edit bound and 5 were
rejected at the desktop. Diagnostic character edit counts before this change:

| Source | Streaming | All Qwen candidates, unchecked | C++ | Desktop | Desktop with auto language |
| --- | ---: | ---: | ---: | ---: | ---: |
| ASCEND mixed, 6,361 chars | 1,825 | 1,040 | 1,340 | 1,383 | 1,392 |
| AliMeeting single channel, 2,150 chars | 845 | 420 | 721 | 732 | 730 |

Auto language reduced mixed English word deletions from 169 to 154, but
total English word errors rose from 347 to 348 and character insertions
from 131 to 160. Keep Chinese prompting for this option. The unchecked
column includes candidates even for empty streaming output. It measures
neither safe delivery nor preservation of meaning.

**Change.** On protected-content rejection only, look for punctuation in
the acoustic candidate with two shared units on each side. Require a
unique match in both strings and consistent order. Units are Han characters
or case-folded English word tokens. Use original byte slices. Keep the
streaming clause for any failed check, then check the assembled sentence
again. Keep the existing 60% live edit bound, native sensitive-token
comparison and Swift date, unit, currency and negation checks. Skip empty,
invalid, oversized (>4,096 bytes per input) or ambiguous cases and reject
punctuation-only repairs. No second inference, new deadline or change to
default Whisper. Punctuation can be wrong, the retained original may
already contain a factual error and a splice may change meaning.

**End-to-end text comparison.** Replayed the original mono audio through
the rebuilt desktop engine. Compared paired logs with identical endpoint
IDs, times, streaming texts and full review candidates. Used the same
Swift Transcript with audio protection on both sides. Earlier archived
runs include three paced mixed replays. The new batch is unpaced. Compare
text only here. No queue or deadline fallback in these pairs. M8004 had
an empty failed review under both input levels. The last two rows use
the same six excerpts, one channel selected from each array.

| Audio | Partial / endpoints | Errors | CER | Delete | Insert | Substitute | Better / tied / worse |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Mixed, 11 | 12 / 133 | 1383 → 1339 | 21.74% → 21.05% | 684 → 665 | 131 → 132 | 568 → 542 | 4 / 7 / 0 |
| Far-field, 6 | 7 / 68 | 732 → 723 | 34.05% → 33.63% | 631 → 619 | 14 → 16 | 87 → 88 | 4 / 2 / 0 |
| Far-field, quiet boost enabled, 6 | 12 / 55 | 534 → 501 | 24.84% → 23.30% | 417 → 391 | 21 → 21 | 96 → 89 | 4 / 2 / 0 |

Mixed English word errors fell from 347 to 339 of 839 and English deletions
from 169 to 162. Of 44 fewer character edits, 43 came from spk12 and one
from spk20. The mixed-language disagreement check flagged a change from
“愤怒的炮” to “final report” matching the spk12 ses4 reference. No human
adjudication. Worst CER per row was spk20 ses1 (96/266), M8004 (188/386)
and M8010 (154/369). Development replays cannot establish the ≤8% mixed
near-microphone goal, independent generalization or safety of critical facts.

**Empty endpoints.** Without boost, 21 streaming endpoints were empty,
17 intersected annotated speech and 20 had a reviewer candidate. With
boost, segmentation changed, leaving 6 empty endpoints, 2 intersecting
annotated speech and 5 with a candidate. In each condition three candidates
said “嗯” outside annotated speech. Filling every gap in the new desktop
text would change errors from 723 to 585 without boost and from 501 to
501 with boost (insertions 21 → 24). A lower edit distance can even
reward a filler aligned to a later utterance. Timing and missing labels
prevent classifying these as confirmed hallucinations. Reject unconditional
gap filling and retain the independent streaming evidence requirement.

**Check normal-volume speech before recommending gain.** With clause
review active on both runs, enabling quiet boost on the 11 original mixed
recordings changed delivered errors from 1,339 to 1,359/6,361 (21.36%),
deletions from 665 to 685, insertions from 132 to 147 and substitutions
from 542 to 527. English errors fell by two but English deletions rose
from 162 to 167. Three recordings improved, six tied and two regressed.
Keep gain optional. Stop changing gain and punctuation thresholds here.

**Desktop replay.** Ran the source build with `-correctionMode off
--qwen-review --replay WAV --replay-output TXT`. With `--replay-realtime`
on spk12 ses3 (118.59 s), 4 partial reviews, 227/712 edits, stop to stable
369 ms. With `--boost-quiet` on M8011 (unpaced), 5 partial reviews,
131/601 edits. Both text files exactly matched the respective Swift log
renders. No correction request or external input attachment. The paced
case uses 160 ms audio packets and a software stop. No microphone P95,
first-preview delay, temperature-controlled speedup or memory delta measured.

Local artifacts in `.cache/evaluation/dictation-20261220/` include
`collect.py`, `automatic.py`, `analyze.py`, `compare.log`, `run.py`,
`actual/`, `boost/`, `render/main.swift`, `delivered.py`, `delivery.log`,
`gaps.py`, `mixed_boost.py`, `desktop.py` and corresponding logs.
Archive dependencies include the frozen mono manifest, live-review,
preview and phrases runs from Dec 19–20. Preserve the original logs
for whole-utterance comparisons. The current engine enables clause
selection in the optional Qwen path.

## Offline gain and missed utterances (2026-12-20)

**Question.** Do quieter passages explain missed words in ordinary files?
Repeat the existing [FFmpeg dynaudnorm](https://ffmpeg.org/ffmpeg-filters.html#dynaudnorm)
control with Qwen3-ASR 1.7B 8-bit. Apply FFmpeg 7.1.1 defaults once to
the complete mono float32 waveform (500 ms frames, 31-frame smoothing,
0.95 peak, 10× gain cap). No codec, timing or reference changes.
Chinese hint, temperature zero, 60 s fixed windows, no terms or cleanup,
MLX on M2 Pro 16 GB with network denied. Checked source hashes, sample
counts, budgets and window intervals. Alternated paired order on the six
single-channel AliMeeting excerpts. For ASCEND and SpeechIO reused the
frozen controls after reproducing all windows of the first file of each.
All 23 filtered runs completed without splitting. Filter preparation
including process launch took about 2.78 s in total. No controlled memory
or speed advantage claimed.

| Development audio | Edits / reference chars | Delete | Insert | Substitute | Better / equal / worse |
| --- | ---: | ---: | ---: | ---: | ---: |
| ASCEND mixed, 11 | 688 → 687 / 6361 | 225 → 227 | 146 → 145 | 317 → 315 | 3 / 7 / 1 |
| SpeechIO finance, 6 | 116 → 109 / 5057 | 21 → 21 | 12 → 11 | 83 → 77 | 2 / 4 / 0 |
| AliMeeting selected single channel, 6 | 315 → 311 / 2150 | 228 → 219 | 18 → 25 | 69 → 67 | 2 / 2 / 2 |

Mixed English word errors rose from 204 to 205/839, deletions from 77
to 78. No previously deleted English word became an exact hit. Worst
recordings by rate after filtering were spk7 ses3 (39/214), Mo78NorEv-A-1
(33/842) and M8010 (113/369). The latter improved overall but had number
and negation disagreements between outputs. No human adjudication.
Six of the seven fewer finance edits were in one replay.

Project a full character alignment onto each original reference utterance.
Flag any time intersection with another labeled speaker at the utterance
level, then take the bottom RMS quartile among the remaining utterances
per recording (ties included). The quiet subset's deletions stayed at
63/1325, 5/1180 and 1/275 respectively. In the far-field control 216 of
228 deleted characters belonged to utterances with some overlap. This
does not locate individual words inside overlapping audio. Order ambiguity
also affects the alignment. Keep the unfiltered product path and stop
level tuning. No full phone re-decode given the weak deletion results.

On the three archived RAMC phone controls (1223/22217 edits), 30 nonempty
normalized reference units aligned entirely to deletions. Nine are tags
(eight laughter, one sonant), 16 “嗯”, two “是”, two “对” and one “操作”.
Twenty of 21 short units belong to 1434. Brief acknowledgments can matter
in a meeting. No tag exclusions, corrections or semantic judgments here.

## Finding potential interruptions in source audio (2026-12-20)

**Delivery change.** Expose existing paragraph overlap flags as a desktop
jump and a cross-page MCP index. Let an Agent explicitly request the same
1.5 s of surrounding context already available by Option-click. No change
to raw recognition, diarization, speaker identity, citation bounds or the
default exported audio. Context can contain other speakers.

Reused the six unfiltered excerpts above. Ran current native speaker
analysis and Qwen3-ForcedAligner on the same single channel, 12/12 windows
aligned. For RAMC reproduced stored paragraph labels using saved alignments
and turns. On AliMeeting, 41 flagged paragraphs in just three of six
recordings cover 36.293 s, of which 25.883 s intersect 46.79 s of labeled
concurrency. M8018, M8019 and M8020 had no flags despite labeled overlap.
RAMC has no simultaneous speech labels but 143 flags over 83.472 s.
Neither model flags nor missing annotations establish the true event.

For reference utterances entirely deleted by the text alignment, require
one flagged clip to enclose the whole annotated interval. Compare original
clip bounds with the same flags expanded by 1.5 s on each side, capped at
the input boundaries. Count each reference utterance once.

| Group | Any intersection without context | Fully enclosed without → with context |
| --- | ---: | ---: |
| AliMeeting ≥3 normalized chars | 8/9 | 1 → 6 / 9 |
| AliMeeting 1–2 chars | 8/17 | 2 → 9 / 17 |
| RAMC lexical units, all 1–2 chars | 10/21 | 5 → 13 / 21 |

Listening to every far-field flag individually takes 36.29 → 159.29 s
(97.48 s after removing duplicate time). Phone clips take 83.47 → 512.47 s.
Keep context opt-in. This measures temporal coverage only. It cannot
demonstrate recovered words, correct attribution, precision of perceived
seek points or independent meeting accuracy.

Desktop M8011 with speaker analysis and fact checks enabled, text cleanup
disabled, produced the same raw 60 s windows, text and attributed
paragraphs as the unfiltered control. Verified all 17 flagged paragraph
IDs across three pages in both the task and reopened file. All 34 WAVs
matched their original mono PCM slices sample for sample. See the
[acceptance record](../../04-testing/03-acceptance-records.md).

Local evidence in `.cache/evaluation/file-level-20261220/` includes
`prepare.py`, `inputs.json`, `run.py`, `level.log`, `score.py`, `score.log`,
`missing.py`, `turns.py`, `align.py`, `locate.py`, `context.py`, `verify.py`,
paired outputs, logs and desktop replay. Reuses the frozen mixed and
finance manifests, live excerpt prefixes and RAMC source archives.

## Overlap-guided continuous separation screen (2026-12-20)

**User problem.** A single ASR stream misses words during overlapping
speech. Literature on [continuous speech separation for multi-talker ASR](https://arxiv.org/abs/2506.14204)
motivates a time-consistent separation front end. The existing optional
reviewer already uses MossFormer2, but fixed independent excerpts do not
preserve source order across the recording.

**Paired offline screen.** Reused all six existing single-channel AliMeeting
clips. Sample hashes and exact PCM matched the archived unfiltered inputs.
Ran the frozen MossFormer2 checkpoint in MPS on successive 12 s windows
with 6 s overlap, no per-recording thresholds. Chose channel permutation
between windows by minimum overlap energy of the channel difference signal,
then crossfaded the shared half. Unit tests recovered synthetic tracks
exactly within 1e-6, including deliberately flipped windows and incomplete
tail padding. Recognized both resulting full-length streams separately with
the same Qwen3-ASR 1.7B 8-bit Chinese setup, temperature zero, 60 s windows,
M2 Pro 16 GB and network denied. Aligned coverage was complete with no
generation retries. No text cleanup.

**Table clarification (2026-12-20).** These rows come from `route-score.log`.
The old detector activated two streams only in predicted overlap. The other
samples retained the mix on track one and silence on track two. The separate
full-time decode in `orc.log` had 699 errors. See the
[paired recheck](24-final.md#two-stream-recovery-on-mono-meetings-2026-12-20).

| Single-channel excerpt | Original CER errors | Two-stream ORC CER errors | Delete | Insert | Substitute |
| --- | ---: | ---: | ---: | ---: | ---: |
| M8004 | 56 | 59 | 37 → 20 | 4 → 6 | 15 → 33 |
| M8010 | 120 | 88 | 102 → 57 | 4 → 6 | 14 → 25 |
| M8018 | 32 | 32 | 13 → 13 | 5 → 5 | 14 → 14 |
| M8011 | 63 | 78 | 48 → 42 | 2 → 3 | 13 → 33 |
| M8019 | 32 | 32 | 26 → 26 | 1 → 1 | 5 → 5 |
| M8020 | 12 | 12 | 5 → 5 | 5 → 5 | 2 → 2 |
| Total | 315 / 2150 | 301 / 2150 | 231 → 163 | 21 → 26 | 63 → 112 |

ORC assigns each reference utterance to an output stream while preserving
within-stream order. The merged 301 count is an optimistic, reference-driven
assignment. The product has no validated way to choose these stream owners.
Only M8010 improved materially. M8004 and M8011 regressed, and three clips
had no activated regions. Of nine completely deleted lexical reference
units, full-time separation matched zero and overlap-only separation
matched one string with disputed timing and ownership.
A few crops contain a target word fragment such as
“公交” or “可能够呛”, without recovering the complete utterance.

A second diagnostic decoded only 14 context-expanded clips around native
speaker-turn overlap regions, with two separated tracks per clip. It also
failed to restore the fully missed target utterances exactly. Recognition
often filled the context with the dominant speaker, even though the
separator has two tracks. This is not an independent model vote. Keep
automatic insertion and stream merging rejected. Keep the user-selected,
review-only separator and visible but unverified text candidates. The
screen does not identify which output belongs to which person and does not
meet a net product benefit across recordings.

Artifacts are in `.cache/evaluation/css-20261220/` (`separate.py`,
`stitch.py`, `decode.py`, `routed.py`, `decode_crops.py`, `orc_cer.py`,
`crop.log`, `route-score.log`, `orc.log`). The 12 s silent-padding tail
is cropped from output. All samples are development recordings previously
used in research.
