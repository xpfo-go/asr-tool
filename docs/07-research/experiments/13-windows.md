# 原稿、模型尺寸、分窗和整句遗漏

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Raw ASR and window selection (2026-12-18)

This supersedes the paused download above. The resumed MLX 0.6B 8-bit
weights matched the SHA-256 above. The initial paired 20 s probe
(`qwen3-asr-mlx-quant-20261218/comparison.json`) gave 84 vs 61 character
errors out of 387 and 23 vs 16 English errors out of 65 on spk12-ses1
(4-bit vs 8-bit). The R8007 single-voice excerpt scored 0 vs 0 out of 51,
and the three-voice excerpt 66 vs 63 out of 105. Only 8-bit advanced.
This small screen does not isolate a universal effect of quantization.

All runs below used local models, network denial, no speaker assignment and
no prose editing. Labels are relative to `.cache/evaluation/`. For ASCEND,
each cell is **mixed character errors / English word errors**. Denominators
are 6361 / 839 for 11 development recordings and 9620 / 945 for seven
reserved recordings. The latter have historical baselines and are not a
fresh blind test. Use the same audio and annotation checksums across rows.

| Decoder | Dev | Reserved | Run labels, dev then reserved |
| --- | ---: | ---: | --- |
| Whisper Turbo Metal | 1524 / 357 | 1428 / 311 | quality-full-whisper, quality-held-whisper-rescored |
| FireRed AED int8 | 868 / 415 | 1039 / 426 | quality-full-firered-aed, quality-verify-firered |
| FireRed with two English votes | 820 / 280 | 990 / 304 | quality-vote-frozen, quality-held-vote |
| Qwen 20 s | 927 / 245 | 1037 / 239 | quality-q8-fixed, quality-held-q8 |
| Qwen 20 s with quiet cuts | 951 / 259 | — | quality-q8-pauses |
| Qwen 60 s | 768 / 226 | 859 / 221 | quality-q8-60, quality-held-q8-60 and quality-final-held |

The complete Whisper reserved baseline reuses `macos-ascend-metal-default`.
The local `rescore-legacy.py` checked case, audio, manifest, output and log
hashes, verified original character counts, then computed English counts
from the original transcript using `metrics.english_word_counts`. Exclude
partial runs interrupted by memory pressure. Avoid concurrent inference.
The vote experiment used `offline_consensus.py` (SHA-256
`ba75467dd6d0406d9658b2dff029a29b328bcef08a16760a43cac152bee502ea`)
with 20 s Qwen, FireRed and Whisper. It aligns letters across the recording,
so repeated phrases may be matched across different times. It loses to the
single 60 s model in aggregate and remains evaluation-only.

Changing Qwen from 20 to 60 s reduced CER on eight dev recordings, tied on
one and regressed on two. On reserved audio all seven improved, with
deletions 391 → 266, substitutions 458 → 390 and insertions 188 → 203.
English improved on six but spk17-ses1 added four word errors, reaching
60% English WER and 20.59% mixed CER. This recording had 70 character
errors vs 51 for FireRed. No per-recording oracle switching. The extracted
adapter reproduced all seven window lists in 54.67 s total process time
for 1934.92 s of audio. The standalone txt and JSON text matched the
spk12-ses1 development run. Reusing the txt path was rejected. These
are ASR process measurements, not end-to-end file delivery times.

### Far-field omissions

On R8007_M8010_MS803 the 20 s run (`quality-q8-far-retry`) hit the 640
token limit at 360–380 s and recovered by restarting with 360–370 s.
The 94 windows covered 29,701,151 samples. The 60 s run
(`quality-final-far`) covered the same audio in 31 windows without retries.
20 vs 60 s CER was 7211 vs 7233 errors over 14697 characters. The latter
took 57.15 s for 1856.32 s of input. The older 54.31% attributed pipeline
used different processing and is not a controlled comparison.

Run `python tests/evaluation/overlap_errors.py .cache/evaluation/quality-final-far .cache/evaluation/cases`.
Align the complete transcript once. Group reference characters by the
fraction of their **utterance** covered by the union of other speakers'
intervals. This describes association, not character timing or causality.
Overlap totaled 1046.74 s. Insertions lack a reference position and are
reported separately (151 and 177).

| Other voices in utterance | Characters | 20 s deletions | 60 s deletions | 60 s substitutions |
| --- | ---: | ---: | ---: | ---: |
| None | 144 | 6 | 6 | 3 |
| Less than half | 2807 | 323 | 411 | 137 |
| At least half | 11746 | 5745 | 5661 | 838 |

### Live timing audit

Re-scored the original paced spk12-ses1 event streams after verifying the
reference and JSONL hashes. The 0.8 s probe binary is identified by its
SHA-256 above, despite its hard-coded 1.6 s JSONL header. With 0.8 vs
1.6 s trailing silence, 8 vs 7 of ten annotated starts showed a text
change within 1 s (P95 1.116 vs 1.996 s). P95 from the annotated clip
end until every overlapping final arrived was 4.448 vs 10.940 s. The
endpoint-to-final clock alone showed only 2.108 vs 2.097 s. Both missed
the 2 s target on all ten clips. Shortening silence alone increased final
errors from 87 to 118 out of 387. Keep native defaults. A change does not
prove semantic relevance, and clip boundaries are not microphone timings.

### Reading controls

FLEURS Mandarin development (18 replays, 5003 s) used the original
reference hashes after restoring the validation shard. Whisper
(`fleurs-turbo-dev`) had 1193 character errors, FireRed
(`fleurs-firered-aed-gap-dev`) 1312, and Qwen 8-bit at 20 and 60 s
(`quality-q8-mandarin`, `quality-final-mandarin`) 1186 and 1147 out of
14729. The 60 s result was 7.79%, worst 12.51%. Number spellings such as
十八 and 18 count as different under the frozen metric. Actual errors also
included 罗姆人 transcribed as 罗马人 in the 20 s output. No factual
equivalence is inferred from CER. The 3% target remains open.

CoVoST 2 English validation replays (six groups of five clips, 210.48 s,
CC BY-NC 4.0) reproduced the original WAV and reference files. Chronological
WER was 24/333 for Whisper and Qwen 20 s, 22/333 for Qwen 60 s
(`quality-english-whisper`, `quality-q8-english`, `quality-final-english`).
Two fewer errors on read speech do not establish a meeting advantage.

### Paced Qwen prefix experiment

A preliminary offline re-decode of the 0.8 s endpoint slices gave 70/387
errors on spk12-ses1 with Qwen. Combining measured serial inference with
historical endpoint times projected 9/10 clips finalized within 2 s.
The corresponding 1.6 s slices gave 104/387 and 3/10. These are queue
simulations (`probe-q8-review.jsonl`), not simultaneous live measurements.

We then measured actual paced prefix inference, starting the clock after
loading the model and file. `mlx_live_probe.py` (SHA-256
`5bacddd4ddd3341ffd2326748e07d7f16d3ddbf73618ce63bf0abba6c49ea63b`)
uses 80 ms frames, a 0.002 RMS threshold, 640 ms trailing quiet, a 10 s
cap and repeated decoding of only the prefix received. No second review
or speaker inference. Logs and scores are in `quality-live-prefix`.
See [replay instructions](../../04-testing/benchmark/01-offline.md#实时原稿前缀实验).

| Dev sample | Final errors | First change P95 | Clip end to final P95 | Two-character prefix within 1 s | Internal cuts |
| --- | ---: | ---: | ---: | ---: | ---: |
| spk12-ses1 | 74/387 | 0.621 s | 0.982 s | 4/10 | 0 |
| spk7-ses2 | 41/354 | 0.618 s | 0.961 s | 1/7 | 2 |
| spk7-ses3 | 48/214 | 0.624 s | 0.898 s | 2/7 | 3 |

Final CER was 163/955 vs 224/955 in the historical native runs. This
changes both decoder and segmentation. English errors were 43/144. All
24 clips showed a change within one second, but examples included 嗯
and an incorrect “el box” for “it works”. Only 7/24 passed a simple
two-character screen in time. This post-hoc check is neither a semantic
judgement nor a product threshold. Five cuts occurred inside annotated
clips. Synthetic pauses simplify endpointing. Test natural continuous
speech and content stability before considering any live integration.

## Model size, language retention and numeric checks (2026-12-18)

These are additional ASR-only screens. All decoders ran locally under
network denial. The 1.7B model is mlx-community/Qwen3-ASR-1.7B-8bit
(ModelScope, SHA-256 `bf304b009cc7eca79283056f787b44c952d24ac22cec787b39732bba3c23c13c`).
All ten files matched the repository file manifest. The model path is
`qwen3-asr-mlx-17/q8` relative to the evaluation cache.
Use `--candidate qwen3-mlx-1.7b-8bit` for the larger model with the
[same runner and case selection](../../04-testing/benchmark/01-offline.md#复现-mlx-对照).

### Moving the cut versus increasing model size

- 0.6B quiet cuts in the last four seconds of a nominal 60 s window
  (`quality-pause60-mandarin`) reduced Mandarin character errors from
  1147 to 1090 out of 14729 (7.40%). Nine groups improved, four tied,
  five regressed. The worst rose from 12.51% to 12.91%. On ASCEND
  (`quality-pause60-mixed`) this saved one character error (767 vs 768)
  but added five English word errors (231 vs 226). No default change.
- With fixed 60 s windows on CoVoST English, 1.7B
  (`quality-large-english`) reduced WER to 15/333 (4.50%) from 22/333.
  The same change on mixed dev speech (`quality-large-mixed`) increased
  CER to 1186/6361 (18.64%) and English word errors to 312/839.
  spk12-ses3 at 0–60 s produced fluent English in place of mixed speech.
  spk7-ses2 omitted Chinese and ended by repeating an English sentence.
  A language tag alone is inconclusive, as several English-tagged
  windows retained extensive Chinese.

### Offline bilingual guard

After seeing those dev failures, freeze this research rule before running
reserved audio. Compare the same audio interval under the two models.
When the larger model emits no Han characters or no Latin words and the
smaller has at least 12 Han characters and three Latin runs, take the
entire smaller window. No transcript blending or access to reference text
during selection. The threshold is a heuristic and cannot detect partial
translation. A long monolingual passage could also be incorrectly replaced.
The script refuses mismatched window boundaries.

```bash
d=.cache/evaluation
python tests/evaluation/mixed_guard.py "$d/quality-large-mixed" "$d/quality-q8-60" "$d/cases"
```

Script SHA-256 `d7893b4bff08eb45d1fffce85a0f4327372e6a5b9d5378eca6fab10ab236c178`.
The two failure windows switched, giving 712/6361 character errors and
210/839 English errors. Compared with 0.6B, seven recordings improved
in CER, one tied and three regressed. This is post-hoc development
evidence. The experiment requires both transcripts and is not enabled
in the standalone adapter.

Reserved data (`quality-large-held`, `quality-final-held`): the same rule
changed only the first 60 s of spk17-ses4. The unguarded larger model
gave 968/9620 character errors and 267/945 English errors. With the guard
these fell to 781/9620 (8.12%) and 212/945 (22.43%). Compared with 0.6B
alone, five recordings improved and two regressed in CER. English errors
increased on spk17-ses2 and spk3-ses2. The seven recordings had historical
scores and do not constitute fresh product acceptance.

The SHA above identifies the initial experiment. After moving the decision
function into `adapters/asr/mixed_qwen.py`, both score files matched the
frozen originals byte for byte. A selective pass checks only windows
missing either writing system. Replaying saved model outputs gave identical
text for all 18 cases with just five windows checked (three replaced).
It uses separate processes for primary and backup inference to avoid
holding both models in memory. Replacement decisions retain both outputs
and the primary window's approximate time range for review.

### Language hint and missing tags

With `--mlx-language Chinese` on the 1.7B model (`quality-large-zh`),
dev errors fell to 688/6361 characters (10.82%) and 204/839 English words
(24.31%). Relative to automatic 0.6B, CER improved on eight, tied on one
and worsened on two recordings. Relative to automatic 1.7B, spk12-ses3
dropped from 398 to 97 character errors and spk7-ses2 from 223 to 36.
The original Chinese and English were both present in the two problematic
windows. A primary language hint does not guarantee verbatim transcription.

The first 1.7B Mandarin run stopped on group 09. Direct reproduction
showed valid Chinese text (111 generated tokens) with language metadata
`[None]` on 240–278.30 s. This also occurs on silent tails. The adapter
now records an empty language list without discarding speech, while
rejecting invalid control tags and malformed metadata. Keep the incomplete
run separate from the full rerun.

### Listening audit of numeric discrepancies

On the original 0.6B fixed 60 s Mandarin output, 121 reference integers
gave 23 digit matches, 63 matching spoken forms, three review flags and
32 unresolved contexts. The latter include dates and percentages with
different neighboring spellings. A matching value alone cannot prove the
entire assertion was preserved. Retain raw CER, references and original
transcripts unchanged. The three flagged passages were checked against
the recording, not only the written prompt:

| FLEURS development replay | Clip (s) | Finding |
| --- | --- | --- |
| 07 | 111.48–123.00 | The reader adds 的 before 一百. The 100 m and 200 m values are present. |
| 11 | 76.22–89.48 | At about 85 s, the reader says 四千二百九十二. The 4292 transcript matches speech despite reference 4892. Two other readers (12 and 16) say 4892. |
| 12 | 109.74–137.46 | The reader says 一九七八年. The candidate splits the year with a full stop, a readability problem. |

These observations are a developer listening check, not independent
human adjudication. Never replace a recorded number with a more plausible
fact. The benchmark records the unmodified mismatch.

The completed 1.7B automatic fixed-window rerun
(`quality-large-mandarin-v2`) reproduced all nine prior window lists
and finished all 18 groups, including the unlabeled final window of
group 09. It scored 1094/14729 (7.43%) in 262.28 s total process time
versus 1147/14729 in 131.51 s for 0.6B fixed, and 1090/14729 in
133.21 s for 0.6B quiet cuts. Single runs, no speed guarantee.

The 1.7B numeric screen produced 33 digit matches, 53 equivalent spoken
forms, 31 unresolved and four review flags. On group 12 at 81.78–93.34 s,
the audio contains an extra 又 before 六英里, matching the larger model.
In contrast, 1978 at the 120 s cut became 一九七。1988年 across two
windows. Playback confirms 一九七八年. Changing a number at a boundary
is a factual error even if the remaining sentence is fluent.

For the same 1.7B model and group 12 only (`quality-large-pause12`),
moving the cut from 120 to 118.50 s with the existing quiet-cut policy
gave “例如，1978年签署戴维营协议” and 56 instead of 65 errors out of
976 characters. This targeted replay was prompted by a known failure.
It cannot establish a full-set improvement.

### Reserved mixed speech and adapter checks

`quality-large-zh-held` (1.7B, Chinese hint, 60 s fixed windows) yielded
724/9620 (7.53%) and 202/945 English errors (21.38%). All seven English
counts were equal or lower than automatic 0.6B. CER was lower on five
and higher on two. The worst CER was 14.97% on spk17-ses2. The worst
English WER was 44.44% on spk17-ses1. Total process time was 108.77 s
for 1934.92 s of audio vs 54.67 s for automatic 0.6B. This comparison
changes both model size and language hint. The seven cases are a
regression set now, not a basis for additional per-sample tuning.

The selective dual decoder was run directly from WAV with the macOS
network sandbox on spk12-ses3, spk7-ses2 and spk17-ses4. All three
`guard-*.json` files matched the original recording hash, the saved
pair's window lists, decision logs and combined text. The adapter refused
an existing output path. Test discovery passed 109 Python tests. The
single 1.7B model with a Chinese hint is preferred on the current two
mixed groups because it outperformed selective review on both measures.

### Paired controls on the 11 mixed development recordings

| Model | Primary language | Cut | Character errors / 6361 | English errors / 839 |
| --- | --- | --- | ---: | ---: |
| 0.6B | auto | fixed | 768 | 226 |
| 0.6B | Chinese | fixed | 767 | 227 |
| 1.7B | auto | fixed | 1186 | 312 |
| 1.7B | Chinese | fixed | 688 | 204 |
| 1.7B | Chinese | quiet | 729 | 214 |

The additional runs were `quality-small-zh` and `quality-large-zh-pauses`.
The hint alone provided negligible benefit on 0.6B. With the same Chinese
hint, moving to 1.7B saved 79 character errors and 23 English word errors.
Quiet cuts with this hint added 41 character errors and 10 English word
errors relative to fixed 60 s windows. Do not generalize the targeted
year correction to mixed speech.

## Live preview stability and recovery (2026-12-18)

Run the same three paced development replays as the initial prefix screen.
All use 0.6B 8-bit, 80 ms frames, 640 ms trailing quiet and 10 s maximum
segments. One pass per condition, no speakers or editing. Recordings have
synthetic pauses. The 24 units include fillers and uncertain reference
text. Prefix matching is a lexical diagnostic, not semantic acceptance.
`score_prefix.py` recomputed all fields from the original JSONL streams.

| Label | First decode | Language | CER errors / 955 | English errors / 144 | Early matches / 24 | Stable by 1 s / 24 | Withdrawn suffix characters | Worst recording first change P95 |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| quality-live-prefix | 480 ms | auto | 163 | 43 | 7 | 5 | 994 | 0.624 s |
| live-zh-6-recovery | 480 ms | Chinese | 177 | 49 | 7 | 6 | 725 | 0.619 s |
| live-auto-10 | 800 ms | auto | 163 | 43 | 12 | 9 | 1008 | 1.463 s |
| live-zh-10 | 800 ms | Chinese | 177 | 49 | 12 | 11 | 815 | 1.450 s |

All four conditions above use subsequent updates every 480 ms while speech
is detected. The 800 ms option sometimes waited through a quiet frame,
missing the 1 s target. Forcing Chinese translated English provisionals
into Chinese and then switched back. Keeping the English words matters
even when the last update corrects them. Do not transfer the offline
Chinese hint to short real-time prefixes without separate evidence.

The original `live-zh-6` failed at spk7-ses2, 21.60–24.96 s. Generation
reached its 107-token cap before a complete hypothesis was available.
The recovery rerun hit the same cap, skipped that provisional without
publishing truncated text, and identified the skipped range in the end
record. The next preview at audio time 25.44 s used the complete prefix,
and a unique English final followed at the 27.04 s endpoint. Final
decode failures still abort the replay. No audio gap was forgiven.

### Display simulation on original 480 ms automatic events

Measure withdrawn suffix length after normalizing and removing whitespace.
A changed earlier word can require redrawing the entire remaining suffix.
Compare the first stable appearance of each final character (including all
preceding characters) against the unfiltered display. All policies bypass
endpoints and finals. No decoder or user interface is running during
this simulation.

| Display policy | Withdrawn characters | Final characters delayed by over 1 s | Largest added stability delay |
| --- | ---: | ---: | ---: |
| Original | 994 | 0 | 0 |
| Consecutive agreement | 388 | 147 | 2.186 s |
| Defer large edits for one update | 741 | 40 | 2.186 s |
| Defer large edits with 550 ms timer | 785 | 0 | 0.550 s |

The last result assumes an independent, punctual display timer. The
simulation is useful for ruling out the uncapped policies. It does not
establish actual rendering latency. Verify ordinary growth, timer release,
superseding previews and immediate final delivery separately in an app.

### Faster second update and endpoint model

The paired 0.6B automatic run `live-auto-6-4` used a 480 ms initial
prefix and attempted its second preview after a further 320 ms, then
every 480 ms. The three first-change P95s were 0.628/0.624/0.625 s.
It retained 163/955 character errors and 43/144 English errors. Early
matches increased from 7 to 12, stable matches from 5 to 9. Withdrawn
characters rose from 994 to 1033. Applying the simulated bounded
display rule reduced the latter to 754, with no change to the finals.

For 29 verified endpoint slices on the same three recordings,
`endpoint-large-auto.jsonl` gave 149 character errors, 45 English word
errors and 0.664 s P95 inference time with 1.7B. Specifying Chinese at
endpoints (`endpoint-large-Chinese.jsonl`) gave 120 and 32 errors,
0.647 s P95 compute and 0.662 s maximum. Timing excludes the waits
for audio and endpoints. The files were checked against the original
events, source audio and references with `score_endpoints.py`.

The full paced 1.7B pass (`live-large-auto-zh`) uses automatic language
for previews and a Chinese hint at endpoints. It reproduces the same
29 final texts and boundaries. The 120/955 CER (12.57%) and 32/144
English WER (22.22%) improve on the 0.6B automatic baseline. All
24 reference clips showed a change within one second, 12 matched the
initial two characters and 9 remained matched through finalization.
Worst per-recording first change P95 was 0.966 s, clip-end to final
1.797 s and input lag 1.157 s. One endpoint at 20.24 s in spk7-ses2
arrived 2.056 s behind the audio clock. The 1302 withdrawn characters
indicate that the preview is still unstable.

With `--max-preview-lag-ms 160` (`live-large-lag160`), the same 1.7B
pipeline skipped 1/5/5 stale previews, still decoding all audio into 29
finals. The texts and start/end ranges exactly matched both the preceding
paced run and the independent endpoint probe. Worst per-recording P95
fell from 1.157 to 0.691 s for input lag, 0.966 to 0.739 s for first
change and 1.797 to 1.254 s for clip-end to final. The endpoint at
20.24 s now lagged by 1.298 s. Stable matches stayed at 9/24. Withdrawn
characters were 1267, higher than the 0.6B baseline. Actual latency
depends on load and the input signal. The experiment is not a two-hour
microphone test. Keep it separate from the released streaming engine.

## Continuous meeting endpoints (2026-12-18)

Three unspliced starts of AliMeeting development recordings R8001,
R8007 and R8009 (82.040, 62.505 and 61.040 seconds) contain 67 annotated
utterances and 1062 normalized characters. No reference boundaries
were used inside the excerpts. These are single paced runs on the same
inputs, not independent acceptance data. The original logs predate the
PCM fingerprint field. Use --legacy for those logs only. Both strategies
use the preceding 1.7B lag-160 configuration.

| Directory | Pause / cap | Errors | Deletions | Correct by end + 2 s | Worst recording end-to-final P95 | Stale previews skipped |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| live-natural-base | fixed RMS .002, 640 ms / 10 s | 216 | 166 | 530 | 10.089 s | 38 |
| live-natural-adapt | adaptive RMS, 320 ms / 6 s | 219 | 164 | 760 | 6.194 s | 7 |

A correct character must match in a full-transcript alignment and
belong to a final intersecting its reference utterance. Insertions
still count in CER. Simultaneous utterances, repeated words and missing
word timestamps limit interpretation. At the deadline, 833 and 828
matches respectively were already stable in hindsight. An online
decision cannot know that. Simulated commitments after two matching
revisions withholding 0 or 2 trailing characters, or three revisions
withholding 2 or 4, conflicted with 9/7/6/5 baseline finals and
13/9/4/3 adaptive finals. Reject irreversible prefix commitments.

Endpoint-only screen (natural-screen.jsonl), varying one parameter
per adjacent row. The last column assumes zero compute time for
these exact decodes. It is not measured delivery.

| Cap | Pause | Adaptive | Errors R8001 / R8007 / R8009 | Total errors | Deletions | Zero-compute matches |
| ---: | ---: | --- | --- | ---: | ---: | ---: |
| 10 | 640 | no | 65 / 128 / 23 | 216 | 166 | 611 |
| 6 | 640 | no | 72 / 132 / 39 | 243 | 170 | 641 |
| 6 | 320 | no | 61 / 131 / 28 | 220 | 162 | 758 |
| 6 | 320 | yes | 61 / 130 / 28 | 219 | 164 | 763 |
| 4 | 320 | yes | 64 / 137 / 37 | 238 | 183 | 828 |
| 2 | 320 | yes | 90 / 134 / 44 | 268 | 183 | 821 |

Reducing the pause at the six-second cap recovered 23 errors and
117 timely matches. The adaptive threshold alone had little aggregate
effect here. The two-second cap lost both accuracy and timely matches
against four seconds.

A second endpoint screen (natural-soft.jsonl) allowed a 160 ms
low-energy gap after two seconds, then 80 ms in the final second
before the cap. No lookahead. Adaptive RMS and the initial 320 ms
gap are unchanged.

| Cap | Errors R8001 / R8007 / R8009 | Total errors | Deletions | Zero-compute matches |
| ---: | --- | ---: | ---: | ---: |
| 4 | 70 / 145 / 35 | 250 | 180 | 813 |
| 6 | 60 / 126 / 32 | 218 | 172 | 834 |
| 10 | 58 / 129 / 34 | 221 | 176 | 819 |

At six seconds the net eight extra deletions hide 23 newly deleted
and 15 recovered reference positions under full-text alignment.
R8009 accounts for nine net extra deletions. The salary and percentage
survive, but the follow-up confirmation around 29–30 s disappears.
In R8007 both variants omit the rent objection near 56–62 s.
These are transcript checks against annotations, not human verification
of the recording or of all key facts.

Paced follow-up (live-natural-soft6). Final text and intervals exactly
matched the endpoint screen on all three recordings, as they did for
base and adapt. The new logs bind input PCM and probe SHA-256. There
were 70 finals, three stale previews and no incomplete prefixes.

| Recording | By end + 2 s | End-to-final P95 | First change P95 | No change during utterance |
| --- | ---: | ---: | ---: | ---: |
| R8001 | 328/386 | 4.505 s | 1.316 s | 2/14 |
| R8007 | 209/369 | 4.538 s | 1.345 s | 3/31 |
| R8009 | 279/307 | 3.710 s | 0.797 s | 4/22 |

Delivery improved to 816/1062. Withdrawn characters fell from 533 to
356 vs adapt. First-change P95 excludes missing events and may reflect
a different voice. Nine missed onsets and the deletion regression argue
against changing the default. Investigate retaining acoustic context
across boundaries. Shorter forced cuts alone did not solve this.

## Whole meeting omissions by overlap (2026-12-18)

Use the 0.6B 8-bit model in auto language mode with 60-second windows.
No network, cleanup or speakers. R8001 and R8009 are in
`quality-far-two-more`. R8007 comes from the earlier
`quality-final-far` run with the same settings but different adapter,
entry point and scoring source hashes. It is descriptive context only.
For all three, the updated diagnostic checks each window against the
previous sample cursor, original WAV length and token budget.
Failed attempts are discarded before retrying a smaller window.

| Recording | Errors / characters | CER | Samples / windows | Shortened retries | Deletions in majority overlap / all deletions | Fully deleted units ≥6 characters / eligible |
| --- | --- | ---: | --- | ---: | --- | --- |
| R8001 | 4779 / 10715 | 44.60% | 25181600 / 28 | 2 | 2744 / 3939 | 67 / 302 |
| R8007 | 7233 / 14697 | 49.21% | 29701151 / 31 | 0 | 5661 / 6078 | 153 / 580 |
| R8009 | 909 / 8362 | 10.87% | 26474512 / 29 | 1 | 303 / 556 | 10 / 441 |

For R8001, the window at 300 s exhausted 60 and 30 s budgets
before succeeding with 15 s. The one at 1155 s succeeded with 30 s.
R8009 recovered at 180 s with 15 s. No gaps or duplicate samples.
The two processes took 74.44 and 65.14 seconds respectively.

Count a fully deleted unit only when **every** normalized character
is a deletion in the full-transcript alignment. Among utterances of
at least six characters, 220/711 with majority overlap, 10/373 with
partial overlap and 0/239 with no overlap were fully deleted. This
does not establish semantic loss, identify the speaker or localize
individual words. Repetition and simultaneous speech can shift the
alignment. A shorter utterance may still contain an important fact.

### Model size on the two additional recordings

`quality-far-large-pair` uses 1.7B 8-bit on the same inputs and
requested settings as `quality-far-two-more`. Actual retry boundaries
can differ. Errors fell from 4779 to 4319 on R8001 and 909 to 849 on
R8009, reducing pooled CER from 29.82% to 27.09%. Full deletions
of units with six or more characters fell from 67 to 63 and 10 to 9
respectively. 65 of the remaining 72 are majority-overlap units.
The 24 English reference words incurred 16 vs 19 errors. R8009's
only English token was APP, transcribed as A P P by 1.7B. Keep
the original score. This is a tokenization issue, not evidence that
three more facts were lost.

A repetition screen flags exact cycles of one to 64 normalized
characters repeated at least five times over 24 or more characters
inside one accepted window. No flags in these four decodes or the
earlier R8007 0.6B decode. This cannot exclude other forms of repetition.

### Limiting wasted generation on long windows (2026-12-18)

The largest accepted generations on R8001 and R8009 were 236 and 227
tokens. Eight discarded attempts consumed 14400 tokens before reaching
their limits. In `quality-far-large-640` set the optional per-attempt
cap to 640. Keep the existing 32 tokens per second and 64-token minimum
for short inputs. This leaves attempts of 20 seconds or less unchanged.
An exhausted attempt cannot publish partial text.

| 1.7B recording | Discarded tokens before / after | Process seconds before / after | Accepted windows |
| --- | --- | --- | ---: |
| R8001 | 10560 / 3840 | 236.54 / 150.27 | 29 |
| R8009 | 3840 / 1280 | 152.09 / 118.90 | 29 |

The two complete transcripts were identical to baseline. All 58
accepted window objects were equal after excluding the configured
token budget, including language, sample counts, retry flags and
generation lengths. Eight discarded attempts now consumed 5120
tokens. Combined process time fell from 388.63 to 269.17 s (30.74%).
Peak sampled process-tree RSS was 3.04 vs 3.03 GB, excluding driver
allocations. Memory pressure remained normal. One sequential run per
condition, no host-load control. This is not a general speed estimate.
Keep the cap optional. Denser content can trigger earlier splits and
change the transcript. Recheck other languages before wider adoption.
