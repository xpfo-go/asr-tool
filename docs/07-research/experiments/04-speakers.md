# 说话人模型与语音覆盖

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Speaker Model Experiments

The excluded `diarization_candidate` target runs only the existing native
speaker pipeline, with CPU two-thread inference, 0.5 window shift, automatic
speaker count, clustering threshold 1.05, and the product's speaker-label
normalization. It accepts `segmentation.onnx` and `embedding.onnx` in an
isolated model directory. Use the evaluator with `--candidate diarization`,
without `--no-speakers` or a text prompt. All model files, audio, annotations,
binary, frontend, and settings are fingerprinted. Resource and offline guards
are shared with ASR runs. No voice embeddings are stored.

This mode reports raw DER only, including overlap and abstentions. It cannot
establish text, correction, or viewpoint-attribution accuracy. The baseline
screen on full R8001 (`diarization-base-parity-dev`) reproduces all 461 product
turn labels, with at most 0.5 ms timestamp differences due to the product's
JSON rounding. Raw DER is 35.1572% versus 35.1574%, with nine hypothesized
speakers. Runtime was 74.49 seconds, sampled peak RSS 0.43 GiB, and all pressure
samples were normal. Binary SHA-256:
`903f9cb0819f371424f94a5bedb57c44da5f48df16d2c8f8a536843358c906e9`.
This verifies the isolated driver before a model swap; it is not an accuracy
improvement. Product defaults and user installations remain unchanged.

Replacing only the embedding with ERes2NetV2 regressed this same full recording
(`diarization-eres2netv2-screen-dev`): raw DER **38.32%** versus **35.16%**.
Hypothesized speakers fell from nine to seven, but confusion increased from
361.41 to 433.54 speaker-seconds. Misses changed from 240.90 to 234.80 seconds
and false alarms from 118.14 to 116.98. A closer speaker count alone is not
better attribution. Runtime was 146.49 seconds, sampled peak RSS 0.70 GiB,
and all 140 pressure samples stayed normal. This fixed-threshold direct swap
is rejected; it does not rank every possible calibration of the new embedding.
No text or attributed-DER improvement is claimed.

An isolated native average-linkage probe also failed the same R8001 screen.
It recompiled the pinned sherpa `fast-clustering.cc` against its pinned
hclust-cpp (2026-02-25) and Eigen (5.0.1) headers, changing complete linkage to
the library's average linkage and preserving original distances for silhouette
computation. The speaker model, segmentation, and label normalization remained
unchanged. Thresholds 0.7 and 0.8 gave **39.32%** and **46.94%** DER, with 14
and 10 hypothesized speakers respectively, versus the 35.16% baseline.
Reports are `diarization-average070-screen-dev` and
`diarization-average080-screen-dev`; neither is adopted. Both timing clocks
agreed (73.32 / 72.15 seconds), with normal host pressure throughout.

Binary SHA-256 identities are
`172ab2f9a777232ebcc3bdaab7b2ba3bf077bedde24319e08271e3c8bffde6ef` and
`afe48e2b44f2c40519a8d1ac1eac6ab3e5933d02e1f656f9a4b7465ae77027bc`.
The patched clustering source SHA-256 is
`4daec6b07f67c8ea61eab162c535e2a8271bc3ee43a55dc306dadfac1324f5ab`.
A three-vector check distinguishes average from complete linkage, and a
two-cluster check verifies silhouette distances were not mutated. These
establish the probe's behavior, not production accuracy or a full threshold
calibration. Failed probes remain outside the build and product sources.

A separate spectral-clustering experiment follows WeSpeaker's
`wespeaker/diar/spectral_clusterer.py` at commit
`9fecd6cb4f47475d01761d87c826298dff4ef18c`: cosine affinity, nearest-neighbor
pruning (`p=0.01`), symmetric Laplacian, eigengap speaker count from 1 to 20,
and ten k-means initializations. The probe fixes the upstream's unspecified
random seed to 42. It reuses existing acoustic segmentation/embeddings, keeps
original distances for silhouette confidence, and does not supply the reference
speaker count. The Python clustering helper is an isolated evaluation child,
not a product runtime. Embeddings pass through local pipes and are not saved;
the child's memory and network denial are included in the measured process tree.
The helper lives in the fingerprinted experiment model directory. NumPy 2.2.6,
SciPy 1.15.3, and scikit-learn 1.9.1 are recorded in its run log.

The full R8001 screen (`diarization-spectral-screen-dev`) improved raw DER from
**35.16% to 24.12%**, with four hypothesized speakers. Misses were 235.34,
false alarms 117.07, and confusion 141.86 speaker-seconds; baseline confusion
was 361.41. Runtime was 74.19 seconds with consistent clocks, peak process-tree
RSS 0.62 GiB, and 71 normal host-pressure samples. This remains above the 15%
gate and says nothing about text attribution. The complete eight-meeting run
finished with the same frozen profile: Chinese weighted DER **21.35%** versus
**28.37%** baseline, but English regressed to **30.38%** from **19.47%**.
TS3003b was split into seven speakers and regressed from 17.43% to 47.20%.
The profile is rejected as a universal default.

Probe binary SHA-256:
`540204fbf799caa1489ddcdecfd377b3264cc42ca47957d9b673f33338ed1784`;
native adapter source:
`b572c7549a7211466b310e701857daa737a0a5b182cd7361686ad794591de457`;
Python helper:
`36e0c7d3ba6154db59429b1d7a087f75eb539cff88e5bd461cf99c0545cbc9b2`.
A synthetic three-cluster check matched the pinned upstream's partition and
verified deterministic pipe transport under network denial.

### Native Spectral Candidates

`diarization_spectral_candidate` removes the Python child and uses pinned Eigen
5.0.1, deterministic C++ k-means++ (seed 42, ten starts, 300 iterations), and
unmodified cosine distances for confidence. It keeps the WeSpeaker neighbor
recipe and estimates 1-20 speakers from the Laplacian eigengap. Equal similarities
use an index tie-break, normalization is double precision, and initialization
differs from scikit-learn; identical labels are not assumed. Empty speech stays
empty; identical embeddings stay one cluster; invalid/zero embeddings and more
than 4096 embeddings fail explicitly. Embeddings are not written to disk.

`diarization_nme_candidate` instead selects the neighbor count automatically
using normalized maximum eigengap analysis. The fixed search uses up to 30
counts within 15% of the embedding count, with a 512-row subsampling target.
The final graph and speaker count use all embeddings. Compared with the NeMo
reference, it chooses the first connected searched graph (or the largest if
none connects), recomputes count on the full graph, and uses this project's
deterministic k-means. It does not use reference speaker counts, languages,
transcripts, or recording-specific parameters.

Both are excluded developer targets with a macOS static-library adapter. They
replace only clustering inside the pinned sherpa pipeline; acoustic segmentation,
embedding weights, normalization of final speakers, and scoring stay unchanged.
Normal builds, installation, and the user CLI do not select either candidate.
Example (after preparing the existing model/data fixtures):

```sh
cmake -S . -B build-meeting -DASR_BUILD_SPECTRAL_EXPERIMENT=ON
cmake --build build-meeting --target diarization_spectral_candidate diarization_nme_candidate spectral_clustering_test -j 2
ctest --test-dir build-meeting -R spectral_clustering --output-on-failure
.cache/evaluation/venv/bin/python tests/evaluation/evaluate.py run \
  --binary build-meeting/diarization_nme_candidate \
  --model-dir .cache/evaluation/models/diarization-base --candidate diarization \
  --cases '*-full-dev' --deny-network --label diarization-native-nme-full-dev
```

The synthetic suite checks empty/short input, invalid dimensions and embeddings,
determinism, speaker-label permutation, original-distance confidence, and a
documented graph limitation. On a three-group fixture with small directional
perturbations, both the Python reference and fixed-neighbor native algorithm
estimate 12 groups; automatic neighbor selection recovers three. This is an
algorithm regression fixture, not evidence of meeting accuracy.

Complete native development results (zero collar, overlap and unknown speakers
included; lower is better):

| Recording | Product baseline DER | Native fixed neighbors | Native automatic neighbors | Acoustic quality selection |
|---|---:|---:|---:|---:|
| Ali R8001_M8004 | 35.16% | 25.75% | 25.89% | 25.75% |
| Ali R8007_M8010 | 41.36% | 35.20% | 35.36% | 35.20% |
| Ali R8007_M8011 | 28.88% | 23.44% | 23.43% | 23.44% |
| Ali R8009_M8018 | 15.26% | 14.08% | 13.82% | 14.08% |
| Ali R8009_M8019 | 23.54% | 10.70% | 10.70% | 10.70% |
| Ali R8009_M8020 | 13.88% | 8.27% | 8.27% | 8.27% |
| AMI ES2004b | 21.13% | 16.59% | 16.66% | 16.59% |
| AMI TS3003b | 17.43% | 47.53% | 43.78% | 17.43% |
| Chinese weighted | 28.37% | 21.54% | 21.56% | 21.54% |
| English weighted | 19.47% | 30.48% | 28.84% | 16.96% |

The runs cover 256.44 minutes of original public recordings. Both native
candidates completed with inference network denied, normal host memory pressure,
and peak sampled process-tree RSS below 0.51 GiB. Results live under
`diarization-native-spectral-full-v2-dev` and `diarization-native-nme-full-dev`.
The earlier native fixed-neighbor invocation was interrupted after a synthetic
test failed and has no complete score. Its failure led to the documented
reference-algorithm limitation above; it is not mixed into the completed run.
Neither complete candidate passes the 15% gate or qualifies as a universal
replacement. No ASR or speaker-attributed-text improvement is claimed.

A model-only comparison using the existing WeSpeaker embedding with the native
automatic-neighbor candidate regressed the two English meetings to 31.68%
and 55.03% DER (weighted 42.17%). The corresponding ERes2Net scores were 16.66%
and 43.78%. `diarization-native-nme-wespeaker-english-dev` retains the complete
offline reports; this model swap is rejected.

`diarization_hybrid_candidate` compares fixed-neighbor spectral clustering with
the original complete-linkage threshold (1.05). It selects the partition with
the higher mean original-distance silhouette, preferring complete linkage on
ties. Both partitions label the same complete set of embeddings. The
score is an acoustic diagnostic, not a calibrated probability or a substitute
for evaluation. The complete-linkage branch retains its original unconstrained
speaker count; the 20-speaker limit belongs only to the spectral branch. In the
first hybrid reports this field was named `max_speakers`; subsequent binaries
name it `spectral_max_speakers` to make the distinction explicit. This metadata
rename does not change decoding or the recorded hypotheses.

The complete TS3003b screen selected complete linkage (mean silhouette 0.3411
versus 0.2020) and reproduced baseline DER at 17.43%, avoiding the 47.53%
spectral regression. This screen motivated the full eight-recording comparison;
it does not establish the selection rule's reliability on unseen recordings.

The full comparison is complete in `diarization-native-hybrid-full-dev`.
Acoustic quality selection chose spectral clustering for six Chinese meetings
and ES2004b, and complete linkage for TS3003b. Chinese weighted DER is **21.54%**
and English **16.96%**, with seven recordings improving and TS3003b effectively
unchanged from baseline (sub-millisecond output rounding). No recording-specific
choice was supplied. All inference ran with network denied and normal host
memory pressure; peak sampled RSS was **0.50 GiB**. The tested binary is preserved
as `candidate-macos-arm64` beside the report, SHA-256
`e8f78ef74942a9ae5cb5a591da72ea6e29520eb8ef472bcddd7aef35ac3281bf`.

This is the strongest complete native clustering comparison so far, but the
35.20% worst recording and both domain averages still miss the 15% gate. The
rule was designed after inspecting development failures, so this is development
evidence only. Product defaults remain unchanged; reserved and private recordings
are not used. ASR text, text-to-speaker alignment, and live transcription need
their own subsequent validation. Seven native tests, 59 Python tests, the new
clustering/mask sanitizer checks, and temporary build/install validation pass.

### Boundary And Overlap Probes

`diarization_nme_turns_candidate` changes only the minimum on/off durations from
0.2/0.3 seconds to 0.1/0.1 seconds. On complete R8007_M8010, DER changed from
35.36% to 35.25%: false alarms fell from 90.81 to 83.88 speaker-seconds, but
misses rose from 619.00 to 620.76. The small net change does not address the
main failure or justify a product change.

`diarization_nme_overlap_candidate` tests a different failure mode: sherpa drops
a local speaker when fewer than ten non-overlapping frames remain for its
embedding. The candidate restores that speaker's original mask only if it
contains at least ten frames; all other masks and clustering settings stay
unchanged. This follows pyannote's clean-mask/full-mask fallback pattern, using
the pinned native extractor's existing ten-frame requirement. It is not voice
separation: mixed voice embeddings may increase confusion.

This target requires the existing ONNX header option as well as the spectral
option. It uses hash-pinned Kaldi/OpenFst headers matching the linked runtime
and a generated copy of sherpa's diarization header. The original dependency
is unchanged, and CMake rejects an unexpected source hash before applying the
single call-site change. Mask tests cover clean speech, overlap-only speech,
insufficient speech, empty input, and repeated application.

The complete R8007_M8010 overlap screen restored 268 local speaker masks
(691 to 959 embeddings), but DER regressed from 35.36% to 37.09%. Misses rose
from 619.00 to 622.54 speaker-seconds and confusion from 440.01 to 492.50;
estimated speakers increased from four to five. The probe is rejected. It
demonstrates why retaining mixed embeddings is not a substitute for separating
overlapping voices. The source change remains isolated from the product.

Two additional overlap probes remain developer-only. `powerset_decode` replaces
the segmentation model's per-frame winning-class argmax with a softmax marginal
decision constrained to the same single/two-speaker powerset. On the difficult
R8007_M8010 screen it produced 35.19% DER versus 35.20% for the hybrid baseline,
with more missed speech, so the change is rejected. `diarization_hybrid_dense_candidate`
reduces the segmentation window shift from 50% to 25%. It reduced that screen to
34.08% DER, but increased elapsed time from about 65 seconds to 130 seconds for
the 30.9-minute recording and did not approach the 15% gate. It remains an
evaluation candidate until cross-recording quality and sustained throughput are
shown.

`diarization_hybrid_constrained_candidate` applies a joint cosine-centroid
assignment to local speakers after clustering, ensuring distinct local voices do
not greedily collide on one global centroid when enough clusters exist. The
eight-recording run completed offline with a peak sampled process-tree RSS of
about 0.51 GiB. It scored 21.53% weighted Chinese DER and 17.82% weighted
English DER; the Chinese result was effectively tied with hybrid, while English
regressed from 16.96%. It is rejected. The assignment uses acoustic embeddings
only and emits an abstention when a local window has fewer global clusters.
The generated pipeline overrides are excluded from normal builds and installation.

## Speech Coverage Experiments

The excluded `vad_candidate` target compares GGML Silero and native sherpa-onnx
ONNX Silero without ASR. `vad.py` reports detector and planned-window recall,
missed speech, and non-speech coverage. Speech is the union of manual intervals,
not the sum of concurrent speaker durations. Example:

```bash
cmake --build build-meeting --target vad_candidate -j 6
.cache/evaluation/venv/bin/python tests/evaluation/vad.py \
  --binary build-meeting/vad_candidate \
  --model /absolute/path/to/ggml-silero-v6.2.0.bin --backend whisper \
  --threshold 0.3 --cases 'ali-*-full-dev' \
  --label vad-coverage-dev --deny-network
```

Thresholds belong to developer probes only. The product still uses 0.5.
`whisper_vad_candidate` runs the full product pipeline with a compile-time 0.3
threshold and records it in `decoding_settings.vad_threshold`. Neither probe is
installed. New run labels are required when the binary or model changes.

The excluded `whisper_no_history_candidate` isolates removal of the previous
window's recognized-text prompt. User terminology from `-p`, language selection,
VAD, windows, and correction rules remain unchanged. JSON now records
`decoding_settings.history_prompt` for both this candidate and normal Whisper
runs. The product default is `true`; no new CLI option or configuration file
is added.

Planned-window speech recall on the complete development recordings:

| Recording | GGML v6.2, 0.5 | ONNX v5, 0.5 | GGML v6.2, 0.3 | GGML v6.2, 0.15 |
|---|---:|---:|---:|---:|
| Ali R8001_M8004_MS801 | 84.50% | 93.54% | 94.14% | 99.54% |
| Ali R8007_M8010_MS803 | 100% | 100% | 100% | 100% |
| Ali R8007_M8011_MS806 | 100% | 100% | 100% | 100% |
| Ali R8009_M8018_MS809 | about 100% | about 100% | about 100% | about 100% |
| Ali R8009_M8019_MS810 | 99.26% | 98.60% | 99.76% | 99.81% |
| Ali R8009_M8020_MS810 | about 100% | 100% | about 100% | 100% |
| AMI ES2004b | 97.14% | 95.33% | 98.08% | 98.52% |
| AMI TS3003b | 95.63% | 93.81% | 98.79% | 99.00% |

Lowering the threshold also includes more non-speech; at 0.15, planned windows
cover 64.11% and 64.67% of annotated non-speech in the two AMI recordings.
ONNX v5 improves the quiet R8001 recording but regresses English recall. The
same-version ONNX v6.2 detector is not a universal improvement either. These
are coverage scores, not ASR or speaker-accuracy gains. R8007 has high text
error despite essentially complete audio coverage, so VAD alone cannot fix it.

`nonspeech-controls` generates four deterministic 60-second fixtures: silence,
Gaussian white noise at RMS 0.005 and 0.05, and a 5274 Hz sine wave at amplitude
0.2. NumPy PCG64 seed 20261015, generator version, and fixture hashes are recorded.
Their empty references are known by construction, not pseudo-labels. Evaluate
with `--cases 'control-*-dev' --no-speakers`; emitted text counts as insertions,
not a zero error rate with an empty denominator. These controls are not a public
human corpus and cannot establish speech-recognition accuracy or real-noise
robustness.

All four controls produced zero detected/planned speech at GGML thresholds
0.5, 0.3, and 0.15 (`vad-controls-th05-dev`, `vad-controls-th03-dev`, and
`vad-controls-th015-dev`). This is a detector result; the complete application
control runs are recorded separately below. Real room noise, music, and
non-speech vocalizations are not represented by these four signals.

Complete application runs with network denied also emitted zero segments and
zero inserted characters/words on all four controls, at both the product's 0.5
threshold and the 0.3 candidate. Reports are in `nonspeech-baseline-v2-dev` and
`nonspeech-th03-v2-dev`. Empty-reference error rates remain undefined; insertion
counts, not a fabricated 0% CER, establish this limited control result. The
original baseline label failed in the scorer on a null reference language;
a regression test and fallback domain fix precede both version-2 runs.

## Current local result

The current macOS Apple Silicon run uses whisper.cpp `large-v3-turbo-q8`,
sherpa-onnx `v1.13.8`, Pyannote segmentation-3-0, and the local ERes2Net
speaker model, with acoustic token alignment. On 2026-10-15 the four fixed
300-second cases produced these results with network access denied:

| Case | Language | Attributed DER | Raw DER | WER | CER |
|---|---:|---:|---:|---:|---:|
| AMI ES2004c holdout | English | 28.70% | 22.26% | 22.01% | 16.69% |
| AMI TS3003a dev | English | 27.40% | 11.73% | 31.36% | 22.54% |
| AMI IS1009a blind | English | 57.67% | 37.68% | 31.79% | 23.91% |
| AliMeeting R8002 holdout | Chinese | 52.06% | 26.57% | not scored | not scored |

Local report: `.cache/evaluation/final-local/report.json`. All four cases use
binary SHA-256 `cf15bae235a788fdaaefea504f8b7bf51ee0e2bcb8106c888772a0ad4dc57dd6`.
The evaluator rejects a binary change during a run. Fixtures and detailed
outputs remain local; source checksums are in the evaluator. Each case took
35-49 seconds on an Apple M2 Pro while another meeting transcription was
running, so these timings are not an isolated performance benchmark.

These are one-machine regression observations, not product guarantees. The
Chinese fixture has no word reference in the public slice used here. Attributed
DER includes abstentions: overlapping speech, uncertain clusters, missing ASR
coverage, and uncertain alignment all contribute missed speaker time. A low
raw DER therefore does not establish correct attribution of the actual text.

The expanded Turbo development baseline completed two full AMI recordings on
2026-10-15 with network denied and unchanged decoding behavior:

| Full recording | Minutes | WER | Raw DER | Attributed DER |
|---|---:|---:|---:|---:|
| ES2004b | 39.09 | 26.75% | 21.13% | 35.64% |
| TS3003b | 36.84 | 30.67% | 17.43% | 33.75% |
| Weighted total | 75.93 | 28.38% | 19.47% | 34.79% |

Local reports: `.cache/evaluation/expanded-turbo-dev/`. Binary SHA-256:
`d9dd6d4657ffadbf9daec8f3d9c6280251ed93725f5a9e33b89f0c4c1a14f551`.
Sampled peak process-tree RSS was about 1.23 GiB; total runtime was 517.5 seconds.
This establishes a harder baseline, not an accuracy improvement. EN2002b has
not been used for model comparison.

Full Whisper large-v3 was tested on the same two development recordings, with
the same segmentation, automatic language selection, prompts, and speaker models:

| Full recording | Turbo WER | Full Whisper WER | Full Attributed DER |
|---|---:|---:|---:|
| ES2004b | 26.75% | 30.68% | 37.17% |
| TS3003b | 30.67% | 29.80% | 32.42% |
| Weighted total | 28.38% | 30.31% | 35.04% |

Local reports: `.cache/evaluation/expanded-full-whisper-dev/`. Full Whisper
took 1123.5 seconds, versus Turbo's 517.5 seconds, with sampled peak process-tree
RSS of 4.58 GiB. Raw DER stayed at 19.47%; changing the ASR model did not improve
the acoustic speaker timeline. One accepted correction was neutral. The full
model is rejected as the English default because aggregate text accuracy
regressed. Larger weights alone are not evidence of a product improvement.

The Turbo baseline also completed all six official Chinese development
meetings (180.51 minutes) with the same binary and network denied:

| Full recording | CER | Raw DER | Attributed DER | Overlap / recording |
|---|---:|---:|---:|---:|
| R8001_M8004_MS801 | 63.47% | 35.16% | 69.78% | 29.00% |
| R8007_M8010_MS803 | 55.32% | 41.36% | 79.96% | 56.39% |
| R8007_M8011_MS806 | 34.81% | 28.88% | 56.36% | 23.79% |
| R8009_M8018_MS809 | 17.57% | 15.26% | 28.14% | 7.03% |
| R8009_M8019_MS810 | 23.19% | 23.54% | 42.55% | 9.49% |
| R8009_M8020_MS810 | 14.52% | 13.88% | 27.12% | 6.56% |
| Reference-weighted total | 37.94% | 28.37% | 54.65% | not averaged |

Local reports: `.cache/evaluation/ali-manual-turbo-dev/`. Total runtime was
1312.55 seconds and sampled peak process-tree RSS was about 1.48 GiB. Literal
CER preserves numeral and script differences. Chinese WER is not meaningful
here because the official references are unsegmented whole utterances; it is
not used for ranking. Overlap in the table is union overlap duration divided
by recording duration, not speaker seconds.

The standalone diarizer also oversplits voices: R8001 has four reference
speakers but nine hypotheses, R8007_M8010 has four but fifteen, and the R8009
meetings have two but three or four. Increasing the global clustering threshold
is not adopted: complete English development comparisons worsened by merging
distinct voices. Neither meeting minutes nor semantic viewpoint matching is
used to repair acoustic labels.

The isolated threshold-0.3 candidate completed the same six Chinese meetings:

| Full recording | Baseline CER | 0.3 CER | Baseline attributed DER | 0.3 attributed DER |
|---|---:|---:|---:|---:|
| R8001_M8004_MS801 | 63.47% | 62.03% | 69.78% | 67.78% |
| R8007_M8010_MS803 | 55.32% | 57.04% | 79.96% | 80.39% |
| R8007_M8011_MS806 | 34.81% | 32.48% | 56.36% | 53.04% |
| R8009_M8018_MS809 | 17.57% | 17.38% | 28.14% | 28.19% |
| R8009_M8019_MS810 | 23.19% | 23.07% | 42.55% | 41.45% |
| R8009_M8020_MS810 | 14.52% | 16.40% | 27.12% | 27.57% |
| Reference-weighted total | 37.94% | 37.89% | 54.65% | 53.76% |

Reports: `.cache/evaluation/whisper-vad-th03-complete-dev/`. Raw DER is unchanged
because the acoustic diarizer is unchanged. The worst CER improves slightly,
but two recordings regress and the worst attributed DER worsens. One accepted
correction crosses manual utterance boundaries and is unscored; no correction
precision is established. Better VAD recall is therefore insufficient evidence
to change the product threshold. These results remain development evidence,
not an acceptance pass.

The same candidate completed the two full English development meetings:

| Full recording | Baseline WER | 0.3 WER | Baseline attributed DER | 0.3 attributed DER |
|---|---:|---:|---:|---:|
| ES2004b | 26.75% | 26.47% | 35.64% | 34.37% |
| TS3003b | 30.67% | 28.97% | 33.75% | 30.15% |
| Reference-weighted total | 28.38% | 27.51% | 34.79% | 32.47% |

Conservative speaker-text WER, including unattributed insertions, improved from
51.59% to 49.52%; Chinese speaker-text CER changed from 77.19% to 77.04%.
The candidate took 530.83 seconds for English and 1421.63 seconds for Chinese,
with sampled peak RSS of 1.37 and 2.35 GiB respectively. Raw DER stayed at
19.47% and 28.37%. Binary SHA-256:
`423741168696b636b097171a3b2bdad39d08b22992928e3257f33b5e715c50da`.
The mixed Chinese results and small aggregate text gains do not justify a
unified default change; the product threshold stays at 0.5. Neither the
synthetic control pass nor improved English scores constitute acceptance.

Initial unchanged-window model screens on the complete R8001 recording:

| Model | CER | Attributed DER | Runtime | Outcome |
|---|---:|---:|---:|---|
| Whisper Turbo | 63.47% | 69.78% | 211.21 s | baseline |
| Full Whisper large-v3 | 59.98% | 70.74% | 454.45 s | insufficient improvement |
| SenseVoice 2024 int8 | 53.37% | not applicable | 54.56 s | text-only experiment |
| Qwen3-ASR 0.6B int8 | not ranked | not applicable | 260.75 s | repeated decoder loops |

Reports remain in `ali-manual-full-screen-dev`,
`ali-manual-sensevoice-screen-dev`, and `ali-manual-qwen-screen-dev` under
`.cache/evaluation/`. SenseVoice used four CPU threads and about 0.70 GiB sampled
RSS. It emitted no speaker claims and has no terminology prompt support, so the
screen does not establish better attribution or a product replacement. Qwen's
repetition termination after 113 and 123 tokens invalidates its comparison;
silently treating truncated output as complete would hide a reliability fault.

The 12-second Qwen stability experiment completed R8001 without a known
truncation/repetition-loop warning and scored 50.15% CER, versus 63.47% for
Turbo and 53.37% for unchanged-window SenseVoice. It took 307.69 seconds with
2.78 GiB sampled peak RSS (`ali-manual-qwen-short-screen-v2-dev`). Different
window segmentation prevents an unchanged-window model comparison. Timing
remains approximate and no speaker improvement is established.

On the complete lower-overlap R8009_M8020 recording, the same short-window
Qwen binary completed all 202 windows but emitted invalid UTF-8 in recognized
text at 1155.825-1167.825 seconds (`ali-manual-qwen-short-low-overlap-dev`).
Strict JSON loading rejected the output; no CER is ranked for that failed run.
Invalid bytes are not silently replaced or removed to manufacture a score.
Shorter windows therefore do not resolve candidate reliability. Qwen remains
excluded from the product.
