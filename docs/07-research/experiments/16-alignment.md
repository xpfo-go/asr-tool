# 强制对齐、归属与插话顺序

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Forced alignment and frozen text (2026-12-19)

Ran [mlx-community/Qwen3-ForcedAligner-0.6B-8bit](https://modelscope.cn/models/mlx-community/Qwen3-ForcedAligner-0.6B-8bit)
on the original group WAVs and frozen 1.7B transcripts with networking
denied. The model predicts time slots for a supplied transcript, as
described in the [Qwen3-ASR report](https://arxiv.org/abs/2601.21337v2).
We use the MLX Audio implementation with its timestamp repair. Only
scoring uses reference text or speaker mapping. The model sees Chinese
as the language hint, with Latin tokens preserved. Every normalized
character in a multi-character token uses its token onset. No recognition
errors are corrected by this procedure.

On the original four recordings, all 2081 groups were processed.
The alignment loops took 44.25, 89.17, 48.28 and 48.10 seconds in order
M8019, M8010, M8004 and M8020, excluding model load. Peak MLX allocation
was 2455359580 bytes, not process RSS. The scorer rejected 38 groups
with out-of-bounds times. Four of the 1397 eligible matches used the
original uniform interpolation in their place. All baseline rows
and the unmatched denominator were checked against the original
seek logs. Of the 1987 units of at least six characters, 1397 aligned
on a contiguous four-character prefix within one group. Among these
matches, absolute start P95 fell from 1.128 s to 0.314 s and errors
over one second from 97 to four. A repeat score of the same output
produced identical JSON. This estimate excludes the 590 unmatched
units from the timing percentile and cannot establish the product's
key-statement coverage or recall.

The opt-in `--align-model` option on the single-model JSON adapter
and experimental array draft adds approximate playback positions.
A network-denied 68.495 s mono M8019 excerpt produced 225 positions
in two windows and a 120 s eight-channel probe with two directions
produced 424 positions across 22 groups. Compared with runs without
the option, text and recognition windows or segments were identical.
Ten and 21 tokens respectively had equal start and end. Use these as
seek hints only. With a missing model, the mono draft was preserved
and the optional index explicitly reported unavailable. Neither
adapter changes the default speaker or text order policy. The array
entry point uses the older adaptive activity rule, distinct from the
room-held-out research groups below.

### Ordering and measurement sensitivity

Three rules were compared on exactly the same per-direction words.
Keep the original order, sort intact groups by first aligned onset, or
allow a competing group to interrupt at punctuation if adjacent
character onsets differ by at least 480 ms and both sides have at least
three characters. The latter gap is not a measurement of silence.
We also screened 720 and 1000 ms, and versions ignoring punctuation.
For M8019 the 480 ms punctuation condition reduced chronological errors
from 1481 to 1222. For M8010 errors rose from 3966 to 5633. All three
two-person meetings are from R8009, so there is no independent test
of whether the participant count alone explains this contrast.

Another source of variation is the reference convention. For each
speaker, the number of touching annotation boundaries was 208/663,
436/957 and 378/872 for M8018, M8019 and M8020. It was 17/600,
3/1177 and 25/764 for M8004, M8010 and M8011. As a sensitivity check,
joining touching same-speaker annotations and retaining their earliest
onset reduced the apparent M8019 benefit from 259 to 55 errors and
M8018 from 170 to 84. These altered references were used only for
this check. The published scores keep all original references.

### Combining ordering and speaker times

After screening on the first four meetings, use 560 ms (two directions)
or 960 ms (four directions) as the maximum time gap between aligned
tokens in a continuous speaker interval. Add 80 ms context at both
ends, clipped to the original waveform. Invalid alignment restores the
original activity. A separate experiment scores the same rules on the
actual reordered segments. Only two-direction results use the 480 ms
punctuation split. Four-direction groups stay intact and are sorted
by their first aligned onset. Each split divides activity at the next
piece's first recognized onset. Checks require exactly the original
text per direction, the same total activity before and after splitting,
and identical cpCER. Both chronological CER and zero-collar DER are
recalculated on the resulting segments. The original per-group seek
comparison stays separate.

### Six complete development recordings

All six are public development recordings. M8018 and M8011 were
additional full transcriptions after the initial four, with their
openings and activity already studied. Neither is a blind test.
M8018 has 8362 characters over 1654.657 s, M8011 has 11271 over
1861.546 s. Their additional alignment runs took 41.50 and 69.51 s,
respectively. The last two full ASR logs were scored with the same
checks as the first four. All 3097 original groups had normalized text.
The comparisons below pool 10830.745 s with 61948 reference characters.

| Recording | Prefix hits / eligible | Uniform P95 s | Forced P95 s | Over one second before / after |
| --- | ---: | ---: | ---: | ---: |
| M8004 | 158/302 | 0.749 | 0.228 | 2 / 0 |
| M8010 | 343/580 | 0.963 | 0.142 | 16 / 2 |
| M8011 | 299/397 | 1.235 | 0.336 | 22 / 4 |
| M8018 | 354/441 | 1.092 | 0.318 | 26 / 1 |
| M8019 | 441/568 | 1.236 | 0.328 | 40 / 1 |
| M8020 | 455/537 | 1.185 | 0.326 | 39 / 1 |
| Pooled | 2050/2825 | 1.112 | 0.316 | 145 / 9 |

Of 3097 groups, 50 failed the waveform time checks. Four matched
starts in these groups used the baseline interpolation. All nine
remaining errors above one second were early. The largest was
2.464 s early at M8011 1647.28 s. The 775 unmatched eligible units,
all shorter utterances and manually identified key statements need
separate evaluation.

| Recording | Original errors | Combined errors | Original / combined CER | Protected / combined DER | Timed matches before / after |
| --- | ---: | ---: | ---: | ---: | ---: |
| M8004 | 2794 | 2787 | 26.08% / 26.01% | 23.06% / 20.86% | 8479 / 8480 |
| M8010 | 3966 | 3926 | 26.99% / 26.71% | 21.79% / 18.47% | 12615 / 12614 |
| M8011 | 1933 | 1890 | 17.15% / 16.77% | 17.82% / 11.65% | 10495 / 10489 |
| M8018 | 1029 | 859 | 12.31% / 10.27% | 12.67% / 9.37% | 7843 / 7841 |
| M8019 | 1481 | 1222 | 17.68% / 14.59% | 10.16% / 8.81% | 7826 / 7823 |
| M8020 | 844 | 702 | 9.90% / 8.23% | 10.94% / 8.67% | 8178 / 8174 |
| Pooled | 12047 | 11386 | 19.45% / 18.38% | 16.89% / 13.68% | 55436 / 55421 |

Original ASR with protected timing is the comparator. The combined
output gives 11.02% CER and 8.93% DER on the three two-person meetings,
23.45% and 17.03% on the three four-person meetings. The CER change
comes entirely from order. No previously missed words were recovered.
Applying the same 480 ms split everywhere would have increased errors
to 13849. With 1000 ms everywhere there were 11571. In particular
M8004 got worse with that split (2820 errors). Keep the ordering
experiment separate from the optional playback index.

The combined timeline cut false alarms from 917.074 to 426.698
speaker seconds and confusion from 86.728 to 53.936. Missed speech
rose from 1194.464 to 1299.746 seconds over 13016.08 reference
speaker seconds. Most additional missed time was in the two-person
set (212.988 to 317.058). The 15 fewer matches with intersecting speaker
time are a reason to investigate short turns before deploying this
timing rule. A correct character in an intersecting span does not by
itself prove correct attribution of a fact or opinion.

[Reproduction](../../04-testing/benchmark/04-attribution.md#离线强制对齐与插话顺序).
The ignored local directory `.cache/evaluation/forced-20261219/`
contains the pinned model in `q8`, original four alignment logs in
`raw`, later logs under `extra-*`, and the six-meeting checks in
`all-six.json`. The full group WAVs and baseline reports are in
`leak-room-20261219`. Both alignment and transcript checks retain
the input hash and original speaker ordering within each direction.

### Attribution margins and playback outliers (2026-12-19)

Reused all 3097 frozen groups from the six development meetings above.
At every reference and predicted endpoint, compare the positive deficit
in simultaneous speaker counts. The sample-level sweep reproduced all
six zero-collar pyannote miss totals. Moving from protected intervals
to aligned words with 80 ms margins added 149.070 and recovered 45.000
speaker seconds of missed activity on the two-person recordings.
Only 43.034 of those newly missed seconds were in overlapping speech.
Most new gaps occurred while one person was speaking.

| Context before / after | Two-person DER | Four-person DER | Pooled DER | Miss / false alarm / confusion in speaker seconds | Timed matches |
| --- | ---: | ---: | ---: | ---: | ---: |
| 80 / 80 ms | 8.93% | 17.03% | 13.68% | 1299.746 / 426.698 / 53.936 | 55421 |
| 160 / 160 ms | 8.42% | 17.17% | 13.55% | 1122.688 / 579.760 / 61.070 | 55423 |
| 240 / 160 ms for two, 80 / 240 ms for four | 8.71% | 16.94% | 13.53% | 1085.866 / 615.090 / 60.586 | 55423 |

All text, within-direction order, group counts and fallback counts
were identical for these three conditions. Symmetric 160 ms margins
recovered 97.656 speaker seconds in the two-person set. Misses fell
to 219.402 seconds, still 6.414 above protected timing. M8018 DER rose
from 9.37% to 9.63% and M8011 from 11.65% to 12.71%. Wider attribution
can label silence as speech. Keep the previous default.

For playback, retain all 2825 eligible units and the same 2050 located
openings. Eight of the nine errors over one second were associated
with a 1.04–2.96 s interval between the first two character onsets.
At M8020 349.41 s the final token in the group started at its 14 s end.
Excluding that token and checking the valid prefix changed this opening
to 0.126 s late. The index still falls back to the original group in
the application.

| Diagnostic on identical openings | Absolute P95 | Over 1 s | Late by over 400 ms |
| --- | ---: | ---: | ---: |
| Original forced alignment | 0.316 s | 9 | 9 |
| Valid prefix only for terminal boundary error | 0.314 s | 8 | 9 |
| Also infer an isolated first onset from four characters | 0.310 s | 0 | 13 |

Three new late starts were in M8010 and one in M8011. Starting playback too late
can hide the beginning of a statement. Do not automatically move these
timestamps. The same correction still left two errors over one second
on the changed four-person transcripts below.

### Restoring speech within four-person crops (2026-12-19)

Kept the same 2053 crops and direction assignments. Reconstructed
masked waveforms from the original eight channels and required exact
sample equality after applying the original gain. Restored 600 crops
containing internal gaps, including 581 separated tracks. Reused 1453
unchanged crops after waveform verification. Under network denial,
Qwen3-ASR 1.7B 8-bit with the same Chinese prompt changed 234 group
texts. Recomputed all alignment logs for the restoration arm. Alignment
loops took 47.68, 89.28 and 68.71 s respectively, excluding model load.
No empty groups. No independent acceptance audio or microphone input.

Unconditional restoration sometimes repeated speech already transcribed
in a different direction. In M8011, group 597 at 1653.44 s changed
from the correct “是的，是的，是的” to a long phrase also heard in group
595. Compare each new four-character sequence with the frozen original
groups in other directions whose crop times intersect. Revert the
whole change on a match. This restored the short reply. It also risks
rejecting genuine repetitions. The rule was developed after reviewing
these meetings. Two- and three-character checks were also explored.

| Meeting | Restored / reverted | Errors by original group onset, old / all / checked | Per-speaker deletions, old / checked | Insertions, old / checked | Substitutions, old / checked |
| --- | ---: | ---: | ---: | ---: | ---: |
| M8004 | 142 / 0 | 2794 / 2748 / 2748 | 1504 / 1427 | 114 / 128 | 677 / 688 |
| M8010 | 298 / 7 | 3966 / 3929 / 3920 | 1211 / 1160 | 193 / 206 | 809 / 798 |
| M8011 | 160 / 11 | 1933 / 1987 / 1931 | 406 / 391 | 259 / 256 | 331 / 346 |

In utterances with at least half of their duration overlapped, deletions
fell from 2414 to 2305. M8004 had seven fully deleted units of six or
more characters before and five after. This can overstate the semantic
gain. At 514.06 s the intended direction changed from “对对对” to
“这这这个”. The message about missing something was still absent.
No other meeting had a fully deleted long unit.

Re-score the actual combined transcript with first-character ordering
and 80 ms margins. The following comparison uses the same 36683 reference
characters and 7627.76 reference speaker seconds.

| Four-person condition | Chronological errors / CER | Per-speaker errors / cpCER | DER | Timed matches |
| --- | ---: | ---: | ---: | ---: |
| Prior combined | 8603 / 23.45% | 5504 / 15.00% | 17.03% | 31583 |
| Internal restoration | 8573 / 23.37% | 5464 / 14.90% | 17.11% | 31707 |
| With duplicate check | 8510 / 23.20% | 5400 / 14.72% | 17.01% | 31708 |
| Also extend all eligible tails | 8573 / 23.37% | 5432 / 14.81% | 16.88% | 31827 |
| Extend only supported changes | 8489 / 23.14% | 5365 / 14.63% | 16.87% | 31760 |

For the last two conditions, if the final character onset fell in the
last 160 ms of its group, append up to 640 ms from the separated
direction, stopping at the next same-direction crop or file end.
Leave existing samples intact. Extended 337 groups by 214.720 s in
total. The per-speaker insertion count rose from 590 to 730 with
unconditional extension. Of 207 changed outputs, accept 55 whose
added audio had at least half the RMS amplitude of the strongest
other direction and no novel four-character match in concurrent
peers. All 130 unchanged texts kept their original waveforms.
Ratios 0, 0.25, 0.5 and 1 were screened on these same recordings.
At 0.25 the original group order had fewer overall errors, but
M8011 worsened from 1931 to 1935. At 0.5 all three improved in that
screen. The final 0.5 rule reduced speaker-stream deletions from
3121 to 2906 relative to the prior combined result, with 37 extra
insertions and 39 extra substitutions.

As a sensitivity check, adapted the [MeetEval tcpWER algorithm](https://arxiv.org/abs/2307.11394)
using [MeetEval 0.4.3](https://github.com/fgnt/meeteval) with one token
per normalized character. Spread reference tokens over each labeled
utterance and use the aligned hypothesis onset or uniform midpoint
fallback. The 1 s / 5 s collar error counts were 6852 / 5587 before,
6775 / 5473 after internal restoration and duplicate checks, 6831 /
5519 with unrestricted extensions and 6750 / 5442 with screened
extensions. The computed reference times are approximate. A smaller
count here cannot substitute for chronological CER or a manual
assessment of key facts.

### Joint six-meeting candidate (2026-12-19)

Keep original two-direction transcripts and apply the two restoration
checks only to four-direction transcripts. Use symmetric 160 ms margins
for two and 80 ms before / 240 ms after for four. Keep previous ordering
rules and the unmodified forced playback clock. This is a development
choice after inspecting per-recording tradeoffs.

| Recording | Chronological errors / CER | DER | Timed matches | Matches conflicting with reference order |
| --- | ---: | ---: | ---: | ---: |
| M8004 | 2732 / 25.50% | 19.91% | 8571 | 300 |
| M8010 | 3869 / 26.33% | 17.81% | 12692 | 954 |
| M8011 | 1888 / 16.75% | 12.59% | 10498 | 483 |
| M8018 | 859 / 10.27% | 9.63% | 7841 | 113 |
| M8019 | 1222 / 14.59% | 7.64% | 7823 | 278 |
| M8020 | 702 / 8.23% | 8.17% | 8175 | 81 |
| Pooled | 11272 / 18.20% | 13.32% | 55600 | 2209 |

The final column counts the fewest removals needed to keep the fixed
same-speaker, time-intersecting matches in reference order. These
counts are directional diagnostics, not independent errors to subtract
from CER. M8010 has 2149 per-speaker errors versus 3869 chronological
errors and 954 conflicting matches. Test ordering separately from
acoustic changes. M8004 still has 1312 or more per-speaker deletions
even in the unrestricted extension trial.

Relative to the previous six-meeting combination, misses fell by
210.510 speaker seconds to 1089.236. False alarms rose by 158.354 to
585.052 and confusion rose by 5.500 to 59.436. DER regressed in
M8011 and M8018. Located openings stayed at 2050/2825, with eight
lost and eight gained. Playback P95 rose from 0.316 to 0.318 s and
the number over one second from nine to eleven. No production changes.
The two-person recordings are all from the same room and all six have
been used for development. No release conclusion follows.

[Reproduction and frozen inputs](../../04-testing/benchmark/04-attribution.md#四人组内声音恢复与跨方向重复检查).
Under the ignored `.cache/evaluation` directory, `forced-20261219/all`
links the original six alignment logs. `restore-20261219` contains
the full restoration, `guard` the duplicate checks, `extend` the longer
audio and `gate` the screened outputs. `candidate.json` contains the
per-recording and pooled score including all eligible playback rows.

### Negation review (2026-12-19)

Of the eight previously located openings lost by the joint candidate,
seven no longer contained the same four opening characters in the
original group. One M8004 group at 1120.58 s still contained the same
text, but the global per-speaker alignment no longer placed its prefix
there. M8004 295.31 s changed “电商” to “变身”. At 1210.62 s an even
more serious change dropped “不” from “不会的”.

After seeing that case, flagged replacements and deletions of common
negation markers relative to the original masked text. Reverting all
five flagged groups (3 / 1 / 1) preserved “不会的” but also reverted
a change involving “非常”, illustrating a false alarm. This variant
has 11273 chronological errors, 1089.876 missed speaker seconds,
55599 timed matches and 2051 located openings. Playback P95 remains
0.318 s with 11 errors over one second. It still contains “变身”.
Retain both results for review. The small difference in total CER
does not measure correctness of key facts. No manual fact acceptance
or production switch. [Reproduction](../../04-testing/benchmark/04-attribution.md#否定词改动回查)
and local `restore-20261219/negation.json`.

### Four-direction interruption order (2026-12-19)

Use the previous negation-review variant as the comparator (11273
errors). Freeze waveform hashes, all decoder strings including
punctuation, alignments and interval margins. Two-direction results are
unchanged. For four directions, allow an interruption at punctuation
when the next token starts at least 960 ms after the previous token
ends. Require two normalized characters on each side. Order pieces by
their first onset and rejoin adjacent pieces of the same group. A failed
alignment keeps its original crop start. No reference text is used to
generate the order. The threshold was selected on these development
recordings after exploring both adjacent onset differences and actual
pauses, different minimum lengths, cuts without punctuation and grouping
short pauses across crops. The last two can break phrases or present
a later remark before an earlier one, so neither was enabled.

| Meeting | Whole / new errors | New CER | DER | Original groups / pieces | Conflicting matches before / after |
| --- | ---: | ---: | ---: | ---: | ---: |
| M8004 | 2732 / 2720 | 25.38% | 19.94% | 441 / 445 | 300 / 293 |
| M8010 | 3870 / 3540 | 24.09% | 17.81% | 930 / 983 | 954 / 764 |
| M8011 | 1888 / 1734 | 15.38% | 12.59% | 682 / 714 | 483 / 392 |
| Four directions | 8490 / 7994 | 21.79% | 16.79% | 2053 / 2142 | 1737 / 1449 |

The same six recordings now give 10777 errors in 61948 characters
(17.40%, previously 18.20%). Speaker-stream counts, direction mapping,
playback rows and DER stayed unchanged (13.32% pooled). There were
55596 matched characters intersecting the attributed interval, down
three. All three were in “嗯，这个” at M8010 452.50 s. The words remain
in the transcript. The narrower piece no longer intersects that label.
The 2051 located openings and 0.318 s absolute P95 refer to the unchanged
source playback index. They do not validate the reading order or key facts.

On M8010, the 954 conflicting characters correspond to a different
diagnostic of 245 reversed pairs of distinct reference-to-piece links.
129 pairs involved an earlier piece spanning multiple reference turns,
88 involved an earlier turn split over multiple pieces and 28 were
other reversals. With the new view those counts are 63, 139 and 30
respectively, with one additional pair showing both patterns. Reducing
one type of error creates more of another. The number of matches in
each link varies, so pair counts are not counts of character errors.

| Frozen audio and text, four directions | Whole | 800 ms | 880 ms | 960 ms | 1040 ms | 1120 ms | 1200 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Previous negation review | 8490 | 8516 | 8233 | 7994 | 8099 | 8079 | 8167 |
| Original masked | 8603 | 8805 | 8424 | 8221 | 8231 | 8217 | 8269 |
| Restored without duplicate check | 8573 | 8590 | 8308 | 8073 | 8176 | 8158 | 8251 |

On the original masked M8004 transcript, 960 ms increased errors from
2787 to 2798. All three text versions come from the same recordings.
No independent acceptance data was used.

The experimental array command now supports an optional reading view.
On the 180–300 s portion of M8010, two network-denied runs with a
known four-direction count produced identical JSON after removing
the added reading field. All 63 source groups were aligned. The 69
reading pieces reconstructed each original segment, including all
punctuation. This smoke test used the command's own adaptive detector,
not the full-meeting research detector. No default change.
[Reproduction](../../04-testing/benchmark/04-attribution.md#四方向插话阅读视图).

### Connected weak speech (2026-12-19)

Reproduced the prior calibrated activity masks bit for bit using
room-held-out training. Compare a 0.50 seed to an extension through
contiguous frames with probability at least 0.30 in the same direction.
The threshold sweep also included 0.45, 0.40, 0.35, 0.25 and 0.20.
These results describe detection before text, alignment or filtering.

| Meeting | Detector DER before / after | Missed seconds before / after | False alarms before / after |
| --- | ---: | ---: | ---: |
| M8004 | 23.16% / 20.22% | 401.178 / 300.336 | 60.546 / 95.576 |
| M8010 | 21.78% / 21.86% | 473.352 / 356.432 | 187.352 / 305.824 |
| M8011 | 17.65% / 22.52% | 98.672 / 66.314 | 297.160 / 442.786 |

Decode only the M8004 development probe using the same 1.7B 8-bit
Chinese prompt with network denied. The new 417 groups were regenerated
with the reproduction script and verified against every decoded mono
waveform, direction and span. None were empty. Keep the original
internal gain mask in both controlled arms. Use the same 960 ms
reading view and 80 / 240 ms margins.

| M8004 | Chronological errors / CER | DER | Speaker deletions / insertions / substitutions | Timed matches | Located out of 302 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Masked 0.50 | 2798 / 26.11% | 20.51% | 1504 / 114 / 677 | 8480 | 158 |
| Masked connected 0.30 | 2596 / 24.23% | 18.30% | 1261 / 151 / 660 | 8757 | 170 |
| Separate multi-pass negation comparator | 2720 / 25.38% | 19.94% | 1384 / 133 / 708 | 8570 | 157 |

On the connected arm the whole-group order scored 2584 errors, 12
fewer than the reading view. In majority-overlapped utterances,
deletions fell from 1016 to 835 relative to the masked baseline.
Fully deleted long units fell from seven to four, but “你给阐一下吧”
at 23.65 s was newly lost. Playback P95 improved from 0.228 to 0.206 s
on different matched subsets. The direction at 1210.62 s kept “不会的”
while 295.31 s still had “变身” in place of “电商”. The M8011 increase
in false alarms rules out using this extension unconditionally.
Do not substitute the selected single recording into the pooled results.

[Reproduction](../../04-testing/benchmark/04-attribution.md#连接已有活动的弱发言).
Ignored local files in `.cache/evaluation/order-20261219` include
`order.json`, `pairs.jsonl`, `read.json`, `no-view.json`,
`growth/activity.jsonl`, `weak-combined.json` and `old-combined.json`.
The first decode ran at the root of this experiment, with the identical
regenerated inputs under `growth`.

### Directional weak speech (2026-12-19)

Six AliMeeting development recordings. Keep the room-held-out detector,
its 0.50 seeds and the same beam templates. Derive one additional
speech probability per direction using [Silero VAD v6.2](https://github.com/snakers4/silero-vad/tree/v6.2)
on each full separated track. Before scaling, check every 64 ms RMS
value against the frozen detector input. Set each direction's 95th
percentile RMS to 0.05, clip audio to ±1 and average consecutive pairs
of 32 ms observations. Use an independent state per direction. On four
M8004 group WAVs truncated to 218111 samples, all 212 × 4 pooled values
were identical to the single-stream implementation and to reversed
batch order after restoring the column order (ONNX Runtime 1.28.0 CPU).

Consider frames connected to seeds at a lower threshold of 0.30,
excluding the seeds. On these weak frames for direction d, measure the
fraction where its Silero score exceeds 0.5 and is strictly highest
across all directions. Multiply by the direction count. Interpolate
from a detector threshold of 0.50 at 0.4 to 0.30 at 0.8 with clamping.
Grow afresh from the original seeds using this per-direction threshold.
The adaptation function sees no reference labels. Its design and
parameters used these same recordings, including probes of absolute
VAD, relative lead, local growth and calibration ranges. It requires
the whole recording. This is an offline development result.

| Detector only | Thresholds in direction order | Extra 64 ms frames | DER fixed / connected 0.30 / adaptive |
| --- | --- | ---: | ---: |
| M8004 | .313, .449, .300, .500 | 1326 | 23.16% / 20.22% / 20.68% |
| M8010 | .500, .500, .300, .500 | 1020 | 21.78% / 21.86% / 20.63% |
| M8011 | .500, .307, .499, .500 | 332 | 17.65% / 22.52% / 17.60% |
| Six pooled | All two-direction thresholds stayed at .500 | 2678 | 18.18% / 19.91% / 17.50% |

Over 13016.080 reference speaker seconds, fixed / adaptive misses were
1134.018 / 1005.728 s, false alarms 1144.628 / 1187.730 s, confusion
88.034 / 84.160 s. On M8011, fixed / connected 0.30 / adaptive false
alarms were 297.160 / 442.786 / 308.046 s. These are pre-decoding
measurements. The delivered timeline below uses aligned words.

Keep the same 1.7B 8-bit Chinese decode and internal gain mask. Reuse
only identical direction, separation flag, sample spans and mono PCM.
Require the same text for alignment reuse. Of 426 / 921 / 678 groups,
129 / 711 / 549 matched the prior crops. Decode and align the other
636 with network denied. No empty groups. All 1044 two-direction
groups were unchanged. Use the same 960 ms reading order on all
four-direction arms and the prior two-direction configuration.
The 0.30 probe on M8004 alone is excluded.

| Single pass | Chronological errors fixed / adaptive | Adaptive CER | Delivered DER fixed / adaptive | cp errors fixed / adaptive | Timed matches | Order conflicts | Located openings |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| M8018 | 859 / 859 | 10.27% | 9.63% / 9.63% | 624 / 624 | 7841 | 113 | 354/441 |
| M8019 | 1222 / 1222 | 14.59% | 7.64% / 7.64% | 676 / 676 | 7823 | 278 | 441/568 |
| M8020 | 702 / 702 | 8.23% | 8.17% / 8.17% | 493 / 493 | 8175 | 81 | 455/537 |
| M8004 | 2798 / 2713 | 25.32% | 20.51% / 18.96% | 2295 / 2137 | 8675 | 319 | 172/302 |
| M8010 | 3689 / 3627 | 24.68% | 17.91% / 17.65% | 2213 / 2138 | 12700 | 823 | 348/580 |
| M8011 | 1734 / 1678 | 14.89% | 12.44% / 12.38% | 996 / 992 | 10501 | 379 | 299/397 |

Acoustic assignment and minimum-error speaker assignment yielded equal
error totals on each recording. The four-direction cp counts fell by
237 errors (259 fewer deletions, 38 more insertions, 16 fewer
substitutions). The chronological count fell by 203. M8004 deletions
in majority-overlapped turns fell from 1016 to 893. Four long turns
were entirely lost, down from seven, including a new loss of
“你给阐一下吧” at 23.65 s. The “电商” to “变身” error remained.

Use a literal phrase diagnostic on the same delivered pieces. After
one acoustic speaker assignment, align compacted characters once per
speaker. Require contiguous equal characters and intersection of
every contributing piece with the annotated turn. Patterns include
negation, quantities with units (excluding 一个, 一点 and 一块) and
12 development terms. These are selected string matches. They do not
measure meaning, precision of newly asserted facts or human acceptance.

| Six meetings | Chronological errors / CER | cpCER | DER | Timed matches | Located / 2825 | P95 seconds / over 1 s | Negative / 386 | Quantity / 284 | Term / 152 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fixed single | 11004 / 17.76% | 11.78% | 13.41% | 55420 | 2050 | .316 / 9 | 342 | 266 | 137 |
| Fixed reviewed | 10777 / 17.40% | 11.56% | 13.32% | 55596 | 2051 | .318 / 11 | 343 | 266 | 135 |
| Adaptive single | 10801 / 17.44% | 11.40% | 13.09% | 55715 | 2069 | .316 / 10 | 348 | 266 | 137 |
| Adaptive reviewed | 10623 / 17.15% | 11.25% | 13.05% | 55824 | 2070 | .318 / 12 | 349 | 266 | 138 |

The second pass used the previous pipeline on the new crops, including
the same duplicate, tail-energy and negation checks. Restore 547 gapped
crops. Reject 19 for concurrent duplicates. Of 302 tail extensions,
take 43, leave 125 unchanged, reject 130 for weak energy and four for
duplicates. Revert five groups for potential negation changes. All
three four-direction meetings used the same rules. Compare both reviewed
drafts below. The two-direction group is identical. Verified unchanged
speaker mappings, reference lengths and all 2825 playback row identities
across all four arms. The full fixed single-pass rerun from frozen logs
also reproduced every meeting report and the pooled result.

| Reviewed | Errors fixed / adaptive | CER adaptive | DER fixed / adaptive | cp errors fixed / adaptive | Timed matches | Order conflicts fixed / adaptive | Located openings |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| M8004 | 2720 / 2582 | 24.10% | 19.94% / 18.71% | 2225 / 2092 | 8728 | 293 / 266 | 172/302 |
| M8010 | 3540 / 3549 | 24.15% | 17.81% / 17.51% | 2150 / 2099 | 12753 | 764 / 796 | 349/580 |
| M8011 | 1734 / 1709 | 15.16% | 12.59% / 12.56% | 991 / 988 | 10504 | 392 / 393 | 299/397 |
| Four directions | 7994 / 7840 | 21.37% | 16.79% / 16.32% | 5366 / 5179 | 31985 | 1449 / 1455 | 820/1279 |

Compared with the fixed reviewed arm, speaker-stream deletions fell by
200, insertions rose by 23 and substitutions fell by 10. M8010 still
had nine more chronological errors even with 51 fewer speaker-stream
errors. M8011 did better with the adaptive single pass than after review.
Do not splice the better recording into the reviewed arm. M8004 still
lost “你给阐一下吧” at 23.65 s, “贴贴贴什么来着” at 600.14 s and
“可以确定一下” at 980.14 s. Majority-overlapped deletions fell to 849
on this recording. Of all 61948 characters, at most 9292 errors would
meet a pooled 15% threshold. The reviewed arm still exceeds that by
1331. Pooled development performance cannot certify a recording group.
