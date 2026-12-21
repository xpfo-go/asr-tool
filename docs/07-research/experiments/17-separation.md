# 短语回听与空间分离

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Disputed phrase playback (2026-12-19)

Compare the two reviewed drafts without reading annotations. Align
whole directional streams, matching each within-crop phrase once, with
identical category, contiguous characters and onsets within one second.
Report each unmatched occurrence with its source direction and nearby
text from the other draft. There were 13 / 6 / 1 flags by meeting.
Five were present in the older draft only and 15 in the newer one.
A separate comparison with labels found six additional negation hits
and three additional term hits. The unchanged quantity total hides a
gain of “一天” on M8004 and loss of “五十个” on M8010.

Re-extract every flagged direction from the full array at three
window lengths (2.5, 4 and 7 s). Decode all 60 clips offline with the
same Chinese prompt and no disputed phrase provided. Require the
literal phrase with forced onset within 500 ms. Of 20 flags, nine
had three supporting decodes, six had two, one had one and four had
none. One alignment was unavailable. The probes never change the draft.

- M8010 at 249.776 s, direction 2. The adaptive draft wrote “我说个”.
  All three probes recovered “五十个”, consistent with the older draft
  and the label. Other participants also mentioned fifty workstations.
- M8004 at 719.424 s, direction 0. The label begins “既然我们是盲盒儿”.
  The two shorter probes supported the wrong negation “既然我不是盲盒”.
  The seven-second probe recovered “我们是”. Majority voting would be
  unsafe here.
- M8011 at 1731.088 s. Two timed probes supported “抖音” on direction 1.
  The reference and the new transcript place this phrase on direction
  3. Acoustic support on a separated track alone cannot resolve ownership.

The additional peer check found exactly two same-phrase onsets within
one second on a different direction in the same version. They were
“五十个” (directions 2 and 0) and “抖音” (1 and 3). The former has
multiple annotated speakers saying it. The latter has one. The peer
annotation preserved all 20 original flags, timings and draft excerpts.
No correction or deletion was applied. The same development recordings
informed the phrase list and detector settings. No generalization
or product threshold claim follows.

[Reproduction](../../04-testing/benchmark/04-attribution.md#按方向扩展弱发言).
Local outputs in the ignored directory
`.cache/evaluation/adaptive-20261219` include `detection.jsonl`,
`single-check.json`, `adaptive.json`, `recheck/candidate.json`,
`recheck/verified.txt`, `recheck/peers`, and `recheck/relisten`.
The previous reviewed arm is `../order-20261219/order.json` relative
to the experiment directory. The local probe inputs were frozen before
adding peer annotations. Only the additional peer field differs.

## Close interruption onsets (2026-12-19)

On the adaptive reviewed four-direction draft, whole groups and
800 / 880 / 960 / 1040 / 1120 / 1200 ms punctuation pauses yielded
8294, 8400, 8114, 7840, 7956, 7940 and 8018 errors respectively.
For M8010 alone, the previous reviewed whole groups improved from
3870 to 3820. The benefit from the reading view fell from 330 to
271 errors, giving a net regression of nine. At 960 ms, reversed
reference-to-piece link pairs involving splits rose from 139 to 141,
merges from 63 to 71, both from one to two, and other from 30 to 31.

Rejoin one continuation at a time, starting from the same draft each
time. Of the 55 M8010 cuts, 17 increased errors, 29 reduced errors and
nine were neutral. Rejoining the continuation at 345.84 s cost 35
errors. Rejoining at 529.952 s saved 24. In that example the annotated
onsets were 529.95 and 529.97 s, while the predicted order put the
long competing remark first at 529.872 s. These interventions use the
reference only to diagnose an existing view.

As an exploratory alternative, let a continuation precede a new remark
on another direction within one 80 ms alignment step. Never pass another
continuation or reorder a direction. Also screened two to five steps.
At one step the four-direction adaptive reviewed error count fell from
7840 to 7807, with just one moved piece in each meeting. The adaptive
single-pass M8011 count rose from 1678 to 1684. The improvement depends
on very few cases and the same audio served for discovery and testing.
Keep the original view and all reported candidate scores unchanged.
[Reproduction](../../04-testing/benchmark/05-separation.md#单次插话与相近起点诊断).

## Speech outside the decoded windows (2026-12-19)

Freeze the six adaptive reviewed drafts above. Two different diagnostics
detect different omissions. Speaker-stream edit alignment wholly deleted
four turns of at least six characters, three in M8004 and one in M8019.
Checking the actual audio intervals instead found six long turns with
no intersecting same-direction ASR crop, five in M8004 and one in M8010.
A character can be matched elsewhere in a speaker's text. Conversely,
having a crop does not guarantee the corresponding words were decoded.
Across all lengths, 701 turns (922 characters) had zero crop intersection.

All three M8004 edit-deleted turns had no selected activity. Peak
direction probabilities were 0.252, 0.146 and 0.444. Without a 0.50
seed there was nothing to extend. At 600.14 s the target track averaged
0.976 Silero speech probability, but other directions also carried loud
speech. Even the reference crop decoded as “咱也回去吧” instead of
“贴贴贴什么来着”. A room-held-out retraining probe added per-track
Silero and relative Silero lead features to the prior detector. At a
fixed 0.50 threshold M8004 detector DER was 25.58% and the three peaks
were still below 0.50. We did not use this model to generate drafts.

Screen short gaps using the existing acoustic probabilities, restricting
to regions outside the entire original crop including any internal
pauses. Require at least 256 ms, a local peak of 0.20, directional
speech evidence and six frames of clearance. These heuristic choices
were informed by the development data. For each direction take up to
eight 2.56 s speech anchors from the original covered areas, ranked by
acoustic confidence and lack of competition. Extract local ERes2Net
base embeddings from separated audio with sherpa-onnx 1.13.8 CPU.
Model SHA-256 is
`1a331345f04805badbb495c775a6ddffcdd1a732567d5ec8b3d5749e3c7a5e4b`.
Use cosine similarity to the normalized mean for that direction minus
the highest competing similarity. No embedding vectors were saved.
Of 697 candidates, 143 had a positive margin. Decode each with the
same Chinese 1.7B 8-bit model, once with the short window and once
with up to 256 ms more at the end. Freeze the voice decision across
both versions. Do not overwrite any existing audio or recognized words.

| Strictly greater than | Added groups | Short / extra tail chronological errors | Short / extra tail speaker-stream errors |
| --- | ---: | ---: | ---: |
| No insertion | 0 | 10623 / 10623 | 6972 / 6972 |
| 0 | 143 | 10702 / 10748 | 6934 / 6977 |
| 0.05 | 89 | 10639 / 10650 | 6917 / 6924 |
| 0.10 | 54 | 10625 / 10622 | 6919 / 6916 |
| 0.15 | 24 | 10615 / 10611 | 6936 / 6932 |
| 0.20 | 15 | 10619 / 10615 | 6942 / 6938 |

Rebuild the short 0.10 and longer 0.15 variants as complete drafts.
Verify unchanged direction mappings, playback denominators, original
texts and agreement with the screening counts. The short variant
inserted an unsupported “没有” on M8004 at 208.576 s. Its DER was
12.97% but its chronological errors increased by two. The longer 0.15
variant avoided that example. It still inserted “参股” with no matching
speaker label on M8020 and wrote “导演” where the M8011 annotation
included “谣言”. Leave automatic insertion disabled.

| Longer 0.15 | Added | Chronological errors before / after | After CER | After DER | Speaker errors before / after |
| --- | ---: | ---: | ---: | ---: | ---: |
| M8004 | 7 | 2582 / 2569 | 23.98% | 18.59% | 2092 / 2077 |
| M8010 | 8 | 3549 / 3554 | 24.18% | 17.38% | 2099 / 2079 |
| M8011 | 1 | 1709 / 1709 | 15.16% | 12.54% | 988 / 988 |
| M8018 | 4 | 859 / 855 | 10.22% | 9.58% | 624 / 617 |
| M8019 | 1 | 1222 / 1221 | 14.58% | 7.62% | 676 / 675 |
| M8020 | 3 | 702 / 703 | 8.24% | 8.23% | 493 / 496 |
| Six pooled | 24 | 10623 / 10611 | 17.13% | 13.00% | 6972 / 6932 |

The 40 fewer speaker-stream errors comprise 49 fewer deletions, six
more insertions and three more substitutions. Timed matches rose from
55824 to 55874. Playback covered 2071/2825 openings with P95 0.318 s
and 12 over one second. Literal quantity matches rose to 267/284 by
recovering “五六个” on M8010. Term and negation matches remained
138/152 and 349/386. These counts do not penalize every new false fact.

The longer arm fully recovered “可以确定一下” at 980.14 s. At 23.65 s
“你给阐一下吧” became “你尝一下”, only a partial recovery. The number
of wholly deleted long turns fell from four to two. Zero-coverage long
turns fell from six to four. On M8004 at 51.47 s the mean VAD was 0.16,
at 524.65 and 600.14 s peak activity was below 0.20. On M8010 at
1186.03 s the voice margin was negative (−0.113). No reference-selected
audio was inserted. The largest remaining issue is beyond these short
uncovered turns. Even their initial 922 characters are fewer than the
1331-error gap to a pooled 15% CER. This comparison is a scale estimate,
not a bound on how edit alignments change after inserting words.

[Reproduction](../../04-testing/benchmark/05-separation.md#识别窗口外的独立弱发言).
Local files in `.cache/evaluation/missing-20261219` include
`inspect.log`, `models.log`, `gaps.log`, `extra.jsonl`, `long.jsonl`,
`selected.json`, `strict.json`, `strict-phrases.jsonl` and `results.txt`.

## Souden MVDR comparisons (2026-12-19)

Used the [TorchAudio Souden formulation](https://docs.pytorch.org/audio/2.8.0/generated/torchaudio.functional.mvdr_weights_souden.html)
and inspected the local implementation of `mvdr_weights_souden`.
Use the direction covariance as the target and the sum of other
direction covariances as noise, both with existing diagonal loading.
Normalize the solution of the noise covariance system by its trace
and apply the conjugated channel-zero weights. Compare with and
without the original square-root directional likelihood mask.

| Reference-window probe | Clips / characters | First mic | Original masked Wiener | Souden alone | Masked Souden |
| --- | ---: | ---: | ---: | ---: | ---: |
| Uncovered long turns | 6 / 39 | 41 | 30 | 37 | 24 |
| Majority overlap | 18 / 191 | 145 | 28 | 69 | 25 |
| No overlap, M8011 only | 6 / 59 | 3 | 2 | 2 | 2 |

Numbers are edit counts, including insertions. On the missing M8004
utterance at 524.65 s the new method emitted just “对”, down from
11 errors to seven, without reconstructing the lost sentence. The
600.14 s example still had seven errors. The six uncovered turns
were selected before insertion. Their results do not count toward
any complete transcript.

A second sample covered 30 new majority-overlapped turns from each
four-direction meeting. Verified no temporal overlap with the first
sample or another item of the second sample in the same recording.
Errors fell from 144 to 133 in 1029 characters. M8004 went from 73
to 61, M8010 from 42 to 41 and M8011 from 29 to 31. Seven clips
improved, four regressed and 79 had equal error counts. A paired
10,000-draw clip bootstrap (seed 42) gave a descriptive percentile
interval of −2.88 to +0.29 percentage points for the CER change.
Clips from a shared recording are correlated. This is a development
check with known target intervals, not independent meeting evidence.

For the actual-crop comparison return to the original reviewed arm
without gap insertion. Select 30 separated, continuous, unextended
1.5–8 s groups at evenly spaced indices in each four-direction meeting.
Selection used only the frozen group manifest. Reproduce the frozen
mono samples exactly before replacing each beam. Decode and realign
all 90 replacements offline. Verify unchanged waveform identities,
texts and alignment items on all 1935 other groups. The two-direction
reports were unchanged. This comparison may reuse audio from the
annotation-based probes above.

| Meeting | Groups with changed text including punctuation | Chronological errors before / after | Speaker-stream errors before / after |
| --- | ---: | ---: | ---: |
| M8004 | 12 | 2582 / 2576 | 2092 / 2087 |
| M8010 | 9 | 3549 / 3560 | 2099 / 2098 |
| M8011 | 2 | 1709 / 1709 | 988 / 987 |

Six-meeting CER rose from 10623 to 10628 errors (17.16%).
DER was 13.00%. Literal phrase checks were unchanged. Reject a blanket
filter switch. The clip results have not translated into better
chronological transcripts. Never add the clip gains to the gap results.
[Reproduction](../../04-testing/benchmark/05-separation.md#souden-mvdr-对照).
Local files under `.cache/evaluation/missing-20261219` include
`souden.json`, `more.json`, `paired.txt`, `trial.json` and
`trial-phrases.jsonl`.

## Turn coverage and deletion position (2026-12-19)

Use the direction assignment from the delivered draft, then compare
annotated turns with the full input extent of each corresponding
source crop. Count deletions in the original speaker-stream character
alignment. This yields disjoint categories without invented word times.
In each arm, the speaker-stream lengths, deletions, substitutions and
edit counts were checked against every meeting report.

| Original reviewed arm | Turns | Characters | Deleted | All of turn | Leading | Trailing | Internal |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| No crop | 701 | 922 | 662 | 607 | 21 | 34 | 0 |
| Partial single crop | 1479 | 18791 | 1428 | 85 | 283 | 705 | 355 |
| Multiple crops | 308 | 9548 | 508 | 0 | 36 | 115 | 357 |
| Entirely in one crop | 2563 | 32687 | 637 | 36 | 93 | 83 | 425 |
| All | 5051 | 61948 | 3235 | 728 | 433 | 937 | 1137 |

Of 3235 deletions, 2342 were on majority-overlapped turns. The longer
0.15 gap arm reduced these to 2297, but did little for internal losses
(1137 to 1138 across all turns). Partial single-crop turns accounted
for 705 of the 937 original trailing deletions. Next check whether the
audio actually ends early and whether local evidence of continuing
speech can separate omitted endings from simultaneous competing speech.
Do not infer that extending every cut will recover the missing text.
[Reproduction](../../04-testing/benchmark/05-separation.md#识别窗口覆盖与句内漏字位置).
Local outputs are `loss-base.jsonl`, `loss-strict.jsonl` and `maps.txt`
in the same ignored directory.

Split the partial single-crop turns by how early the source crop ends
relative to the reference turn. Intervals exclude the lower bound and
include the upper bound. Rechecked the original partitions after adding
these bins (`ending-base.jsonl` and `ending-strict.jsonl`).

| Uncovered ending | Original turns / trailing deletions | Longer 0.15 turns / trailing deletions |
| --- | ---: | ---: |
| None, start missing | 500 / 55 | 502 / 58 |
| 0–160 ms | 564 / 72 | 565 / 72 |
| 160–320 ms | 168 / 106 | 168 / 106 |
| 320–640 ms | 108 / 118 | 110 / 119 |
| 640–1280 ms | 97 / 187 | 93 / 179 |
| More than 1280 ms | 42 / 167 | 40 / 153 |

Thus 139 original turns ending more than 640 ms beyond the source crop
account for 354 of the 705 trailing deletions in this category. The
existing 640 ms tail probe cannot cover the entirety of these endings.
Use annotations for analysis only. A deployable continuation decision
must use local audio, predicted speech or the decoder alone.
