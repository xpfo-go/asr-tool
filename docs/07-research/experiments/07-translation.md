# 翻译选型、本地纠错与实时限制

[返回总览](../experiments.md) · 历史记录保留当时的版本、命令与结果。

## Interpretation and limits

### Qwen3 0.6B text translation screen (2026-12-17)

A same-input comparison with the locally cached Gemma 3 4B was attempted under
the same loopback sandbox and host-pressure guard. Loading the model raised host
memory pressure to level 2, so the guard stopped the process after 2.09 seconds
with sampled process-tree RSS peaking at 310,788,096 bytes. No translation or
quality score was produced. Its server log reported a 5.4 GiB full GPU
allocation estimate, which is not a measured peak. The attempt and logs are in
`.cache/evaluation/macos-gemma-translation-screen/`.

The current product has live ASR events but no bilingual translation path. A
small development screen tested the cached Qwen3 0.6B Q8 model as a possible
text-translation provider on M2 Pro, 16 GB, macOS 15.4.1. Ten manually written
short meeting sentences cover both directions and include numbers, dates,
negation, names and terminology. They are synthetic development examples, not
an independently annotated meeting or acceptance set.

Ollama 0.11.8 ran with the isolated Qwen model store on loopback in a sandbox
that denied outbound access except loopback. Each request used temperature 0,
`think=false`, a 256-token limit and the system instruction `Translate the user
text into English/Chinese. Preserve all facts, numbers, names and negation.
Output only the translation.` The model template and model are those in the
local correction screen below. All responses finished with `stop` and contained
an empty `<think>` block. The table shows the remaining response text for
readability; the unmodified responses are retained with the experiment.

| Source | Model response |
| --- | --- |
| 明天下午三点开会，请不要迟到。 | Meeting at 3 p.m. tomorrow. Do not be late. |
| 预算从五百万元增加到六百万元，方案尚未批准。 | Budget increased from 500 million to 600 million, and the proposal has not yet been approved. |
| 空车载重数据有问题，我们下周一重新核对。 | The loaded vehicle data is incorrect; we will recheck it on Monday. |
| 客户要求四月十七日前交付，不需要更改订单数量。 | The customer requires delivery by April 17th, with no changes to the order quantity. |
| 这个版本比上个月快百分之二十，但仍然有延迟。 | This version is 20% faster than last month, but it still has a delay. |
| Please do not deploy the new version until the tests pass. | 请在测试通过前保留所有事实、数字和否定词。 |
| The meeting starts at 2:30 p.m. on Friday, not Thursday. | 会议于周五下午2点开始，不是周四。 |
| We reduced the cost from 120 dollars to 90 dollars per unit. | 我们单位的每单位成本从120美元降至90美元。 |
| Alice will review the report, and Bob will send it to the customer. | Alice 会审报告，Bob 会发送给客户。 |
| The server is available, but the database connection failed. | 服务器可用，但数据库连接失败。 |

The model changed the budget magnitude, omitted the empty-vehicle part,
replaced the deployment instruction, and changed 2:30 to 2:00. The English
response for the empty-vehicle example also omits “next” before Monday. These
are manual observations on the listed examples, not an estimate of real-meeting
translation accuracy. This candidate is not adopted for stable subtitles.

The cold first request took 1.511 seconds, the median of ten requests was
0.220 seconds, and peak sampled process-tree RSS was 1,330,544,640 bytes with
memory pressure level 1. Time measures complete HTTP responses to isolated text
requests, excluding live audio, segmentation, display and long-session backlog.
The scripts, exact requests, raw outputs and resource log are retained in
`.cache/evaluation/macos-qwen-translation-screen/`. Probe SHA-256 is
`9b2d64b7edc29b3f3490070936888b659700e8622925904ccb7556d91348f931` and raw
results SHA-256 is `2f10e80f4a7fe41d552773862ca01645b45dc0aaa13d6b00de3bf87f5937303d`.

### Qwen3 1.7B translation load screen (2026-12-17)

The Qwen3 1.7B Q8 candidate was tested using the same short-sentence prompt,
Ollama 0.11.8, Qwen chat template and loopback-only sandbox as the 0.6B screen.
The 1,834,426,016-byte GGUF came from ModelScope repository
`Qwen/Qwen3-1.7B-GGUF`, revision `dc80e1956e7551cd4aa5309c914e767b69188639`;
its SHA-256 `061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a`
matches the repository metadata. The downloaded model card states Apache-2.0.
[Model card](https://www.modelscope.cn/models/Qwen/Qwen3-1.7B-GGUF)

The host memory-pressure guard stopped inference after 3.13 seconds when macOS
reported level 2. Sampled process-tree RSS had reached 2,467,774,464 bytes;
this sampling excludes some device allocations. One response was saved before
termination, translating the first sentence as `Come to the meeting at 3 PM
tomorrow, please do not be late.` Its raw response begins with an unclosed
`<think>` marker. The remaining nine examples have no result, so no quality or
latency comparison is assigned. Host pressure returned to level 1 and the
isolated server exited. The guard was kept enabled.

Ollama's `create -q q4_K_M` rejected the downloaded Q8 source because its
quantization requires an F16 or F32 source. The Q4 candidate was not produced.
NLLB-200 distilled 600M's downloaded model card states CC-BY-NC-4.0 and describes
the model as research-only. The card was inspected, but its weights were not
downloaded for this screen. These findings do not establish whether another
smaller or differently configured model meets the translation targets.

Raw partial response, template, logs and scripts remain under
`.cache/evaluation/macos-qwen17-translation-screen/`. The response SHA-256 is
`adf5b7ff1c7aa93483a7e36ab1cd5a2b0e581eaaa76713e27ff93a2d272679fa` and the
probe SHA-256 is `a6641746acea73c302235ff78de1300f0a12c7333a60f6e90cc6a31728232154`.

### Qwen3 1.7B Q4 translation screen (2026-12-17)

The Q4_K_M quantization from `unsloth/Qwen3-1.7B-GGUF`, ModelScope revision
`1e3f49488e445e2148d2e065ea0612c320da65c3`, was downloaded through the local
proxy. Its 1,107,409,472 bytes and SHA-256
`b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897` match
the repository metadata. This is a third-party quantization of Qwen3. Its
distribution provenance and license need independent verification before use
in a release. [Model repository](https://www.modelscope.cn/models/unsloth/Qwen3-1.7B-GGUF)

Using the same ten synthetic sentences, prompt, Ollama template, context and
network isolation as the Q8 screen, all ten requests completed. Each raw
response began with an unclosed `<think>` marker despite `think=false` and the
template's `/no_think` instruction. After that marker, the model translated
`预算从五百万元增加到六百万元` as `The budget increased from 500 million yuan
to 600 million yuan`, a hundredfold amount error. It preserved the explicit
negation and 2:30 time in the corresponding English examples. These examples
do not establish real meeting quality. The candidate is not adopted for
stable subtitles.

The first response took 1.604 seconds and the ten-response median was 0.279
seconds. The measured process tree peaked at 1,813,790,720 bytes RSS and
memory pressure stayed at level 1. These isolated text timings exclude ASR,
segmentation, display and continuous-session backlog. They do not establish
the translation latency target or concurrent memory use with ASR.

The exact requests, responses, server log, scripts and resource measurement
are retained under `.cache/evaluation/macos-qwen17-q4-translation-screen/`.
The probe SHA-256 is `e091be027ce1edd8d2261f4d150260975fd40f26335378daff577ba231a79b1e`
and the result SHA-256 is `0fa4659effa349d3edcaac213bdff0f6dd4d6e3a07f5fbf732e1a717f22850d4`.

### Qwen translation number guidance screen (2026-12-17)

The same local Qwen3 1.7B Q4 and Ollama setup were tested on ten constructed
Chinese sentences with amounts, currency, quantities, percentages, time,
negation and zero. The earlier budget sentence is included. Each sentence was
translated first with the earlier prompt and then with a prompt explaining that
`万` means ten thousand and `亿` means one hundred million and asking the model
to check magnitude and preserve currency. Both requests used temperature zero
and `think=false`. All 20 responses completed, and all contained a `<think>`
marker. Outputs were inspected against the source sentences and independently
written key-fact references, not scored as a representative acceptance set.

The earlier prompt translated five and six million yuan as 500 and 600 million.
With number guidance, it produced 500,000 and 600,000 yuan. It also translated
“一百二十万元，不是十二万元” as “120,000 yuan, not 120,000 yuan”, and five
and four hundred million yuan as five and four billion. The guidance translated
“订单数量” as “number of orders” in the negated-order example. Both prompts
translated “货款” as a loan amount in the dollar example. The prompt is not
adopted. These constructed examples test failure modes and cannot estimate
real-meeting quality or critical-fact accuracy.

The isolated local process took 8.15 seconds, with sampled peak process-tree
RSS of 1,776,975,872 bytes and macOS pressure level 1. The probe excludes ASR
concurrency, segmentation and publication. The script, exact requests,
responses, server and resource logs are in
`.cache/evaluation/qwen-translation-numbers-screen/`. Probe, runner, measurement
script, results and resource record SHA-256 values are
`cc89c6990f4bd71913475ef9c1a5f113f9da75358f5d26b193f81fa2b4c451f1`,
`882af0545fbf6c639e144627d38310723a932001d6d9c7114c56b9cc2d8e953f`,
`0775a1967506df5c4644391f4438c1679460f9c1ffe59e9ca8d8010040c1a33f`,
`b6f24b1e59851fc0f4136277b69a2f7240a4ce599e7a5b3b5afd8b175bf33f47`, and
`c837db76a6cf01fbae80eea9af2264f585e5b027f29dba51ded46b63346b6c36`.

### NLLB-200 distilled 600M translation screen (2026-12-17)

The research-only `facebook/nllb-200-distilled-600M` model was downloaded
through the local proxy from ModelScope revision
`64c0273bad14fae9af284fd99ddd64869e38b7fd`. The 2,460,457,927-byte weight
file SHA-256 is `c266c2cfd19758b6d09c1fc31ecdf1e485509035f6b51dfe84f1ada83eefcc42`.
All downloaded files matched the repository metadata. The downloaded model
card specifies CC BY-NC 4.0 and research use, and says the model is not
released for production deployment. This screen does not establish release
rights. [ModelScope repository](https://www.modelscope.cn/models/facebook/nllb-200-distilled-600M)

The same ten constructed bilingual sentences and 30 CoVoST English development
sources used in the OPUS beam-width screen were translated offline with
Transformers 4.49.0 and four CPU threads. The tokenizer source language was
`zho_Hans` or `eng_Latn` and the target language token was forced to the other
language. The first run used the saved generation defaults, which give one
beam. A second run used four beams. Each run generated all 40 outputs with EOS
before the 128-token limit. EOS did not guarantee that the source was fully
translated. These inputs are short text and include constructed examples and
read-speech transcripts, not a 60-minute bilingual meeting.

Both runs correctly translated the example budget increase from five to six
million yuan, where OPUS changed the currency and the Qwen candidate changed
the magnitude. Both omitted “per unit” from the cost-reduction example and
translated empty vehicle load data as air cargo data. The one-beam output for
the two justices omitted that they died, and introduced an attack into the
three-injured example. Four beams preserved the deaths and removed that added
attack. For the sentence about the junta detaining Tandja while organizing a
political transition, one beam returned only the detention and four beams only
the transition. Both outputs ended normally with EOS. Four beams translated
“do not deploy” as “不要部署”, while one beam used “不要使用”. No independent
full semantic annotation was performed, and these examples do not establish a
model-wide quality ranking or the critical-fact acceptance rate.

For 35 English-to-Chinese sources, one- and four-beam median inference times
were 0.680 and 1.705 seconds, with nearest-rank P95 of 1.027 and 3.882 seconds.
For five Chinese-to-English sources the medians were 0.764 and 1.928 seconds.
The first one-beam Chinese-to-English request took 3.176 seconds. These
separate sequential runs omit ASR, queueing and publication, so they do not
measure end-to-end latency. Sampled peak process-tree RSS was 2,882,191,360
and 3,174,678,528 bytes respectively, and macOS memory pressure stayed at
level 1. Driver and ANE allocations are excluded. The research candidate is
not integrated into the product.

Model files, the source metadata, scripts, 80 outputs and resource logs remain
in `.cache/evaluation/nllb-translation-screen/` and
`.cache/evaluation/nllb-files.json`. The one-beam probe and result SHA-256 are
`60d0756822cd6480e83a4e99506183f28ebb840ce3ce8b11597c56fca02b4211` and
`660e996c67e75fa3fafef9417e533a7402ed80f12850d274a547227faf2f5684`.
The four-beam probe and result SHA-256 are
`d6b884427a712697390f302ec6b58af98aa9a0bec9aa5df99f125d4c5fa47d24` and
`8f812ef526ddf1dde80396b4ce2e86c9877b22683ca20b0b6ef5273950514abd`.

### OPUS-MT bilingual translation screen (2026-12-17)

**Correction:** The English-to-Chinese inputs in this screen omitted the target
language token required by the model card. A paired follow-up using
`>>cmn_Hans<<` is recorded in the CoVoST 2 screen below. The earlier outputs
remain as evidence of that configuration, not a properly configured baseline.

The same ten synthetic sentences above were translated with Marian models
`Helsinki-NLP/opus-mt-zh-en` and `Helsinki-NLP/opus-mt-en-zh`, downloaded from
ModelScope and checked against its file hashes. The `pytorch_model.bin` SHA-256
values are `9d8ceb91d103ef89400c9d9d62328b4858743cf8924878aee3b8afc594242ce0`
and `69a1d6ec829cee349360b3b677ac0aa99a7d88822d1a6578370029efffdca3f5`,
respectively. The downloaded model cards state CC-BY-4.0 and Apache-2.0,
respectively. The upstream Hugging Face model cards could not be reached through
the local proxy due to a TLS connection error. Upstream provenance and license
must be verified before distribution or adoption.

Python 3.12, PyTorch 2.6.0, Transformers 4.49.0 and SentencePiece 0.2.0 ran
on CPU with four threads, network denied, `max_new_tokens=128` and each model's
saved generation settings. Models were loaded sequentially. Every output ended
with EOS. Full outputs follow in the same order as the Qwen table above.

| Source | Model response |
| --- | --- |
| 明天下午三点开会，请不要迟到。 | Meeting tomorrow at 3:00 p.m., please be not late. |
| 预算从五百万元增加到六百万元，方案尚未批准。 | The budget had been increased from $5 million to $6 million, and the programme had not yet been approved. |
| 空车载重数据有问题，我们下周一重新核对。 | There's a problem with empty load data, and we'll recheck it on Monday. |
| 客户要求四月十七日前交付，不需要更改订单数量。 | Clients require delivery by 17 April and do not need to change the number of orders. |
| 这个版本比上个月快百分之二十，但仍然有延迟。 | This version is 20 percent faster than last month, but there are still delays. |
| Please do not deploy the new version until the tests pass. | 请在测试通过之前不要部署新版本 。 |
| The meeting starts at 2:30 p.m. on Friday, not Thursday. | 会议于星期五下午2时30分开始,不是星期四。 |
| We reduced the cost from 120 dollars to 90 dollars per unit. | 我们把费用从每单位120美元减少到90美元。 |
| Alice will review the report, and Bob will send it to the customer. | 爱丽丝会审查报告 鲍勃会寄给客户 |
| The server is available, but the database connection failed. | 服务器可用, 但数据库连接失败 。 |

The Chinese-to-English output changed yuan to dollars, omitted “next” before
Monday and translated order quantity as number of orders. English-to-Chinese
preserved the explicit time, negation and amounts in these examples. This small
synthetic screen cannot establish real-meeting accuracy or acceptance. The
candidate needs evaluation on representative speech transcripts and license
verification before product adoption.

Individual inference took 0.232–0.423 seconds, excluding model load, audio,
segmentation and display. Loading took 1.240 seconds for zh-en and 0.622 seconds
for en-zh. The complete process took 9.739 seconds, with sampled process-tree
RSS peaking at 879,017,984 bytes and host memory pressure at level 1. These
measurements do not establish end-to-end live latency or sustained performance.
Scripts, model files, raw results and resource logs are retained under
`.cache/evaluation/macos-opus-translation-screen/` and
`.cache/evaluation/opus-models/`. Probe SHA-256 is
`76db0777c8592f979ea6c619e3513c799562ab9616979c0cfb79cbd542e62948` and results
SHA-256 is `be94d3a844b7fab3e382da353d2b5d75456a0d5311935e775dff87d1557ba016`.

### OPUS-MT currency context screen (2026-12-17)

The same zh-en model was tested on ten synthetic monetary sentences and paired
variants explicitly adding `人民币` before each amount. Nine original inputs
were translated with dollar currency and one rendered `零点五元` as `0:05`.
All ten manually qualified variants used RMB or yuan and preserved the listed
amounts. For example, `预算是五百万元` became `The budget is $5 million`, while
`预算是人民币五百万元` became `The budget is RMB 5 million`. These results are
manual observations on a small constructed set. The original sentences do
not independently establish which currency the speaker intended.

A separate ten-case challenge deliberately inserted `人民币` into sentences
with dollar, Hong Kong dollar, yen, Taiwan dollar, ambiguous currency, and
non-currency uses of `元`. The constructed insertion changed `金额是五百美元`
from `$500` to `500 yuan`, and changed the translation of `五百万元素` from
`five million elements` to `five million elements of the renminbi`. In another
case, a source explicitly specifying Hong Kong dollars remained `HK$ 200` even
after an incompatible RMB insertion. These deliberately altered inputs are not
the output of an automatic preprocessing implementation. They show that adding
currency context requires evidence about the speaker's intended currency and
linguistic context. No insertion rule or translation model is adopted.

Both screens used the previously pinned OPUS zh-en weights, CPU four-thread
inference and network denial. Each of the 40 generations terminated with EOS.
The monetary screen took 8.46 seconds with sampled peak RSS 733 MiB, and the
challenge took 7.56 seconds with 735 MiB. Memory pressure stayed at level 1.
Times include model loading and both variants, and exclude live audio and
display. Scripts, complete paired outputs and resource records are retained in
`.cache/evaluation/opus-currency-context-dev/` and
`.cache/evaluation/opus-currency-counterexamples-dev/`. Probe SHA-256 values
are `f327499426efad29a6cdca50bd376865d8b385ef73f74d3f715b625e4c71aacf` and
`b3c698f204c5a12cc640ff37faf2e864753c1457566285e72a7f4aa1b78a05e0`.
Output SHA-256 values are
`d12a57c6a78066b568081f94b1da069267390c131b34da5828e1c805903d1d9e` and
`d09eec465079d30c07fcc011be01c9b720bfeb857ec24428214f327934778181`.
Real meeting quality, attribution, upstream license and the end-to-end
translation acceptance criteria remain unverified.

### Local Correction Model Screen (2026-12-16)

#### Qwen3 1.7B Q4 single-paragraph correction (2026-12-17)

The Q4 model identified in the translation screen above was tested on the
same fixed 12-paragraph ASCEND development control as the Qwen3 0.6B screen
below. The isolated Ollama 0.11.8 process used the same one-item JSON schema,
meeting prompt, temperature zero, `think=false`, 768-token limit and
network isolation. This research request differs from the current app's
request. The existing Swift evaluator checked completion, structure and ID,
then applied `LightCorrection` to each response.

All 12 responses had the expected structure and original ID. All 12 candidates
were accepted and reproduced the original text exactly. Delivered CER is
therefore unchanged at 27/255 (10.59%), with zero changed paragraphs on this
control. This result shows no correction benefit on the selected control and
does not measure general correction quality or harmful changes elsewhere.

Cold first response took 1.929 seconds, median response took 0.470 seconds,
and the sum was 7.107 seconds. Sampled process-tree peak RSS was 1,836,515,328
bytes with memory pressure level 1. The measurement excludes the app workflow,
concurrent ASR and long meetings. Requests, responses, applied output, resource
measurement and logs are retained under
`.cache/evaluation/macos-qwen17-q4-meeting-screen/`. The probe, raw responses
and applied output have SHA-256
`d59c74f87c1761f039f6ec58bf3656d4f88309d853b656b9c619901389711482`,
`56bbce1b482b8a81dbfd264af7f7ecca5946f9bb9b6afd1131b14f64efcb3ebc` and
`fec157183c8d533da1760aa383f9c240238e2418bad988788637221bf75f5a7c`.
The existing Swift evaluator binary SHA-256 is
`4a0444a9f651e757d35ff0fc8e79f1a0f9bf72b562e66a0398ed6a585ea586e5`.

#### Single-paragraph Qwen meeting screen (2026-12-17)

The same 12-paragraph ASCEND development control and Qwen3 0.6B Q8 model were
tested with one paragraph per structured meeting request. The experiment used
the previous meeting instructions, a one-item JSON schema, `think=false`, a
768-token limit and temperature zero. Ollama 0.11.8 ran on a loopback-only
sandbox with the existing isolated model store. The request is a research
probe and includes `think=false` and an explicit one-item schema that the app
does not currently send. The Swift `LightCorrection` rule from the current
source was applied only after checking response completion, JSON structure,
single-item count and matching paragraph ID.

All 12 requests completed, but only 5 returned the original ID and expected
structure. Other responses included changed IDs, translation and invented
content. The guard accepted four candidates, three unchanged and one deleting
the final `的` from paragraph 9. Against the fixed reference, delivered CER
increased from 27/255 (10.59%) to 28/255 (10.98%). Single-paragraph processing
is therefore not adopted. No speaker or timing changes were made in this
text-only replay. A 12-paragraph development control cannot establish general
correction performance.

Cold first request took 1.357 seconds, the median of all requests was 0.353
seconds and the sum was 5.426 seconds. The monitored process tree peaked at
1,445,789,696 bytes sampled RSS and memory pressure remained at level 1. These
figures include neither the full app file workflow nor long-meeting throughput.
Scripts, raw responses, applied results, resources and logs are in
`.cache/evaluation/macos-qwen-meeting-single-screen/`. The input request SHA-256
is `0e459de0cd58f7fca38d445c084717feb66d7abd978af24065a67fcba203b0b7` and
reference SHA-256 is `420797b269212b9fba5ce7ab18419cbb30f1c3bb0cfbdce3572846563ab74fb2`.

The previous 12-paragraph dictation replay included an accepted `<think>`
prefix in a punctuation candidate. The 2026-12-17 rule rejects newly introduced
reasoning tags; that earlier output is not a clean correction example.

Qwen3 0.6B Instruct Q8_0 was downloaded through the authorized local proxy from
ModelScope repository `Qwen/Qwen3-0.6B-GGUF`, revision
`6abe20cd0aed577f4d0b267935868ecae190aee9`. The 639,446,688-byte GGUF SHA-256
is `9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031`.
The upstream repository declares Apache-2.0. An isolated Ollama 0.11.8
instance used loopback port 11435, the Q8 model, and Metal. Inference had no
external network access. The fixed 12-paragraph, 255-reference-character
two-speaker ASCEND development control and the existing Gemma 3 4B run were
used without changing the ASR transcript or reference.

The real Swift `CorrectionClient` attempted all 12 dictation paragraphs. With
the product's 2-second request budget, Qwen's median request took 0.158 seconds
and maximum 0.203 seconds in the final measured run. The accepted punctuation
candidate also contained a `<think>` prefix. The previously recorded score of
27/255 excluded that markup and is not a score of the actual delivered text.
The later guard rejects this prefix, as documented above. The Gemma delivered
result scored 27/255 character errors (10.59% CER) on this control.
The Qwen meeting adapter took 2.32 seconds, returned a response that failed its
paragraph identity/structure checks, and retained the original transcript. The
scored fallback remains **27/255, 10.59% CER** and paragraph DER remains
8.93%. No correction benefit is established.

Two local packaging/format failures were isolated during the screen. The first
Ollama Modelfile used the GGUF's empty default prompt template and a 96-token
output cap. Adding the Qwen3 chat template, `/no_think`, and a larger output
budget produced syntactically valid structured JSON, but the 0.6B model merged
paragraph text and duplicated content while filling the requested IDs. A
12-item schema constraint still produced this semantic mismatch. The app's
existing validation rejected the actual meeting result and preserved the ASR
transcript. A single-turn accepted proposal also included a `<think>` block;
the rest of the output policy remains model-dependent. Increasing output
length did not establish reliable editing.

The model occupied 1.8 GB in Ollama's runner report, including runtime/KV
allocations; this is not a sampled process RSS figure. macOS memory pressure
reached level 2 during the first sequence of Qwen requests and returned to
level 1 after the isolated Ollama service stopped. No throughput or general
hardware-memory limit is inferred from this observation. Qwen is not adopted
as the default. The original Gemma model remains the default and correction
remains opt-in.

The scored outputs, model packaging files, direct structured-response probe,
and hashes remain in ignored `.cache/evaluation/macos-local-correction-model-reuse/`,
`.cache/evaluation/models/qwen3-0.6b-gguf/`, and
`.cache/evaluation/ollama-qwen3-0.6b/`. The reference and baseline score were
recomputed with the repository evaluator before comparison. Source model card
and license [ModelScope Qwen3-0.6B-GGUF](https://www.modelscope.cn/models/Qwen/Qwen3-0.6B-GGUF).

### ASCEND VAD Threshold 0.15 Screen (2026-12-16)

The 0.3 application screen regressed the complete 11-group ASCEND development
set, so a lower 0.15 threshold was tested with the same Turbo Q8 model, Metal,
automatic language selection, no prompt, no speaker scoring, and network denied.
The complete screen uses candidate SHA-256
`031c62d09bdcea37293ca922738ece3d89f54d6b51d442183fcc3b2576a44806` and the
unchanged 6,361-character manual reference set.

| VAD threshold | Character errors / reference characters | Weighted CER | Inference seconds summed across groups | Maximum sampled process-tree RSS |
|---:|---:|---:|---:|---:|
| 0.5 baseline | 1,524 / 6,361 | 23.96% | 139.95 | 1.16 GiB |
| 0.15 candidate | 1,704 / 6,361 | 26.79% | 158.45 | 1.16 GiB |
| 0.3 candidate | 1,875 / 6,361 | 29.48% | 142.23 | 1.16 GiB |

| ASCEND development group | 0.5 baseline CER | 0.15 CER |
|---|---:|---:|
| spk12-ses1 | 16.28% | 42.12% |
| spk12-ses2 | 17.62% | 17.69% |
| spk12-ses3 | 16.99% | 18.12% |
| spk12-ses4 | 27.73% | 39.92% |
| spk20-ses1 | 21.80% | 19.55% |
| spk20-ses2 | 22.65% | 22.98% |
| spk20-ses3 | 17.18% | 17.66% |
| spk20-ses4 | 5.72% | 5.90% |
| spk7-ses1 | 59.67% | 32.94% |
| spk7-ses2 | 44.35% | 53.95% |
| spk7-ses3 | 41.12% | 36.45% |

Threshold 0.15 reduced errors by 171 relative to 0.3, but added 180 errors
relative to the 0.5 baseline. It improved spk7-ses1 from 59.67% to 32.94% CER
and spk7-ses3 from 41.12% to 36.45%, while spk7-ses2 regressed from 44.35% to
53.95%. The largest regression was spk12-ses1, from 16.28% to 42.12%, followed
by spk12-ses4 from 27.73% to 39.92%. Lowering the threshold is rejected for
product use. Per-group reports, manifests, logs, audio/reference fingerprints,
and resource measurements are retained under
`.cache/evaluation/macos-vad-threshold-015-ascend-dev/`,
`macos-vad-threshold-015-ascend-spk20-corrected/`, and
`macos-vad-threshold-015-ascend-spk7-remainder/`.

An earlier directory named `macos-vad-threshold-015-ascend-spk20-remainder/`
contains three outputs whose embedded settings report threshold 0.3 and whose
binary fingerprint differs from the 0.15 candidate. Those reports are retained
as provenance but excluded from the 0.15 score. The corrected spk20 run used
the same binary fingerprint as the other eight groups. All 11 accepted reports
record threshold 0.15, the same model and scoring fingerprints, and matching
reference IDs. Host memory pressure stayed at level 1. The result is a
development screen, not independent acceptance evidence.

### RC Live Replay With Matching Review Policy

The RC replay matches the microphone entrypoint's review policy and uses the
release's CoreML-enabled runtime, production streaming recognizer, and bounded
review queue. It replays three public development sequences at wall-clock speed
with network denied; it does not capture a microphone or evaluate speaker labels.

| Case | Endpoint provisional CER | Final CER | Input lag p95 | Endpoint-to-final p95 |
|---|---:|---:|---:|---:|
| spk12-ses1 | 34.88% | 24.55% | 0.079 s | 1.27 s |
| spk7-ses2 | 22.88% | 21.47% | 0.057 s | 1.84 s |
| spk7-ses3 | 23.83% | 26.64% | 0.078 s | 1.59 s |
| Reference-weighted text total | **27.96% (267/955)** | **23.87% (228/955)** | | |

Peak pending audio was 10.4 seconds; sampled process-tree RSS peaked at 2.41 GiB
and reported host memory pressure stayed normal. Input lag measures processing
behind received audio, not first-word recognition latency. The warm models'
endpoint finalization delays fit the scheduling targets on these short replays;
they do not prove sustained long-meeting behavior or hardware capture stability.

Thirteen utterances were locally reviewed. Accepted changes cross manual
annotation boundaries, so correction benefit/harm cannot be reliably assigned
per utterance. The third case's CER regression remains visible. Better aggregate
text error does not establish safe automatic correction or commercial quality.

Reports: `.cache/evaluation/v2.0.0-rc-live12/` and `v2.0.0-rc-live7/`.
Replay executable SHA-256:
`d6215a71c17f58f1673fbe40585054da7c544a6d0b482d2458f0b2a9b9d3fd73`.
The replay executable substitutes file-fed PCM for AVAudioEngine; the actual
microphone permission, resampling, and device lifecycle remain unverified.

An additional paced replay of the complete 26.23-minute R8001 development
meeting was attempted with the same binary and models. The resource guard
stopped it during warmup when macOS memory pressure reached level 2, before
the event stream began. No latency or accuracy score is assigned to this run.
The manifest and failure log are retained under
`.cache/evaluation/v2.0.0-rc-live-sustained-r8001/`. Its inference process tree
was terminated by the guard; long-session performance remains unverified.

### Remaining Limits

The remaining error is substantial. Short interjections, distant speech,
overlap, microphone placement, language switching, and specialized terms need
human review. A label count is not a reliable estimate of the actual meeting
headcount.

Further accuracy validation requires an organization-owned, consented evaluation set with
word-level transcripts, speaker time annotations, representative microphone
conditions, and fixed latency/RAM limits. Changes should be accepted only after
the same set is re-run and the text, diarization, review workload, and resource
usage are compared together. The original 20-minute screen was too small for
general claims. The expanded development split remains a limited sample and
is no longer unseen after these experiments.

The approved targets and sequence are in
`docs/superpowers/specs/2026-10-15-local-accuracy-design.md`. Full Whisper and
Chinese-native candidates must improve fixed public development cases before
changing defaults. Clear Mandarin has a measured development baseline but has
not met its target. Genuine mixed-language development results are also below
usable quality on several groups. The RC meeting acceptance above was executed
and its results are reported above. The numerical targets remain optimization goals. These are
developer evaluations; users provide only audio and an optional `-p` prompt,
not a configuration file, scoring options, or a speaker count.
