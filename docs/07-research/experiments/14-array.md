# 阵列辅助与普通话切窗

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Array-assisted recovery of overlapping speech (2026-12-18)

This is an offline development experiment with eight simultaneous
microphone channels. It cannot be applied to the single channel used
in the preceding experiments. No headset tracks, text cleanup or
network access. Qwen3-ASR 1.7B 8-bit, Chinese hint. Compare against
channel zero decoded with the same model and windows. Use full-recording
phase differences and spherical clustering to find acoustic directions,
then estimate spatial covariance from high-margin blocks. This assumes
relatively stationary speakers. A change of seat or a reflection can
break the mapping. The initial runs use the annotated total number of
speakers. No labels assign a direction to a particular person.

### Controlled development excerpts

From M8004, M8010 and M8018, take 15 excerpts and 21 further disjoint
excerpts from the same recordings. Boundaries use annotated pauses.
The second batch also informed the duplicate rule. Neither batch is a
held-out acceptance test. One speaker permutation per excerpt. Score
every retained stream, charging extra streams as insertions. A one-stream
baseline is at a disadvantage on speaker-separated edit distance.
Count matched normalized four-character sequences independently of
output speaker identity, with multiplicity capped by reference counts.

| Peak simultaneous speakers | Clips | Reference characters | Mono cp errors | Full beam + duplicate filter | Time gate + nested duplicate filter | Four-gram hits mono → gated / reference |
| ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 14 | 829 | 63 | 63 | 63 | 606 → 606 / 787 |
| 2 | 15 | 943 | 432 | 243 | 171 | 549 → 613 / 842 |
| 3 | 7 | 674 | 446 | 267 | 156 | 286 → 353 / 597 |

Use `spatial-dev/fix`, `fix-extra`, `gated` and `gated-extra`.
The original exploratory runs lacked exact normalization for a symmetric
Hann window. After correcting that amplitude ripple, repeat both batches.
A single weak beam in M8010 at 1483.78–1501.65 s changed from short
speech to extensive leakage. Full beams on the three-way group yielded
170 insertions and 65 deletions. Gating reduced insertions to 4, while
deletions rose to 136. Gating also reduced four-gram matches from 417
to 353 in that group. Filtering only by whole-string similarity failed
on a short echo of a longer utterance in M8004 at 24.96–35.74 s.
Checking for nested duplication removed 20 additional errors in the
single-voice controls. This is a tuned diagnostic, not proof that
repeated agreements from different speakers will always survive.

In M8010 at 55.77–62.32 s, mono missed both rent and congestion. Full
spatial streams recovered both, but one stream turned the ring-road
phrase into unrelated words. Under continuous windows the gated
output retained the rent objection but missed congestion. Do not
infer key-fact preservation from an aggregate score.

### Contiguous starts without internal reference cuts

10 s windows, merging tails under 3 s. A single permutation covers
each continuous excerpt. The dominant-direction control assigns each
mono window to its strongest mean direction. The gated candidate keeps
directionally supported blocks with context, rejects similar streams
and falls back to mono if fewer than two outputs survive. Whole-recording
spatial templates use future audio. No real-time claims.

| Development recording | Seconds | Characters | Dominant cp errors | Gated cp errors | Four-gram hits dominant → gated |
| --- | ---: | ---: | ---: | ---: | --- |
| M8004 | 82.040 | 386 | 144 | 91 | 262 → 267 |
| M8010 | 62.505 | 369 | 216 | 60 | 187 → 239 |
| M8018 | 61.040 | 307 | 133 | 26 | 223 → 239 |
| M8011 | 114.660 | 601 | 245 | 43 | 431 → 481 |
| M8019 | 68.495 | 250 | 78 | 85 | 175 → 163 |
| M8020 | 69.190 | 237 | 53 | 13 | 200 → 204 |

The first group (`continuous`) improved from 493/1062 to 177/1062.
The second (`more`) has different speakers and recordings. Errors
went from 376/1088 to 141/1088. Four-gram recall increased from
75.75% to 79.70%, but precision declined from 83.52% to 82.97%.
The nested duplicate rule did not change these continuous runs.
Requiring multiple non-duplicate full beams before allowing gated
audio resulted in 301 and 274 errors, losing much of the gain.
M8019 regressed. The first minute contained weak direction evidence,
missed speech and a topic name misrecognized as a pay raise. The
direction and timing scores do not establish a causal explanation.

### Inferring the number of acoustic directions

For known multi-person recordings try two to six spherical clusters.
Stop before the first increase below 0.06 in mean best cosine similarity.
On `auto` and `auto-more`, five recordings matched the annotated count.
M8019 produced three directions for two people. The additional direction's
80 highest-scoring blocks had median RMS 17.2 dB below the recording
median. Its output included an unsupported person name. Gated cp errors
rose from 85 to 93. The original mono decode also misrecognized the topic
世界一家亲 as 世界加薪 in one window.

For `energy` and `energy-more` exclude blocks below or equal to one
quarter of median RMS **only during count selection**. Refit the
chosen number of directions on all blocks. The inferred counts were
4/4/2 and 4/2/2. All 170 model inputs matched the known-count runs
sample for sample. Reuse those decodes without claiming timing results.
Decisions, streams and metrics matched. The count rule was tuned on
these development recordings. It is not evidence for unseen rooms,
stationary noise, moving speakers, a single voice or soft speech.

Across the six starts (457.93 s), cp errors were 869 vs 318 over 2150
characters. Four-gram recall was 1478 vs 1593 over 2099, with 1860 vs
1985 output four-grams. M8019 remains worse than the dominant control.
These are **not** chronological ASR CER, DER or speaker-name accuracy.
Retain the six-case regression. Before larger trials, improve abstention
for uncertain directions and verify that answers, negations and numbers
survive. Keep single-channel research separate.

## Whole-recording array activity and text (2026-12-18)

Use the six full eight-channel development recordings. Select count
using the energy-filtered grid, then refit on all blocks. Activity DER
uses zero collar and includes overlap, missed speech and silence.
The strongest-direction control always selects exactly one speaker.
The phase-only alternative bridges an isolated 512 ms dropout per
direction. For beam-level activity, compute one RMS observation every
64 ms and smooth over three observations. The development sweep used
four amplitude floors, six relative thresholds and four dilation radii.
Energy alone produced severe leakage on M8004. Combine energy with
phase support, using a floor of 0.18, a 0.6 relative threshold and a
three-frame radius. If median inter-beam log-energy correlation exceeds
0.7, use the phase-only bridge. Parameters were chosen using the first
three recordings. Verify DER, reference speaker time, confusion, misses
and false alarms independently with pyannote.metrics to 1e-6.

| Meeting | Strongest only | Bridge | Adaptive | Adaptive missed / false / confused speaker seconds |
| --- | ---: | ---: | ---: | --- |
| M8004 | 34.41% | 29.64% | 29.64% | 452.22 / 121.73 / 33.37 |
| M8010 | 47.87% | 40.42% | 26.69% | 591.10 / 216.01 / 60.83 |
| M8018 | 18.80% | 16.95% | 14.40% | 129.04 / 97.02 / 5.89 |
| M8011 | 27.34% | 22.34% | 21.37% | 192.28 / 284.02 / 20.83 |
| M8019 | 25.82% | 29.88% | 13.81% | 180.94 / 80.60 / 1.89 |
| M8020 | 16.80% | 16.39% | 10.12% | 105.06 / 81.03 / 3.10 |

Pooled adaptive error was 20.41% over 13016.08 reference speaker
seconds. Three meetings exceeded 20%. This is the activity timeline
before ASR. It is not a measure of correctly attributed opinions.

### M8019, 1973.926 seconds

Full recording with 31582816 samples, 8375 reference characters and
568 utterances of six or more normalized characters. The fixed-window
run (`spatial-dev/whole-8019`) kept all mono samples in 198 windows.
98 windows retained multiple streams. The last incomplete 512 ms grid
block inherited the last score. Eight model inputs were reused after
exact input checks. The grouped run (`groups-8019`) combined nearby
speech per direction within 0.95 s, limited groups to 14 s and used the
original channel where no competing direction was detected. Elsewhere
it decoded the separated beam. In both cases the recognizer was 1.7B
8-bit with Chinese selected, network denied. Each stream assignment
is fixed over the entire meeting.

| Method | cp errors | Deletions | Insertions | Fully deleted units ≥6 | Correct four-grams / emitted |
| --- | ---: | ---: | ---: | ---: | --- |
| Mono by dominant direction | 2833 | 1529 | 537 | 52 | 5529 / 7377 |
| Fixed 10 s, gated and deduplicated | 1623 | 1043 | 178 | 22 | 5690 / 7504 |
| Grouped by activity | 1062 | 607 | 78 | 5 | 6106 / 7840 |

All 312 groups contained normalized text. Preserving all detected spans
in those groups yielded 13.81% DER. Time-ordered raw CER improved much
less than cpCER, from 1595/8375 (19.04%) on the mono control to
1535/8375 (18.33%) on the grouped output. One group can include multiple
utterances with a competing interjection, so order is not exact.
Among 33 minute bins, fixed gated output gained correct characters in
30 vs dominant and lost in 3. Grouping gained in 24 vs fixed gated, tied
in 1 and lost in 8. Four of the five remaining fully deleted utterances
were majority-overlap, including a question about the listener's view.

### M8010, 1856.322 seconds

The same offline model with Chinese selected decoded the 186 contiguous
10 s control windows (five reused) and all 958 activity groups. The
control used channel one. Grouping used the full eight-channel recording.
These runs differ in both preprocessing and segmentation.

| M8010, 14697 characters | Errors | Deletions | Insertions | Substitutions | Rate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mono chronological | 6968 | 5945 | 171 | 852 | 47.41% |
| Grouped chronological | 4583 | 2388 | 899 | 1296 | 31.18% |
| Grouped per direction (cpCER) | 2759 | 1698 | 209 | 852 | 18.77% |

All groups had text. DER was 26.69% including 591.10 missed, 216.01
false alarm and 60.83 confused speaker-seconds. A per-direction
alignment left one of 580 units of six or more characters fully deleted
(91.27 s). This cannot be compared directly to chronological omissions.
Text inspection found the expensive rent at 56.38 s, missed the traffic
comment at 56.66 s but found later mentions at 75.77 and 85.84 s.
Both speakers' tentative estimates of about 50 workstations survived
at 233.38 and 238.07 s. At 1326.82 s 停车位 became 林哥们.

Fixing the assignment by temporal overlap alone gave the same error
totals as optimal text assignment on both meetings. Of 7391 equal
characters on M8019, 7365 had intersecting group and reference intervals.
M8010 had 12045 of 12147. These counts exclude missed characters and
test intersection with a whole utterance. They do not establish word
timestamps, correct attribution of key points or factual accuracy.

### Standalone array draft

The first 120 s of M8019 contained 432 reference characters. Acoustic
estimation on the short input returned three directions, 32 groups,
247 chronological errors (222 insertions) and 266 cp errors. Providing
two directions gave 22 groups, 40 chronological errors (10 insertions)
and 44 cp errors. The known count uses additional information. Both
outputs matched the input SHA-256 and contained only in-bounds regions.
A second write to the automatic draft failed with the file unchanged.
This experiment requires fixed positions and synchronized microphones.

### Mono separation on two development batches

MossFormer2 on CPU with network access denied. The five columns of
errors use one optimal assignment per clip. Peak counts describe
simultaneous speech, so a peak-one clip can have alternating voices.
The conservative rule was selected after observing batch A. Batch B
draws from M8011, M8019 and M8020, with some M8011 audio overlapping
earlier exploratory work. Neither batch is blind acceptance data.

| Batch / peak | Clips | Chars | Original | 8 kHz round trip | Both | Gate | Conservative |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A / 1 | 14 | 829 | 63 | 77 | 648 | 133 | 63 |
| A / 2 | 15 | 943 | 432 | 456 | 392 | 259 | 230 |
| A / 3 | 7 | 674 | 446 | 488 | 277 | 277 | 333 |
| B / 1 | 6 | 396 | 37 | 37 | 322 | 112 | 9 |
| B / 2 | 6 | 459 | 311 | 290 | 88 | 88 | 153 |
| B / 3 | 2 | 144 | 96 | 85 | 83 | 83 | 96 |

For peak two in A, original and conservative matched 549 and 553
of 842 reference four-grams, emitting 718 and 774. Precision fell.
In B they matched 189 and 246 of 419, emitting 271 and 336. The
conservative rule kept two paths on four of six peak-two clips but
reverted on both peak-three clips. In B peak one, matched four-grams
fell from 355 to 344 despite fewer cp errors. A weak track previously
invented 三九手机集团有限公司. Keep the original available and avoid
automatic adoption based on cpCER alone.

### Interrupted pauses on fixed beams

Reused the original separated waveforms, splitting only on observed
gaps of at least 320 ms with at least 1.5 s of timeline on either side.
A competing group must have started after the current group began
and have activity inside the gap. Re-decoded the new pieces only.
A second diagnostic accepted a split only if its normalized character
sequence matched the original parent exactly. Neither rule sees labels.

| Meeting | Mode | Groups | Chronological errors | CER | cp errors |
| --- | --- | ---: | ---: | ---: | ---: |
| M8019 | Original | 312 | 1535 | 18.33% | 1062 |
| M8019 | Split | 331 | 1391 | 16.61% | 1061 |
| M8019 | Unchanged only | 323 | 1418 | 16.93% | 1062 |
| M8010 | Original | 958 | 4583 | 31.18% | 2759 |
| M8010 | Split | 1064 | 5330 | 36.27% | 2789 |
| M8010 | Unchanged only | 1001 | 5051 | 34.37% | 2759 |

All split groups had text. DER stayed constant. 293 and 863 original
groups respectively were reused. At 614.85–619.23 s in M8010 the
reference repeats 两三天. The split changed the second occurrence to
两三千. Even when per-direction characters are unchanged, sorting by
new group starts can damage global order. Keep the original grouping.

## Mandarin cut placement and spoken reference audit (2026-12-18)

FLEURS development, 18 replays, 409 source clips, automatic language,
60 s maximum, no network, no diarization or editing. The quiet option
uses the latest 200 ms interval in the final four seconds. The longest
option uses the midpoint of the longest qualifying run over eight seconds,
breaking ties in favor of the later interval. Both retain every sample.
The respective numbers of source clips containing cuts were 68, 63 and
56 for fixed, quiet and longest. Clip boundaries include room silence.

| Model | Cut | Errors / 14729 | CER | Process s | Listening diagnostic / 14233 |
| --- | --- | ---: | ---: | ---: | ---: |
| 0.6B | Fixed | 1147 | 7.79% | 131.51 | 652 (4.58%) |
| 0.6B | Quiet | 1090 | 7.40% | 133.21 | 595 (4.18%) |
| 0.6B | Longest | 1079 | 7.33% | 132.09 | 585 (4.11%) |
| 1.7B | Fixed | 1094 | 7.43% | 262.28 | 598 (4.20%) |
| 1.7B | Quiet | 1016 | 6.90% | 263.16 | 521 (3.66%) |
| 1.7B | Longest | 1008 | 6.84% | 284.11 | 513 (3.60%) |

One process per replay. Host load varied. The 1.7B quiet option improved
12 replays over fixed, tied two and lost four. Longest improved 11 over
fixed, tied one and lost six. Compared to quiet it gained on six, tied
three and lost nine. Worst raw CER for longest was 12.21% on 08.
Both options correctly retained 1978 on replay 12. The 121 integer
checks on quiet gave 43 exact, 52 spoken, 22 unresolved and four
flagged (including a comma before 1978). Longest gave 40 exact, 51
spoken, 27 unresolved and three flagged. Keep both options experimental.

Of 78 errors saved by 1.7B quiet, 52 came from 328 clips with neither
cut inside, 30 from the 50 cut under both policies, none from the 18
cut only by fixed, and four errors were added on the 13 newly cut.
Context changes can affect other clips. The 295 clips without ASCII
letters or digits had 194 errors in 9618 characters on quiet, 198 on
longest. These post-hoc strata cannot establish the 3% target.

In the 1.7B quiet run 643 of 1016 errors were in 61 clips containing
ASCII letters. Of 669 reference letters, 532 aligned as deletions and
23 as substitutions. Review of the audio for all 46 clips containing
63 Latin-only parentheticals found five additional spoken forms:

| Replay | Clip start | Extra spoken forms |
| --- | ---: | --- |
| 02 | 172.18 | CEP |
| 10 | 51.00 | NPWS, NSW |
| 10 | 159.52 | Ring |
| 14 | 126.10 | AI |

Replay 02 at 74.22 s had no spoken CEP, and replay 10 at 299.78 s had
no extra Ring. Replay 08 at 219.70 s and 09 at 173.58 s both had the
Chinese names without the three parenthetical foreign names. The
first Chhappan Bhog in a Latin-only parenthesis was not separately
read. The surrounding Chinese explanation containing a second mention
remains intact. Never infer the spoken content from punctuation alone.
The last column above is a developer listening sensitivity analysis
excluding only those 58 unread parentheticals in memory. All transcripts,
other wording, numbers and official reference files remain untouched.
This single review took place after inspecting errors. Independent
verbatim references are still required for acceptance.

## Causal context on meeting replays (2026-12-18)

The previous 6 s soft limit delivered 816 correct characters in time,
218 errors, worst end P95 4.54 s. We evaluated 461 distinct closed
intervals with the 1.7B model, Chinese hint, no speaker inference.
For each endpoint decode the previous and current audio together.
Accept a nonempty suffix only if the pair reproduces the entire previous
final after punctuation handling and that final contains at least four
alphanumeric characters. Otherwise decode just the current interval.
The endpoint-only screen compares normalized text. The paced probe
preserves surface text and skips only ordinary sentence delimiters.
It cannot infer a precise word boundary from text agreement.

| Limit | Standalone errors | Context errors | Correct by deadline with zero compute, standalone / context |
| --- | ---: | ---: | ---: |
| 2 s | 268 | 241 | 821 / 837 |
| 4 s | 250 | 241 | 813 / 821 |
| 6 s | 218 | 222 | 834 / 824 |

A separate causal energy-drop rule after 1.6 s allowed a single 80 ms
frame below 2.5% of recent 80th percentile power when that percentile
exceeded the adaptive floor. At 2, 3, 4 and 6 s caps, errors were
275, 265, 251, 223. The 6 s case reached 842 zero-compute matches.
No consistent improvement, no product change.

For both paced 2 s trials the first preview was scheduled after 400 ms,
the second 320 ms later. Automatic previews, Chinese finals, adaptive
thresholds, soft limit and 160 ms stale-preview limit. Identical
115 endpoint intervals. The context run used 56 of 94 pair attempts,
recomputing the other 38 independently. It missed the M8004 comment
about a broader range at 45.22 s while recovering the previous comment
about older and younger users. It cannot safely resolve interruptions.

| Paced run | Errors / 1062 | Correct by end + 2 s | Worst change P95 | Worst end P95 | Ends within 2 s / 67 | Skipped previews | Max drain |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Standalone | 268 | 821 | 1.09 s | 2.13 s | 60 | 3 | 0.31 s |
| Context | 241 | 836 | 1.27 s | 2.26 s | 55 | 25 | 0.74 s |

The change P95 measures any text change and excludes the seven onsets
without output in each run. Neither run proves the first words are
correct. Keep these experiments separate from the real microphone gate.

## Published approaches and local MLX continuation (2026-12-18)

- [FLEURS](https://arxiv.org/abs/2205.12446) describes raw, normalized
  and character-level transcripts. The original Parquet transcription
  and raw_transcription fields gave identical character sequences after
  this project's normalization on all 409 Mandarin validation clips.
  The project inserts one second of silence between clips and groups
  recordings, so the results cannot be compared directly to paper tables.
- [Whisper-Streaming](https://arxiv.org/abs/2307.14743) uses the longest
  common prefix of two consecutive updates for LocalAgreement-2. Earlier
  commitment simulations here found conflicts with endpoint recognition.
  Use agreement for display experiments without irrevocably locking text.
- [Qwen3-ASR report §4.5](https://arxiv.org/abs/2601.21337) reports
  2 s chunks, five-token fallback and four unfixed chunks. The
  [official code](https://github.com/QwenLM/Qwen3-ASR/blob/main/qwen_asr/inference/qwen3_asr.py#L584-L765)
  (Git blob d99b91512a5bbc1c15897d97752cfd86ea68d46e) uses vLLM,
  accumulates audio and skips prefixing for the first N chunks,
  default two. It then removes the last K tokens, retreating further
  if needed for valid Unicode. The following is an MLX adaptation,
  using Chinese output and bounded windows. No vLLM or KV cache reuse.

Each row uses 105 updates on the same three recordings. Single run,
generation time summed over updates including reused identical prompts.
The refresh run was independent. Times exclude loading and tokenization
of the retained prefix. Errors use only the final output in each window.

| Reset / initial unconditioned updates | Rollback | Generated tokens | Decode s | Errors |
| --- | --- | ---: | ---: | ---: |
| 10 s / 2 | Full decode | 1877 | 46.24 | 223 |
| 10 s / 2 | 5 | 1086 | 38.31 | 227 |
| 10 s / 2 | 10 | 1366 | 40.98 | 224 |
| 30 s / 4 | Full decode | 4992 | 103.98 | 200 |
| 30 s / 4 | 5 | 1262 | 60.69 | 202 |
| 30 s / 4 | 10 | 1639 | 65.72 | 204 |
| 30 s / 4 | 5, refresh final | 1816 | 67.52 | 200 |

Refreshing the final matched all nine control strings exactly.
The longest final decode took 1.99 s on top of waiting for the window.
These are throughput observations. A 30 s reset cannot meet a 2 s
end-to-final deadline without earlier endpoints.

### Paced continuation with independent finals

On the same 67 utterances, use a 6 s soft limit, Mandarin previews
and finals, 400 ms first preview and 320 ms second interval. Compare
the same MLX generator with no prefix and a five-token rollback after
two initial previews. Reset at every endpoint. Always re-decode the
full current segment for the final. The two runs use different probe
hashes because the explicit zero-token control was added after the
first run. Both check their input and intervals separately.

| Run | Onsets with change ≤1 s | Worst change P95 | Max per-recording P95 output lag | Withdrawn chars | Worst end P95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| live-natural-rollback0 | 57/67 | 1.134 s | 485 ms | 400 | 4.563 s |
| live-natural-rollback5 | 56/67 | 1.150 s | 413 ms | 392 | 4.540 s |

All 70 final strings and intervals matched each other and the existing
soft6 run. Both yielded 218 errors, 816 timely correct characters and
44/67 endings delivered within two seconds. The five-token option
conditioned 156 previews. A lower output lag did not translate to earlier
finals. Prioritize endpoint accuracy and a native streaming comparison
before considering this strategy for product use.

## Native meeting control on identical audio (2026-12-18)

Rebuilt live_replay_candidate. The local bilingual streaming Zipformer
(2023-02-20) and Whisper large-v3-turbo q8 review ran paced with network
denied. The test binary drains all reviews at EOF, unlike the CLI stop
deadline. The same 31 endpoint ranges were separately decoded by 1.7B
Chinese Qwen. No reference was used to find cuts. All 1062 reference
characters are included, including those covered by empty results.

| Dev excerpt | Native initial errors | Native final errors | Empty finals | Qwen errors on same endpoints | Correct by +2 s, native final / Qwen zero compute |
| --- | ---: | ---: | ---: | ---: | ---: |
| M8004 | 208 | 212 | 5 | 72 | 116 / 222 |
| M8010 | 161 | 163 | 0 | 125 | 52 / 184 |
| M8018 | 102 | 100 | 5 | 45 | 57 / 150 |
| Total | 471 | 475 | 10 | 242 | 225 / 556 |

Worst native end P95 was 11.36 s. Four utterances had no intersecting
nonempty final, and 17 onsets had no update during the utterance.
At 49.76–57.92 s in M8004 three consecutive empty finals covered a
discussion about product targeting and appearance. Using rejected
review text for empty finals would give 440 errors but includes
unrelated English fragments. Filling only empty finals from Qwen
gave 392 errors with 11 insertions versus nine originally. No
automatic replacement. Even assuming instantaneous inference on all
native cuts leaves fewer timely matches than the paced 6 s MLX run.
The model and endpoint schedule both need attention.
