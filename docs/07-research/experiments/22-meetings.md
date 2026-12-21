# 第二路发言、整场归属和事实分歧

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Recovering a second voice in mono drafts (2026-12-20)

**Problem.** A readable transcript can attribute an entire conversation
to one participant. On the same six AliMeeting single-channel excerpts,
three had one output identity, no overlap indicators and two reference
identities each. Local [pyannote segmentation 3.0](https://huggingface.co/pyannote/segmentation-3.0)
still found concurrent speech. In [sherpa-onnx 1.13.8](https://github.com/k2-fsa/sherpa-onnx/blob/v1.13.8/sherpa-onnx/csrc/offline-speaker-diarization-pyannote-impl.h)
a single 10 s window bypasses clustering. Across multiple windows,
ReLabel can combine local tracks under one cluster. Once only one column
remains, no frame can retain two labels.

**Alternatives.** Same PCM, official references, Qwen3-ASR 1.7B 8-bit
Chinese 60 s draft, Qwen3-ForcedAligner, paragraph assignment and scoring
as [before](19-dictation.md#speaker-attribution-for-mono-qwen-drafts-2026-12-19).
Pooled final paragraph DER uses zero collar, all reference speaker time,
unknown counted as missing. cpCER includes unassigned output as insertions
and uses a full-recording permutation. It can exceed 100%.

| Configuration | Six far excerpts DER / cpCER | Three complete RAMC DER / cpCER |
| --- | ---: | ---: |
| ERes2Net automatic | 51.49% / 83.35% | 27.02% / 29.25% |
| Legacy WeSpeaker pipeline | 52.25% / 84.70% | 40.05% / 58.91% |
| Always two clusters | 42.88% / 62.51% | 33.51% / 44.16% |
| Conditional retry | 42.85% / 62.51% | 27.02% / 29.25% (unchanged by construction) |

Legacy changes the embedding, clustering threshold and available refinement.
It also merged those same three pairs. Forcing two clusters harms complete
phone conversations. All three full phone passes already produced multiple
clusters, so reuse the original outputs for the last row. Keep disputed
reference identities in 1422 unchanged. No new recording or reference edit.

**Decision rule.** Only the opt-in Chinese Qwen meeting worker using
ERes2Net checks a single raw cluster. Use at most 12 uniformly spread pairs
of complete 10 s windows on the existing 5 s grid. No check below 15 s.
Compare activity within the shared time, never speaker numbers across
windows. Require at least 200 ms of coincident overlap or two solo spans
of at least 1.5 s each that both views assign to different identities.
On the first such event, retry once at two clusters on the original PCM.
Require the full pass to agree on that event, plus at least two separate
turns per speaker with 1.5 s of solo speech and silhouette at least 0.4.
These are heuristics using the current segmentation and refinement scales.
Silhouettes are not probabilities. No reference count, transcript content,
speaker name, per-file exception, new weights or new service. Preserve the
original on failure or insufficient evidence. The two views use the same
model and source. Agreement cannot certify two people or establish identity.

### Delivered far-field results

| Excerpt | Original CER | Paragraph DER before → after | cpCER before → after |
| --- | ---: | ---: | ---: |
| M8004 | 14.51% | 70.19% → 70.19% | 124.09% → 124.09% |
| M8010 | 32.52% | 62.16% → 62.16% | 78.59% → 78.59% |
| M8018 | 10.42% | 51.02% → 16.33% | 102.28% → 18.57% |
| M8011 | 10.48% | 46.28% → 46.28% | 71.21% → 71.21% |
| M8019 | 12.80% | 50.72% → 26.56% | 80.80% → 27.20% |
| M8020 | 5.06% | 22.67% → 12.80% | 33.33% → 9.28% |

All gains here come from R8009. Raw turn DER 40.40% → 28.82%.
Delivered confusion fell from 108.16 to 60.66 s, missed time rose from
126.80 to 134.16 s and false alarm stayed 4.13 s over 464.32 reference
speaker seconds. cpCER errors 1,792 → 1,344 over 2,150 characters,
including 197 → 237 unassigned characters. Paragraphs 148 → 156.

The original chronological CER remains 315/2,150 (14.65%) including
228 deletions, 69 substitutions and 18 insertions. In a separate global
character alignment, among 1,853 equal characters the cpCER permutation
gives 1,098 → 1,336 correct, 587 → 317 wrong and 168 → 200 unassigned.
Ordering ambiguities and repeated characters limit this diagnostic.
It does not measure the ownership of important decisions. Of the 228
deletions, 216 were in reference units touching concurrent speech.
Overlap-marked paragraphs rose from 41 to 54, covering 36.293 → 43.333 s,
intersecting 25.883 → 31.043 of 46.79 labeled concurrent seconds.
They touched 8 → 9 of nine wholly deleted units of at least three
normalized characters. The audio is easier to find, but no deleted words
were restored. The 20% DER target and the worst-file CER remain unresolved.

### Transfer and controls

Use the same three mobile conversations as a stress test. Take the first
complete 60 s window every five minutes, 21 in all. Analyze each as a
standalone file. Clip reference turns at both ends. Reuse those exact
60 s ASR windows and aligned tokens for paragraph scoring. Each minute
gets a fresh identity permutation, so these numbers cannot replace
full-file results. No assumption about speaker count or overlap labels.

| Seven windows per call | Original paragraph DER | Overlap evidence only | Overlap or turn change |
| --- | ---: | ---: | ---: |
| 1422 | 34.01% | 34.01% | 25.12% |
| 1434 | 17.77% | 17.77% | 17.77% |
| 1447 | 24.33% | 22.43% | 22.41% |
| Pooled | 25.60% | 25.01% | 21.83% |

Raw turn DER 27.07% → 26.49% → 23.22%. The final version attempted
seven retries, kept three, improved those three and left 18 windows
unchanged. On 1447 at minute five, the first qualifying event failed
confirmation and the combined rule missed a gain observed with overlap
alone. Keep the conservative stop instead of searching for a favorable
event. A forced two-way split of the one single-reference-speaker
window raised raw DER from 9.80% to 54.44%. The guard left it unchanged.

On all 70 original FLEURS Mandarin source clips at least 15 s long within
the frozen replays, and six SpeechIO video replays, all prior one-speaker
turns stayed identical. This checks for new splits, not human verification
of participant counts. All comparisons are development diagnostics.
Short windows from an existing source are dependent. Stop tuning the
gate and prioritize whole-file identity continuity and unrecovered speech.

### Runtime and reproduction

Rebuilt the Release CLI twice from the same objects, toggling just the
meeting worker's single-speaker check. Ran two counterbalanced pairs per
excerpt serially under network denial on M2 Pro, 16 GB. All 24 native
turn outputs reproduced their respective results. Summed mean worker
time for six recordings 16.17 → 23.28 s. Mean per triggered input
2.34 → 4.72 s, other three 3.05 → 3.04 s. Maximum worker RSS
308.1 → 348.8 MiB via macOS time -l. This includes process launch and
excludes transcription and alignment. The extra full pass may be
expensive on a long file. The local probe limit bounds only screening.

Local evidence in `.cache/evaluation/mono-speakers-20261220/` includes
`turn.py`, `local.py`, `pairs_test.py`, `score_all.py` and `score.log` for
isolated alternatives. The retry row in that log is a simulation. Use
`check.py` (before, after for overlap only, combined for final),
`final_product.py`, `verify_final.py`, `verify.log` and `paired_runtime.py`
for the shipped source path. `transfer.py`, `switch.py`, `combined.py`
and `phone_score.py` document mobile controls, exploratory frame agreement
and the final native replay. See [acceptance checks](../../04-testing/records/04-2026-12-20.md#2026-12-20-单声道会议的单人误判复核).

## Whole recording speaker review (2026-12-20)

**Problem.** A speaker who reappears under several anonymous numbers is
hard to follow and quote. Among the [previous mono inputs](#recovering-a-second-voice-in-mono-drafts-2026-12-20),
RAMC 1434 produced six groups for two reference speakers. Its third and
fourth groups covered about 67 and 51 seconds respectively. Both included
time attributed to each reference speaker. A blanket merge would erase
some simultaneous intervals. In 1422 and 1447 there were already two
groups. More than one failure mode can produce a high DER.

### Model and method controls

Reused all six single-channel AliMeeting excerpts and all three complete
RAMC phone recordings. Same original audio fingerprints, Chinese Qwen
1.7B 8-bit draft, 60 s ASR windows, alignment, official references and
paragraph scoring, no correction or reference speaker counts. The preceding
single-speaker check is part of the baseline. Use zero collar and count
overlap and unknowns in final paragraph DER. cpCER uses one permutation
per recording, including unassigned characters. All results are development
data. No new recordings, gold edits, label adjudication or held-out tuning.

Reviewed [3D-Speaker inference](https://github.com/modelscope/3D-Speaker/blob/065629c313eaf1a01c65c640c46d77e61e9607b4/speakerlab/bin/infer_diarization.py)
and [CommonClustering](https://github.com/modelscope/3D-Speaker/blob/065629c313eaf1a01c65c640c46d77e61e9607b4/speakerlab/process/cluster.py).
Compared the recommended CAM++ Chinese/English advanced model via the
[sherpa-onnx export](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models),
28,281,165 bytes, SHA-256
`53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b`,
with installed ERes2Net. Only model path and expected length changed
in the isolated native swap. A second diagnostic compared normalized
centroids from up to eight evenly spread clean crops per group (1.5–3 s,
at least three crops). Merge smaller groups above 0.8 cosine only on
turns without intersections. Removing this safeguard helped 1434 but
would erase overlap indications. Reject global ID substitution.

| Variant | Far DER / cpCER | Complete mobile DER / cpCER |
| --- | ---: | ---: |
| Native ERes2Net | 42.85% / 62.51% | 27.02% / 29.25% |
| Native CAM++ | 43.97% / 64.19% | 25.04% / 24.79% |
| ERes2Net centroids on isolated turns | 42.85% / 62.51% | 27.02% / 29.25% |
| CAM++ centroids on isolated turns | 42.85% / 62.51% | 26.59% / 28.30% |
| CAM++ spectral, single track only | 23.86% / 22.79% | 24.08% / 22.49% |
| ERes2Net spectral, single track only | 21.64% / 20.37% | 24.12% / 22.54% |
| CAM++ spectral with overlap intervals | 32.18% / 38.33% | 25.34% / 25.45% |
| ERes2Net spectral with overlap intervals | 30.42% / 36.09% | 25.38% / 25.47% |
| **Conditional ERes2Net review with original token overlap** | **30.01% / 35.26%** | **24.83% / 24.51%** |

The two single-track rows discard all overlap warnings. They assign
characters even when several people speak. They are diagnostic controls
only. The following two rows overlay anonymous intervals where original
turns intersect. They can miss an overlap if a short utterance has no
spectral window. The final implementation instead checks the original
overlap decision on every aligned token, including such gaps.

### Reproduction and delivery

Keep the existing detector and union its speech intervals. Take 1.5 s
crops at a 0.75 s hop. For the final crop in a region require more than
0.75 s and circularly pad, clipping the returned timeline to actual audio.
Use a weighted symmetric cosine graph with the closest 1.2% per row
(minimum six including self), unnormalized Laplacian, largest eigengap
over 1–15 groups, and k-means. Reassign clusters of four or fewer windows
to the closest major centroid and merge centroids at cosine 0.8.
Join neighboring windows of the same identity and bisect overlaps across
different groups. The screen used SciPy sparse eigenvectors and seeded
scikit-learn k-means. Production uses NumPy dense symmetric decomposition
and deterministic farthest-first initialization. It bounds the interval
at audio length before computing crops. This adapts the upstream technique
to existing components. It does not replicate the complete upstream VAD
or its optional overlap model.

Unconditional replacement worsened final DER for four of six far clips,
1422 and 1447 in the ERes2Net interval screen. Reuse the prior criterion
for repeated independent speech. Only review an existing multi-group
result if at least one named group lacks two different turns with at
least 1.5 s of exclusive speech each. No review for WeSpeaker, fewer
than 40 or more than 4,096 total windows. At 4,096 the float32 affinity
matrix alone occupies 64 MiB. Never truncate the recording for clustering.
Reject single-group output, invalid embeddings or failed review. Store
the first assignment in the local CLI result when review succeeds. Keep
the original text, timestamps of aligned words, and all overlap warnings.
The two sets of IDs are local to each pass. The method may still absorb
a genuine infrequent participant. It has no independent reliability proof.

| Triggered recording | Groups | Final DER | cpCER | Incorrectly attributed matching characters |
| --- | ---: | ---: | ---: | ---: |
| M8004 | 2 → 3 | 70.19% → 25.81% | 124.09% → 33.42% | 174 → 3 |
| M8011 | 3 → 3 | 46.28% → 25.69% | 71.21% → 31.95% | 140 → 1 |
| RAMC 1434 | 6 → 2 | 22.61% → 15.92% | 31.20% → 17.77% | 519 → 142 |

Re-ran the seven CLI files including all six far recordings and 1434.
The other two phone recordings use the previous full outputs after
checking the new condition is false. M8011 has four reference speakers,
so the better grouping still misses one. The worst far file M8010 stays
at 62.16% DER. The disputed 1422 remains at 46.48%. Leave its original
reference unchanged. Correctly aligned but wrongly assigned characters
fell 317 → 7 on the far set and 3,418 → 3,041 on mobile under the cpCER
mapping. This alignment cannot prove key-point ownership.

Far missed time 134.16 → 134.32 s, confusion 60.66 → 0.91 s, false
alarm 4.13 s unchanged. Mobile missed time 461.39 → 426.37 s, confusion
704.38 → 635.44 s, false alarm 104.17 → 104.99 s. Assigned coverage
still limits DER. No recovery of simultaneous words. Raw CER stays
315/2,150 (14.65%) and 1,223/22,217 (5.50%). Keep the original 20%
and 10% final DER gates. Stop tuning per-recording cluster decisions.

### Cost and checks

Replayed the isolated review on the final Release worker, identical output
turns in 3.77 s (M8004, 95 windows), 5.77 s (M8011, 149) and 78.52 s
(1434, 2,091). Maximum RSS reported separately for the review harness
and its children was 502 and 128 MiB respectively. Neither measures the
full app. End-to-end 1434 took 323.83 s under competing load. Its MLX
peak was 4,173,551,908 bytes, excluding other processes. No 60 or 120
minute acceptance claim. An earlier build without the vector worker
retained first-pass text and labels. See [cancellation, audio and CLI/MCP
verification](../../04-testing/records/04-2026-12-20.md#2026-12-20-全场说话人归属复核).

Local evidence in `.cache/evaluation/whole-voices-20261220/` includes
`inspect_turns.py`, `prepare.py`, `emb.py`, `native.py`, `benchmark.py`,
`overlay.py`, `sim.py`, `results2.log`, `overlay3.log`, `product.py`,
`short.py`, `reconcile.py`, `checked.log`, and `cost.py`. Regenerate
temporary vectors with `emb.py camp-crops eres-crops camp-chunks eres-chunks`
in the isolated sherpa-onnx 1.13.8 environment. Only the development
harness used temporary vector files. The meeting worker uses anonymous
pipes, and task JSON contains no voice vectors.

## Joint mono meeting drafts (2026-12-20)

### Why test a joint model

The previous acoustic review left the text unchanged. On six frozen
AliMeeting single-channel excerpts, 216 of the 228 deletions fell within
reference units touched by simultaneous speech. The earlier two-track
MossFormer2 screen did not establish independent recovery of any of nine
entirely deleted units of three or more characters. One overlap-only
[string match needs review](24-final.md#two-stream-recovery-on-mono-meetings-2026-12-20).
[OpenMOSS MOSS-Transcribe-Diarize](https://github.com/OpenMOSS/MOSS-Transcribe-Diarize)
generates a sequence of timestamped utterances with anonymous identities,
including speech inside another person's turn. It needs no prior separation
or post-hoc assignment. Published benchmark numbers refer to different
inputs. All results below use the project's original development references,
with no edits, LLM cleanup or speaker hints. Repeated sessions and excerpts
are correlated. No acceptance data was opened.

### Same audio, different decoder

The control is the local Qwen3-ASR 1.7B 8-bit Chinese draft with 60 s
windows. Speaker scores use the latest Mac meeting paragraphs including
spectral review. For the new decoder use the [official BF16 snapshot](https://huggingface.co/OpenMOSS-Team/MOSS-Transcribe-Diarize/tree/10304d926740cf5a5cee05a268086e3265197910),
mlx-audio 0.6.12, MLX 0.32.5, the published Mandarin prompt, temperature
zero and no vocabulary. Feed 16 kHz mono PCM. Decode either the exact Qwen
windows independently or the complete excerpt in one generation. The
internal 30 s Whisper encoder blocks do not reset decoder context. No
reference path or text was in the inference manifest. Score the emitted
order after removing timestamp and identity fields only. A new window's
local S01 has no guaranteed connection to the previous S01.

| Six excerpts, 2,150 characters | CER | Deletions / insertions / substitutions | Deleted in overlap units | Whole units lost, length ≥3 | cpCER | DER |
|---|---:|---:|---:|---:|---:|---:|
| Qwen + acoustic review | 14.65% | 228 / 18 / 69 | 216 | 9/121 | 35.26% | 30.01% |
| MOSS, same 60 s windows | 12.74% | 114 / 53 / 107 | 106 | 4/121 | — | — |
| MOSS, complete excerpts | 12.23% | 116 / 51 / 96 | 107 | 4/121 | 9.86% | 10.09% |

| Excerpt | Qwen CER | Joint CER | Joint cpCER | Joint DER |
|---|---:|---:|---:|---:|
| M8004 | 14.51% | 18.13% | 10.62% | 5.69% |
| M8010 | 32.52% | 21.68% | 20.05% | 17.32% |
| M8018 | 10.42% | 8.14% | 8.14% | 12.58% |
| M8011 | 10.48% | 8.32% | 7.49% | 4.69% |
| M8019 | 12.80% | 9.60% | 6.80% | 17.40% |
| M8020 | 5.06% | 5.91% | 4.22% | 6.36% |

All speaker scores use one mapping per recording, including unattributed
output in cpCER and overlapping time with zero collar in DER. Joint output
has 212 per-speaker errors and 263 chronological errors. Different
serialization of simultaneous voices can affect this gap. The two metrics
also optimize different alignments, so the gap cannot be assigned entirely
to ordering. The original chronological score stands.

Only one of the nine previously lost units matched literally within the
output turns intersecting the reference interval expanded by one second
on both sides (M8010, “三环里可能够呛吧”). The reduction from nine to four
fully deleted units also includes partial matches, substitutions and changes
in alignment. Joint decoding still changed words about rent. The 18
Mandarin negative cues had 2 missed / 2 extra in the control and 1 / 0
in the joint draft. Literal cues cannot establish meaning.

Missed, extra and confused speaker seconds changed from
134.316 / 4.130 / 0.910 to 20.290 / 23.440 / 3.120 over 464.320 reference
speaker seconds. Among equal characters in the whole-file edit alignment,
unattributed characters fell from 201 to zero and wrong identities rose
from 7 to 8. Seven of the eight were in overlap units. The model can
confidently assign the wrong person. A paragraph is flagged if any other
identity overlaps it. The 81 marked paragraphs span 257.76 s in union,
including 45.93 of 46.79 annotated overlap seconds. This broad warning
does not identify the exact instant of interruption.

### Transfer checks

| Frozen inputs | Qwen CER | Joint CER | D / I / S before → after | Better / tied / worse |
|---|---:|---:|---|---|
| 11 ASCEND mixed, 6,361 characters | 10.82% | 10.61% | 225 / 146 / 317 → 186 / 174 / 315 | 8 / 0 / 3 |
| 6 SpeechIO videos, 5,057 characters | 2.29% | 2.67% | 21 / 12 / 83 → 30 / 15 / 90 | 1 / 2 / 3 |

Mixed English errors increased from 204 to 207 out of 839 words despite
9 fewer deletions. The worst mixed excerpt rose from 18.22% to 20.09%.
Of 46 Mandarin negation cues, 2 vs 3 were unmatched. Both missed zero
of seven English negative cues and emitted one extra. No whole units of
three or more characters disappeared in either group. Both pipelines
remain above the 10% mixed target. Keep existing mixed and video defaults.

On the same 21 independent one-minute RAMC windows as the earlier phone
test (minutes 0, 5, …, 30 per recording), compare local speaker labels
within each window only. DER changed from 25.12% to 6.00% on 1422,
17.77% to 7.89% on 1434 and 22.41% to 13.98% on 1447. Pooled DER went
from 21.83% to 9.09%, with 19 better and two worse windows. False alarms
rose from 19.857 to 59.149 speaker seconds. No words were scored against
artificially clipped reference turns.

### Reproduction and scope

The [standalone adapter](../../../src/adapters/recognition/qwen/moss_meeting.py) pins all 13 input
files, uses a local data-only directory and checks the entire generated
sequence before publishing a desktop-readable JSON. The 2,048-token
excerpt screen and 5,120-token delivery runs produced identical raw
strings for all six far-field inputs. Caps were never reached. The
independent 60 s, whole far-field, mixed, phone-window and video replays
took 38.13, 39.19, 85.97, 100.64 and 126.14 s of generation respectively.
Peak MLX allocations were 2.48, 2.52, 2.69, 2.48 and 2.77 GiB. These
exclude process launch and weight checks, are single runs under variable
load and do not measure total RSS. The product script limits single-pass
input to five minutes to bound local resources and avoid silently joining
window-local identities. No change to streaming, shared tasks or defaults.

Local runs are under `.cache/evaluation/mono-joint-20261220/`. Use
`joint_inputs.py` to verify the frozen cases, `run.py ali:whole ali:fixed`
and `cross.py ascend:whole ramc:phone speechio:whole` with networking
disabled, then `joint_score.py ali ascend speechio`, `details.py` and
`phones.py` in the evaluation environment. Original output, tokens, audio
and weight digests, timings and peak allocations remain beside the logs.

### Full mobile conversations and cross-window identities

Research-only control on the same three 31–32 minute RAMC files. Use
21 contiguous, nonoverlapping windows of at most 300 s, including all
three tails, and a 5,120-token cap. No truncation or reference prompts.
The naive diagnostic reuses S01, S02 etc. at every restart. The second
diagnostic takes 1.5 s nonoverlapping crops from isolated speech, using
two to eight regularly spaced crops per local identity. Compute normalized
ERes2Net vectors via the existing local worker and average them per
identity. Apply average-linkage cosine clustering at the
[3D-Speaker AHC default of 0.4](https://github.com/modelscope/3D-Speaker/blob/065629c313eaf1a01c65c640c46d77e61e9607b4/speakerlab/process/cluster.py).
Forbid linking different identities within the same window. Groups without
sufficient support stay separate. No imposed speaker count. Verify that
only labels change between the two diagnostics. Score against the original
full recording with a single permutation.

| Recording | Qwen CER → joint CER | Qwen DER | Reused numbers DER | Linked DER | Qwen cpCER → linked cpCER |
|---|---:|---:|---:|---:|---:|
| 1422 | 4.09% → 4.41% | 46.48% | 28.60% | 43.34% | 43.71% → 42.96% |
| 1434 | 6.13% → 6.14% | 15.92% | 40.38% | 10.16% | 17.77% → 7.14% |
| 1447 | 6.31% → 6.41% | 10.12% | 42.29% | 13.27% | 11.59% → 8.35% |
| All | 5.50% → 5.65% | 24.83% | 36.84% | 22.85% | 24.51% → 19.49% |

D / I / S changed from 302 / 358 / 563 to 256 / 442 / 557. Eight
of 1,439 units of length ≥3 disappeared versus nine with Qwen. Missed
Mandarin negative cues rose from 5 to 8 of 490, extra cues fell from
14 to 10. With the broader SpeechIO numeral-character screen, deletions
plus substitutions went from 9 to 4 of 84 on far speech, remained zero
of 81 on mixed speech, rose from 5 to 8 of 179 on video, and stayed
10 of 576 on mobile. This includes uses of 一 within words and cannot
verify amounts or dates.

Compared with Qwen, linked missed speech fell from 426.37 to 73.04 s
while false alarms rose from 104.99 to 336.14 s. Wrong identities on
aligned equal characters fell from 3,041 to 2,991. In 1422 the best
reference permutation reverses for 15–25 minutes, consistent with the
[unresolved discrepancy](19-dictation.md#unresolved-identity-discrepancy). Even allowing
an independent permutation per five minutes gives 51.72% DER within
minutes 10–15. Keep that recording and its labels intact. The pooled
per-window diagnostic of 12.20% cannot stand in for the 22.85% whole-file
result. Full generation took 564.28 s total with 2.82 GiB peak MLX
allocation and another 12.86 s for linking. See `long.py`, `links.py`,
`full.py`, `full.log`, `diagnostic.log` and `final_markers.log` in the
same local directory. All three transcripts have higher CER than Qwen.
Leave long-file delivery unchanged. Do not tune linkage to individual IDs.

### Desktop playback

A start/end event sweep counts distinct labelled voices among flagged
paragraphs. End events precede starts at ties. Add 1.5 s context on
both sides of each simultaneous interval and merge overlapping clips.
This gives 26 optional playback links spanning 153.30 s vs 257.76 s of
flagged paragraph union. Of 50 reference overlap events, 47 intersect
a raw predicted overlap, 50 intersect a padded clip. Four of the 26
clips touch no reference overlap. The unpadded intervals cover 35.78 s
of the 46.79 s annotated, with 42.49 s predicted. The desktop reader
matched the independent interval computation on all six files. This
is playback navigation, with no change to text, identity or scoring.

## Fact disagreements and local audio (2026-12-20)

### Does another acoustic pass resolve a disagreement?

Keep the 53-input development roster frozen. Use the existing 1.7B
Qwen3-ASR 8-bit raw drafts, 60 s windows, auto language for Earnings-21
and a Chinese hint for Mandarin and mixed speech. No rewriting or manual
reference corrections. Apply the previous two-sided comparison to Qwen
windows vs independent Whisper Turbo q8 paragraphs (three earnings calls,
11 ASCEND, six English read, six SpeechIO) and separately vs OpenMOSS
(6 single-channel AliMeeting, 11 ASCEND, six SpeechIO, three RAMC).
Use the archived 300 s blocks for the three full phone conversations.
The joint comparisons are research controls only. Check the media hashes,
original run manifests and development references before reuse.

16 Whisper and 20 joint-model disagreements correspond to 34 distinct
recording/time ranges. Do not pool the two comparisons as independent
recordings. Project the disputed primary tokens and a neighbouring token
on either side to the 80 ms Qwen forced alignment. Use a separate,
network-denied MLX pass on the same audio with two or five extra seconds
on both sides. The 36 generations per condition took 14.15 and 23.81 s
respectively, excluding setup and alignment. No reference text supplied
to either pass. For diagnosis alone, replace the differing span between
two exact, locally unique two-token anchors on either side if they occur
in order and enclose at most 16 tokens. The unchanged original remains
the delivered draft. Score the complete files in original order.

| Secondary source and development group | Original errors | ±2 s | ±5 s | Both must agree exactly |
|---|---:|---:|---:|---:|
| Whisper, 3 calls, 10,637 words | 907 | 906 | 906 | 907 |
| Whisper, 11 mixed, 6,361 characters | 688 | 678 | 688 | 688 |
| MOSS, 11 mixed, same audio | 688 | 677 | 688 | 688 |
| MOSS, 6 far excerpts, 2,150 characters | 315 | 314 | 314 | 314 |
| MOSS, 3 mobile calls, 22,217 characters | 1,223 | 1,224 | 1,224 | 1,223 |

Both comparisons left video errors at 116/5,057. English reading
remained at 15/333. Only 4 of the 16 Whisper alerts changed with two
seconds of context and only 2 changed with five seconds. The 10-character
mixed gain came from one instance of “when I was in”. In 4367318 both
recovered “million” after 1.7 across the 720 s cut, but the currency
symbol differed. In 4384683 the short pass still produced affirmative
“it's expected” where the reference has “it isn't expected”. With more
context the output was “we're not expected”, recovering the negative
but changing the subject. In ASCEND the two passes disagreed on
“needed” vs “needn't”. One RAMC insertion worsened the score for both
conditions. No reliable automatic replacement policy follows. Stop
tuning clip lengths. Do not use decoder agreement to adjudicate facts.

### Changes to the optional review

Keep comparing the two original drafts only. Recognize explicit currency
names and codes, Chinese month/day pairs, weekdays, times of day and
some relative dates. Preserve number-group boundaries in excerpts when
compacting Chinese text would display identical strings. Keep existing
number, negation and language tags. Old windows reproduced all 36 prior
alerts, with one display-only change. Two additional time expressions
appeared only in the MOSS comparison. In RAMC 1447 the supplied text
supports 今天 near 636 s and contains 像我去 near 224 s where one draft
has 下午. Both remain pending listening. This check does not establish
alert precision, absolute recall, terminology coverage or the 99% fact gate.

If aligned tokens reconstruct the draft, store a short absolute audio
range with the alert, including neighbouring words and two seconds of
context on each side. Require intersection with the owner, at most
20 seconds and recording bounds. Unsupported spans retain paragraph
playback. Optionally read a zero-based fact index via MCP or the exporter.
The two prior aligned task drafts had six alerts spanning 45.20 s of
paragraph playback vs 34.48 s of clips summed per click. A short paragraph
can gain context. Keep paragraph timestamps, speaker attribution and
subtitles intact. See [delivery checks](../../04-testing/records/04-2026-12-20.md#2026-12-20-事实分歧原音定位).

Local evidence under `.cache/evaluation/mono-facts-20261220/` includes
`pairs_facts.py`, `baseline_facts.py`, `prepare_checks.py`, `probe.py`,
`timed.json`, `gain.py`, `gain.log`, `before.log`, `after.log`,
`reviewed.log`, `read.log` and `identity.log`. No additional models,
datasets or default task settings are required for this change.
