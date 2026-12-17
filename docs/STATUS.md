# 当前进度

2026-12-18 · 研究已暂停。CLI 已发布版本为 `v2.0.0-rc.2`。macOS 开发分支已跑通公开音频的文件交付、桌面保存和实时回放。困难会议文字与归属、长文件交付、真实麦克风、纠错收益、双语长会和 Agent 独立使用均有待验收。 [CLI 发布说明](releases/v2.0.0-rc.2.md) · [产品硬指标](01-requirements/02-product-goals.md) · [候选验收记录](04-testing/03-acceptance-records.md)

| 工作项 | 当前进度与证据 | 尚待完成 |
| --- | --- | --- |
| CLI 文件转写与转写 Skill | 候选在禁网环境通过 S1 的四种输出。新构建默认 Metal，ASCEND 独立混说 7/7 组与旧 Metal 基线逐段一致，加权 CER 为 14.84%，目标 ≤10%，最差组为 53.82%。开发集 Whisper Metal 为 23.96%，Core ML 为 35.91%。VAD 0.15 开发候选为 26.79%（1704/6361），比 0.5 基线多 180 个字符错误，已拒绝。FireRed AED gap beam3 为 12.64%（804/6361）；请求 CoreML 的 FireRed 短窗口与 CPU 对照文本一致，但 RSS 和单窗耗时更高，实际 provider 分配未确认 | 改进识别率与资源表现，在开发集复现改进并用独立验收组确认收益 |
| CLI 会议归属 | R8007 远场开发录音的三束候选成稿 CER 为 54.31%，段落归属 DER 为 79.49%。段落已有标签时，重叠标记和说话人现在会在桌面和文本导出同时显示 | 困难组目标 CER ≤15%、DER ≤20%。继续验证同时发言的文字恢复、归属及回听。 [整场对照](EVALUATION.md#three--versus-five-beam-retry-on-the-complete-r8007-meeting-2026-12-17) · [输出回归](04-testing/03-acceptance-records.md#2026-12-17-重叠发言的说话人显示) |
| 完整交付时长 | 同一小时 ASCEND 拼接输入，五束 504.41 秒，三束 781.93 秒，目标 360 秒。两小时五束开发回放为 939.24 秒，目标 900 秒 | 在稳定条件下测预处理、首轮识别和复核。用足长独立会议验收。 [一小时回放](EVALUATION.md#three--versus-five-beam-retry-on-the-complete-r8007-meeting-2026-12-17) · [两小时回放](04-testing/03-acceptance-records.md#2026-12-17-120-分钟拼接录音完整交付) |
| CLI 麦克风实时模式 | 入口和 JSONL 已存在，有公开混合音频回放记录 | 当前候选用真实麦克风和 `Ctrl-C` 执行 `LIVE-01`。 [历史实时回放](EVALUATION.md#rc-live-replay-with-matching-review-policy) |
| macOS 桌面 App | 桌面 JSON 可在重启后重新打开。公开音频用例已验证搬迁、Agent 截取与原音指纹 | 实测多人会议的发言归属与段落回听，继续执行真实设备听写用例。 [桌面使用](../macos/README.md) · [原音契约](03-design/01-runtime-contracts.md#按段落截取原音) |
| Agent 与 MCP | 禁网验证 CLI 与 MCP 共用任务 ID，完成授权提交、跨入口取消、重试及取稿。既有只读稿件和原音引用回归通过 | 接入常驻引擎，验证十项 Agent 场景与真实长会议。 [MCP 任务](03-design/01-runtime-contracts.md#mcp-文件任务) |
| 桌面与 CLI 文件任务 | 桌面已通过共享任务转写并取稿。禁网回放的段落与 CLI 一致，原音指纹相同。转写百分比与复核进度会更新状态栏，取消传播已由进程测试验证 | 验证实机点按停止、纠错开启后的导出及长文件取消时延。 [任务命令](03-design/01-runtime-contracts.md#macos-文件任务) |
| 桌面纠错与 helper | 音频复核超时保留原稿，混说回放的停录到出稿约 1 秒。复用流式模型后，出稿到下一轮就绪的五轮中位为 446 毫秒。Gemma 3 4B 与 Qwen3 0.6B Q8 在同一 12 段开发稿上都没有 CER 净收益；Qwen 会议响应未通过结构验证，原稿保留 | 修复本地模型的结构化输出并用更大样本计算净收益和误改率。测量真实松键延迟及冷暖启动 |
| 持续验证与分发 | CI 增加 `macos/**` 触发，macOS 构建步骤执行 Swift 测试、桌面组装和签名校验 | 核对远程 CI 结果。当前包用于本机验收。 [CI](../.github/workflows/ci-build-all.yml) |

文件转写的 Whisper 模型上下文、分词和单窗口解码已移至 `src/whisper_decoder.*`，跨窗口语言与提示上下文以文字传递，Whisper 内部处理分词和长度限制。Whisper 与 ONNX VAD 已实现共同检测接口，默认使用 Whisper VAD。两者在同一 12 秒音频和转写器中均产生稿件，模拟检测空结果、失败和取消均已验证。默认 CLI 在 75.48 秒录音及普通、超长术语提示下的完整结果与重构前一致。ASR 替换仍需完善模型无关的能力契约和正常产品入口。 [VAD 验证](04-testing/03-acceptance-records.md#2026-12-17-vad-替换的转写流程验证) · [提示上下文验证](04-testing/03-acceptance-records.md#2026-12-17-提示上下文边界)

文件转写现可注入说话人分析和复核实现，并检查输出区间、标签和有限值。模拟适配器的归属、无效输出回退与排序通过验证，默认模型对一条公开录音的完整 JSON 与原基线一致。完整会议回归两次因本机内存压力中止，真实替代模型尚未接入产品入口。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-说话人适配器输出检查)

文件转写的长停顿语言上下文清除实验在扩展配对回放中未改变结果，现已撤回该默认规则。真实长停顿语言切换仍需更多样本验证。 [实验记录](EVALUATION.md#expanded-language-context-screen-2026-12-17)

实时 CLI 在显式指定英文时可使用英文流式模型，缺失时提示并回退双语模型。模型准备、并发和损坏词表有自动测试。正式接入后的 30 条英文开发录音禁网原速回放 WER 为 10.51%，最终文本与先前研究映射逐条一致。真实麦克风、长会议和独立验收集仍待验证。 [研究与验证](EVALUATION.md#english-streaming-adapter-integration)

共享文件转写会检查解码器文本与时间片段的完整性。首轮不完整时报告失败，重试不完整时保留可用首稿并标记复核。模拟首轮、重试、局部重试和空结果已覆盖，真实 FireRed 与重新编译后的 Whisper 在单条开发录音上各自的回归结果与对照一致。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-重试失败回退)

共享转写还会修复解码器异常时间并标记近似定位。上一轮误拒绝窗口末尾零时长 token 的回归已修复，模拟首稿与重试均保留尾部文字。真实 Whisper 在三条远场短片段的输出与基线一致，完整会议回归因内存压力中止。 [验证记录](04-testing/03-acceptance-records.md#尾部时间回归修复)

段落组装会过滤空文本 token，避免生成空段落及读取空字符串末尾。模拟首尾、词中和全空 token 已验证，三条真实远场短片段的输出与上一版一致。 [验证记录](04-testing/03-acceptance-records.md#空文本-token)

可选重试发生运行时异常时，文件任务保留完整首稿、记录告警并标记复核。普通重试、局部重试、无可用首稿和取消传播已用模拟解码器验证，同一公开录音的正常路径与上一轮结果一致。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-重试运行时异常回退)

听写和会议轻校正规则拒绝候选新增的 `<think>` 推理标记。历史 Qwen 实测候选的 12 条回放均保留原稿，模型纠错收益仍需改进。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-本地纠错推理标记)

Qwen3 0.6B 会议纠错逐段实验中，12 条响应仅 5 条结构和 ID 正确，实际交付 CER 从 10.59% 升至 10.98%，未采纳该策略。 [实验记录](EVALUATION.md#single-paragraph-qwen-meeting-screen-2026-12-17)

实时翻译有仓库内实验性 JSONL 管道，可选英译中或中译英，译文关联原文版本并报告失败。正式入口、自动双向识别与字幕界面尚未接入。真实模型回放暴露新增“时间”的译文错误，普通端点的 1.6 秒静音等待也需要优化。 [管道验证](EVALUATION.md#experimental-live-translation-pipe-2026-12-17) 本机 Qwen3 0.6B 在十条合成中英短句上出现数额、时间、否定和内容遗漏错误。 [实验记录](EVALUATION.md#qwen3-06b-text-translation-screen-2026-12-17)

文本无更新即生成提前候选的离线模拟，在英文和混说开发样本中选中过早截断的句子，未启用。下一步需结合实际声学停顿与意群标注评估延迟和完整性。 [筛查记录](EVALUATION.md#text-stability-preview-screen-2026-12-17)

实验翻译管道在推理超时后重启模型，并在启动失败或模型意外退出后由下一条有效语句触发重启。受影响区间会报告错误，后续语句可继续翻译。真实 OPUS 故障注入中，恢复后首条译文耗时约 2.12–2.13 秒，含冷启动。 [超时恢复](EVALUATION.md#translation-recovery-after-an-inference-timeout-2026-12-17) · [进程故障恢复](EVALUATION.md#translation-recovery-after-worker-failure-2026-12-17)

OPUS-MT 双向模型完成同一组短句筛查，单句 CPU 推理为 0.232–0.423 秒。中文转英文出现币种和订单数量错误，真实会议质量及上游许可仍待核实。 [实验记录](EVALUATION.md#opus-mt-bilingual-translation-screen-2026-12-17)

OPUS 不同搜索宽度的开发筛查中，单束搜索更快，但在部分句子中遗漏信息或改变术语，所有宽度均存在币种等错误。当前筛查不足以支持替换默认解码配置。 [实验记录](EVALUATION.md#opus-beam-width-and-translation-quality-2026-12-17)

OPUS-MT 币种上下文实验中，10 条金额句的人工显式人民币版本均保留人民币及金额。另一组反例显示，擅自补充人民币可能改变美元金额或非币种内容，尚未形成可用于产品的自动处理规则。 [实验记录](EVALUATION.md#opus-mt-currency-context-screen-2026-12-17)

20 条显式提及人民币的构造短句中，单一人民币的 7 条保留币种，多币种句子出现金额与币种错配。全句搜索币种无法建立金额与币种的对应关系，未启用自动规则。 [筛查记录](EVALUATION.md#explicit-rmb-and-mixed-currency-translation-screen-2026-12-17)

CoVoST 2 英译中验证集抽取 30 条进行离线筛查。初次实验遗漏模型要求的目标语言标记，导致一条真实录音的译文凭空加入货币单位。补充标记后该错误消失，另有术语改写和操作指令误译，参考译文也有错误。实时翻译链和会议场景验收仍待完成。 [实验记录](EVALUATION.md#target-language-token-follow-up)

Qwen3 1.7B Q8 翻译实验在首条响应后触发本机内存压力保护，未完成十条对比。Ollama 无法直接将该 Q8 权重转换为 Q4。 [实验记录](EVALUATION.md#qwen3-17b-translation-load-screen-2026-12-17)

第三方 Qwen3 1.7B Q4 在同一十条合成短句上完成推理，内存压力保持正常，但将 500 万元误译为 500 million yuan，所有响应带未闭合的思考标记。该候选尚不能用于稳定字幕。 [实验记录](EVALUATION.md#qwen3-17b-q4-translation-screen-2026-12-17)

Qwen3 1.7B Q4 增加中文数字量级提示后，构造样例仍出现金额倍数错误、不同金额被译成相同数值和订单数量误译，未采纳该提示。 [实验记录](EVALUATION.md#qwen-translation-number-guidance-screen-2026-12-17)

研究用途的 NLLB-200 600M 在 40 条文本的单束与四束筛查中保留了预算例句的人民币金额，但仍有关键内容遗漏和误译。四束英译中单句中位推理 1.705 秒，模型卡限制生产部署，未接入产品。 [实验记录](EVALUATION.md#nllb-200-distilled-600m-translation-screen-2026-12-17)

同一 Q4 模型对 12 段 ASCEND 开发稿的单段结构化纠错请求均返回有效结构，但全部原样返回，CER 保持 10.59%。该实验请求与当前 App 请求不同，尚不能证明纠错收益。 [实验记录](EVALUATION.md#qwen3-17b-q4-single-paragraph-correction-2026-12-17)

实时 CLI 的结束事件包含完成或失败状态及故障类型。麦克风启动失败的替身注入覆盖标准输出和文件输出，真实麦克风权限失败与设备断开待验证。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-实时-cli-采集启动失败)

实时识别回调异常现在报告 `transcription_failed`，采集启动失败仍报告 `capture_failed`。两种入口故障已用替身验证，真实采集线程故障与设备断开仍待验证。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-实时-cli-识别回调故障分类)

MCP 文件任务的执行器提前关闭标准输出时，适配器先终止执行器，再返回诊断。执行器忽略终止信号时等待 5 秒后强制结束。替身故障和真实 CLI 的取消、重试、取稿及断线清理已验证；原生控制器被强制结束时，工作进程在可取消阶段检测父进程退出并清理 FFmpeg，之后可将中断任务标记为失败并重试。转码阶段故障注入通过。真实模型加载及识别开始日志后的单次探针中，工作进程分别约 1.00 秒和 0.76 秒退出。新任务登记暂存目录，后续任务取得独占锁时清理已登记的残留。旧版未登记的目录以及目录创建到登记之间发生强退的残留仍需处理。任务锁释放后，状态查询只读地报告 `failed / interrupted`，取消或重试时持久化该状态。不可中断推理期间的退出延迟仍待验证。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-文件任务控制器异常退出) · [模型阶段探针](EVALUATION.md#file-task-controller-death-at-model-stages-2026-12-17)

MCP 文件任务可传术语提示，真实 CLI 集成已验证提示词和说话人选项在重试后保留。术语识别收益仍待基准验证。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-mcp-术语提示)

控制器退出后遗留的排队文件任务可通过 CLI 或 MCP 显式重试，保留选项和任务关联。真实模型集成与故障状态夹具已验证，常驻引擎自动接续仍待实现。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-排队文件任务恢复)

实时 CLI 停止后的复核超过 1 秒时交付原稿并请求取消推理。模拟可取消复核的停止到退出为 1.226 秒，不可中断复核为 6.582 秒。Whisper 各内部阶段的取消响应和真实麦克风停止时延仍待验证。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-实时-cli-复核截止时间)

真实 Whisper Metal 解码器对 20 秒公开音频的七次取消探针中，取消请求到返回为 69–589 毫秒。另一项指定中文探针在取消前完成，未计入时延。探针未标记推理阶段，真实麦克风及长会停止时延仍待验证。 [实验记录](EVALUATION.md#whisper-decoder-cancellation-probe-2026-12-17)

自动语言检测在音频特征计算及语言检测结束后检查取消，避免取消后继续下一阶段或将取消误报为失败。模拟边界通过，真实音频的正常输出与基线一致。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-自动语言检测取消)

桌面服务复核截止后也会请求取消在途推理。可取消慢复核注入的 `run_end` 到下一次 `ready` 从 8.469 秒降至 0.009 秒，不可中断适配器仍待处理。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-桌面复核截止后的取消)

真实模型的原速公开回放中，S1 三次停止到进程退出为 1.174–1.474 秒，58.46 秒混说开发录音为 1.889 秒，混合 CER 为 22.48%。快速送入 S1 触发截止回退并出现一处词错误。真实麦克风、长会与不可中断推理仍需验证或改进。 [回放记录](04-testing/03-acceptance-records.md#2026-12-17-实时-cli-真实复核回放)

解码文本须为有效 UTF-8。无效首稿返回失败，无效重试保留首稿并标记复核，跨 token 的完整中文可正常输出。真实公开录音与上一轮 JSON 一致。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-解码文本-utf-8-校验)

文件段落可表达缺失置信度，JSON 使用 `null` 并标记待复核。实时复核遇到缺失置信度时保留原稿。FireRed AED 已作为 macOS 评测适配器通过真实文件转写流程，在单组 ASCEND 开发录音上 CER 为 15.27%，存在英文词粘连。SDK 返回的 token 在粘连片段中缺少可直接恢复的词边界。正常入口、细粒度时间定位、术语提示和解码中取消仍待解决。桌面和 MCP 读取段落时不展示置信度诊断，Agent 可通过 CLI JSON 获取。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-firered-真实模型注入验证)

共享流程与此前 SDK 路径在四条 ASCEND 开发录音上的字符错误分别为 138/1264 和 141/1264，英文词错误为 57/163 和 60/163。其余回放两次因本机内存压力中止，尚无完整集合结论。 [实验记录](EVALUATION.md#continuation-on-shorter-recordings-2026-12-17)

再次续跑剩余录音时，首条在第二个转写窗口触发本机内存压力保护，未得到完整结果。评测需降低峰值内存或等待足够的本机资源，已保留中止日志。 [实验记录](EVALUATION.md#further-continuation-attempt-2026-12-17)

共享 FireRed 改用单线程后完成此前中断的 `spk20-ses1`，下一条仍因内存压力中止。五条共享流程的字符错误合计 165/1530，旧 SDK 路径为 173/1530，其中共享流程的线程配置不统一，完整 11 条对照尚未完成。 [实验记录](EVALUATION.md#shared-firered-single-thread-memory-screen-2026-12-17)

FireRed 长停顿后重排窗口的混说筛查在首条录音推理时触发本机内存压力保护，未生成完整稿件或准确率结果。 [实验记录](EVALUATION.md#restart-window-policy-on-ascend-under-host-memory-pressure-2026-12-17)

混说评测增加英文词错误数与 `english_wer`，用于观察英文词粘连。单条 ASCEND 开发录音的 FireRed 得分为 46/68，配对 Whisper 为 71/68。参考稿含未知标记，两个路径的模型与配置不同，此结果用于开发排查。 [计分规则](04-testing/04-benchmark.md#计分与计时) · [研究记录](EVALUATION.md#english-word-scoring-on-mixed-speech-2026-12-17)

本地 Qwen3 0.6B 的英文空格恢复实验未产生可采纳的修复。添加提示示例后有三处改动字母，被完整性检查拒绝，五个已正确单词对照保持原样。 [实验记录](EVALUATION.md#qwen3-06b-word-spacing-screen-2026-12-17)

基于本地 Brown 词频及系统词典的英文空格筛查，经词典及复数保护后，将 11 组 FireRed 开发稿英文词错误从 415/839 降至 309/839，64 个参考单词对照中有 1 个被拆分。另一组 30 条英文开发录音的最终稿由 35/333 升至 41/333，未接入产品。 [实验记录](EVALUATION.md#english-spacing-with-a-local-frequency-lexicon-2026-12-17)

FireRed token 边界筛选在同一 11 组开发稿上将英文词错误由词频候选的 309/839 变为 306/839，但仍错误拆分 `SMARTPHONE`，尚无独立验证，未接入产品。 [实验记录](EVALUATION.md#firered-token-boundaries-as-a-spacing-constraint-2026-12-17)

11 组 ASCEND 开发录音的已有结果补算英文词错误后，FireRed AED 为 415/839，Whisper Turbo Metal 为 357/839。两者的混合 CER 分别为 868/6361 和 1524/6361，完整路径配置不同。历史 beam3 逐窗口输出未保留，当前代理连接源码下载时 TLS 失败。 [研究记录](EVALUATION.md#english-word-scoring-across-ascend-development-recordings-2026-12-17)

当前 CLI 对 AliMeeting R8001 完整远场开发录音的禁网回放，最终稿 CER 为 54.24%，段落归属 DER 为 63.87%，处理耗时 346.76 秒。该单场结果未达困难会议目标。 [评测记录](EVALUATION.md#current-full-far-field-meeting-baseline-2026-12-17)

对 R8001 当前稿离线放宽低置信说话人归属后，19 段获得标签，漏判减少 43.91 秒，混淆增加 43.91 秒，段落级验收仍待验证，未改变产品。 [筛查记录](EVALUATION.md#weak-speaker-evidence-in-the-current-meeting-draft-2026-12-17)

R8001 按分钟回看时，参考稿重叠发言较多的时段文字错误率也较高。该单场相关性尚不能证明原因或分离模型收益。 [诊断记录](EVALUATION.md#far-field-overlap-and-text-errors-by-minute-2026-12-17)

R8001 的参考说话人时间中，849.32 秒落在标记重叠且无归属的转写片段内。对短暂竞争声纹的离线放宽最多改变 15 个片段，片段 DER 从 65.82% 降至 64.83%，混淆增加，未接入产品。 [筛查记录](EVALUATION.md#attribution-coverage-and-brief-competing-turns-2026-12-17)

MossFormer2 两人分离模型在本机完成禁网试跑。一个 6.5 秒会议重叠片段中，两路转写的说话人排列 CER 为 17/37，混合音频单路为 22/37。该单片段使用参考确定最佳对应，尚需多场景、连续说话人关联与资源验证。 [实验记录](EVALUATION.md#mossformer2-two-speaker-separation-smoke-test-2026-12-17)

五场远场开发会议中，现有说话人时间线用于定位重叠发言的合计精确率为 77.56%、召回率为 70.52%，单场波动较大。其中两场共含 166.74 秒至少三人重叠，当前两路分离模型无法完整覆盖。该筛查尚未形成自动分离规则。 [实验记录](EVALUATION.md#overlap-localization-across-development-meetings-2026-12-17)

固定短片段复测中，三个双人重叠片段的字符错误从 50/95 降至 29/95，三个单人片段从 19/56 升至 45/56。事后按峰值筛掉弱输出可减少单人片段插入，但可能丢失远处发言者，尚无依据用于产品。 [筛查记录](EVALUATION.md#fixed-short-meeting-separation-screen-2026-12-17)

两段单人语音的受控混音中，较弱语音低 20 dB 时，10% 峰值筛选丢弃弱音轨，该音轨本身也出现识别幻听。该筛选不足以保障弱发言保留。 [实验记录](EVALUATION.md#weak-speaker-mixture-probe-2026-12-17)

JSON 输出在发布前拒绝超出原录音时长的段落，真实音频导出与首段回听截取通过。 [验证记录](04-testing/03-acceptance-records.md#2026-12-17-json-段落原音边界)

实验翻译管道的 2.5 秒截止时间现在包含模型启动和排队，超时保留原文并报告区间。真实模型与公开音频的短回放仍产生译文候选，翻译质量及真实长会延迟仍待改进。 [验证记录](EVALUATION.md#translation-queue-deadline-2026-12-17)

实验翻译管道在新版本原文相同时复用正在生成或已生成的译文，并关联新版本。受控队列及真实 OPUS 单句验证通过，实际会话的端到端延迟和翻译质量仍待验证。 [实验记录](EVALUATION.md#reusing-an-unchanged-translation-source-2026-12-17)

实验翻译管道对最终原文产生的译文标记 `final`，此前的译文标记 `candidate`。版本状态经受控测试及真实模型单句回放验证，译文准确性与长会体验仍待验证。 [验证记录](EVALUATION.md#final-translation-status-2026-12-17)

翻译管道在转发前检查原文版本，忽略重复、过期及 final 后的更新。30 条既有英语音频回放的 458 个原文事件均符合顺序，真实模型故障注入和受控回归已验证。 [验证记录](EVALUATION.md#source-event-ordering-in-the-translation-pipe-2026-12-17)

实时翻译管道收到终端 `Ctrl-C` 后继续读取上游最后的原文和结束事件。进程组信号测试与本地 OPUS 模型文本回放通过，真实麦克风管道收尾仍待验证。 [验证记录](EVALUATION.md#translation-pipe-interrupt-drain-2026-12-17)

真实英文音频经文件采集替身、实时 ASR 和本地翻译管道回放时，进程组收到 `Ctrl-C` 后仍输出最终原文、对应译文和完成事件。采集替身在信号后继续喂完音频，真实麦克风停止行为仍待验证；译文多出原文没有的“时间”。 [回放记录](EVALUATION.md#real-audio-translation-pipeline-interrupt-replay-2026-12-17)

译文复用缓存限制为待处理队列容量，淘汰后收到 final 会重新翻译。版本索引仍随段落数增长，完整管道的长会内存表现待验证。 [实验记录](EVALUATION.md#bounded-translation-reuse-cache-2026-12-17)

翻译请求超时重启时保留仍在期限内的队列。30 条真实 ASR 结果定速输入本地翻译模型，0.5 秒间隔全部返回候选，0.1 秒间隔返回 14 条候选及 16 条期限错误。该筛查未评估语义质量和真实会议体验。 [研究记录](EVALUATION.md#translation-queue-under-paced-and-burst-input-2026-12-17)

实时翻译队列满时，定稿任务可替换最早等待的候选，原文保留并报告受影响的候选版本。被替换句子的后续定稿仍可提交。受控队列回归通过，真实语音长会仍待验证。 [研究记录](EVALUATION.md#final-translations-under-queue-saturation-2026-12-17)

## 下一轮顺序

1. **文件交付。** 用同一录音和同一设备条件复测预处理、首轮解码和复核耗时，结合出稿质量缩小与 360 秒和 900 秒目标的差距。冻结候选后用两种足长独立录音验收。
2. **会议文字与归属。** 比较已准备的 Qwen3-ASR 量化候选和现有基线。用冻结会议验证重叠发言的文字恢复、全场归属和回听。同一时刻只保留一名说话人时，两场远场开发会议的 DER 下界为 27.21% 和 43.97%。现有三路 SepFormer 筛查及 MossFormer2 声纹关联均有回归。 [量化比较交接](EVALUATION.md#paused-qwen3-asr-mlx-quantization-comparison-2026-12-18) · [归属诊断](EVALUATION.md#single-speaker-paragraph-der-bound-on-two-far-field-meetings-2026-12-17)
3. **听写、纠错与翻译。** 用真实麦克风测 400 轮听写和 2 小时实时转写。用固定原稿测本地纠错净收益、误改和额外时延。用 60 分钟中英双向会话测首版、定稿、漏译和关键事实。
4. **独立使用。** 让首次使用者完成选文件、出稿和回听，让 Agent 仅凭公开文档完成十项任务。覆盖成功、预期失败、取消、重试及原音定位。

[产品目标](01-requirements/02-product-goals.md) · [目标架构](02-architecture/03-target-architecture.md) · [验收标准](04-testing/01-acceptance-criteria.md) · [Benchmark](04-testing/04-benchmark.md) · [现有实现重构方案](02-architecture/02-refactoring-plan.md)

翻译回译筛查对 29 条真实实时 ASR 输出完成。回译保留了样例中多出的“时间”，但词面差异也包含同义改写，无法可靠判定语义错误，暂未加入自动拦截。单条回译中位耗时 0.264 秒，尚未测并发流水线的延迟与内存。 [研究记录](EVALUATION.md#back-translation-screen-on-streaming-asr-output-2026-12-17)

实时流在没有打开语句时跳过全零音频块并推进音频时钟，避免纯数字静音产生识别和译文幻觉。受控测试及两条公开语音的真实模型成对回放已验证，真实麦克风噪声与长会仍待测试。273 秒构造连续回放在 28.95 秒因内存压力中止。 [研究记录](EVALUATION.md#digital-silence-hallucination-in-the-live-pipeline-2026-12-17)

本地 OPUS 英译中模型的 CTranslate2 INT8 开发筛查在 30 条真实 ASR 原文上单句中位 0.075 秒、进程树峰值约 393 MB，PyTorch 对照为 0.232 秒、约 726 MB。译文有差异，真实 ASR 并行回放因内存压力中止，尚未接入产品。 [研究记录](EVALUATION.md#ctranslate2-opus-runtime-screen-2026-12-17)

文件转写在语音活动检测和说话人处理后、开始解码前释放原始 PCM，每小时录音可少保留约 220 MiB 音频缓冲。受控测试验证了释放时机及输出，完整 CTest 17 项通过。真实 Whisper 成对回放在基线阶段因内存压力中止，长会整链收益待测。 [研究记录](EVALUATION.md#file-pcm-lifetime-before-decoding-2026-12-17)

文件转写的两次语音活动检测及说话人处理已复用同一全长 PCM 缓冲。10 分钟合成探针的采样进程树峰值由 98.3 MB 降至 65.7 MB，完整 CTest 17 项通过。解码前增加一次临时 WAV 顺序读取，两份临时 WAV 短暂并存。真实 Whisper 回放在模型初始化和首轮检测阶段触发本机内存压力保护，整链收益仍待确认。 [研究记录](EVALUATION.md#shared-file-pcm-buffer-for-preprocessing-2026-12-17)

文件任务在完成语音活动检测和说话人处理后再加载 Whisper。损坏模型的 CLI 退出码和桌面服务错误事件已验证，完整 CTest 17 项通过。75.48 秒真实录音跑完预处理，随后在 Whisper 初始化后触发内存压力保护，未取得完整稿件。 [研究记录](EVALUATION.md#file-whisper-load-order-on-macos-2026-12-17)

Whisper 编码器单独启用 Flash Attention 的配对初始化探针保留了 DTW 状态，编码器工作缓冲由 216.15 MB 降至 67.31 MB。两次短语音回放均触发内存压力保护，准确率与时间戳效果待测。 [研究记录](EVALUATION.md#encoder-flash-attention-with-dtw-2026-12-17)

从本机 Whisper Turbo Q8 生成的 Q5 实验权重由 874 MB 降至 574 MB，张量结构校验和 Metal 初始化通过。接入 PCM 映射后，Q5 在一条 3.936 秒公开英文录音上完整出稿，全部 11 个参考词识别正确。Q8 同条回放和 Q5 另一条回放均触发内存压力保护，完整配对和会议交付待测。 [权重转换](EVALUATION.md#local-whisper-turbo-q8-to-q5-conversion-2026-12-17) · [回放记录](EVALUATION.md#whisper-turbo-q5-after-mapped-preprocessing-2026-12-17)

段落原音可用单条仓库命令导出。禁网 MCP stdio 读取 S1 段落引用后，导出的 160,480 个 PCM 采样与原录音对应区间一致。七项真实 FFmpeg 测试通过。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-段落原音导出)

共享文件任务可在 CLI 和 MCP 指定录音语言。禁网跨入口验证了语言、术语和说话人选项在重试后保留，旧任务继续使用自动语言识别。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-共享文件任务指定语言)

CLI 和 MCP 已能查询运行中文件的转写及复核窗口进度。禁网联调使用公开录音、真实 VAD 和可取消解码替身，验证了跨入口查询、取消和重试。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-cli-和-mcp-文件任务进度)

桌面文件转写已消费与 CLI 和 MCP 一致的结构化进度，复核计数以实际待复核窗口为分母。48 项 Swift 测试、17 项 CTest 和原生流式探针通过，探针使用解码替身。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-桌面共享文件任务进度)

桌面文件转写会显示共享任务的失败原因及下一步。缺模型与缺 FFmpeg 已在禁网桌面包中验证，原音保留且没有成稿。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-桌面文件任务故障提示)

原音目录不可写时，桌面保留可阅读、可回听的成稿，并提供另存入口。已验证只读目录显示、另选位置的文件写入和旧稿保护。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-只读目录的桌面稿件交付)

文件转写在预处理后释放全长 PCM，转写及复核按窗读取。10 分钟合成探针的解码阶段少占约 36.4 MB 堆内存。75.48 秒公开录音的采样、稿件和时间戳与对照一致，探针使用解码替身。真实模型及 60、120 分钟交付性能待测。 [研究记录](EVALUATION.md#reading-file-pcm-by-decode-window-2026-12-17)

macOS 文件流程已接入只读 PCM 映射，供两次 VAD 和说话人处理使用。60 分钟拼接录音的第二遍 VAD 结束时，物理内存占用从 255.0 MB 降至 23.9 MB，两版的各窗采样哈希和段落一致。公开短录音的实际说话人输出一致，两组使用解码替身。真实 Whisper 对照仍在初始化后触发本机内存压力保护。 [研究记录](EVALUATION.md#mapped-pcm-in-the-macos-file-pipeline-2026-12-17)

文件任务的工作进程被强制结束后，控制器可清理该任务的中间 WAV。禁网故障注入已复现和验证，原音保留，取消状态可查。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-强制取消清理中间-wav)

已完成的文件任务可通过 CLI 和 MCP 导出 SRT、WebVTT。禁网复用真实转写稿验证了跨入口字节一致性及字幕时间。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-已完成任务的字幕交付)

Agent 可通过 MCP 直接取得已完成任务的段落原音。禁网验证中，返回 WAV 与 CLI 截取产物和原录音对应采样一致。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-mcp-文件任务原音)

Agent 可对已完成任务显式发起本机纠错并取得独立校对稿。真实 Swift 与模拟本机服务的成功和故障回退已验证。真实模型加载触发本机内存压力保护，纠错收益与长稿耗时待测。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-agent-本机纠错开关)

AGT-01 十项开发回放中，七项取得实测证据，术语识别、真实模型纠错和长任务窗口进度取得部分证据。Q5 完成普通文件和中断后重试，原生 60 分钟拼接录音在 VAD 阶段跨入口取消后 3.16 秒退出。独立 Agent 仅凭公开说明的验收待执行。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-agt-01-十项操作回放)

60 分钟拼接录音的真实 VAD 回放中，CLI 进度流、CLI 查询和 MCP 查询都报告准备阶段。从 MCP 取消后 3.18 秒退出并清理暂存。桌面显示「正在准备录音」，55 项 Swift 测试通过。真实长录音的窗口进度和完整成稿待测。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-长录音准备状态和跨入口取消)

真实 Whisper Q5 在 ASCEND 16.25 秒混说片段完成配对。加术语提示前后的正文相同，均命中 4/4，CER 为 10.75%。提示收益需要在无提示基线漏识别的样本上另测。 [术语研究](EVALUATION.md#mixed-language-terminology-control-on-ascend-2026-12-17)

本机纠错新增币种和星期校验，听写与会议稿共用，Swift 55 项通过。Qwen3 0.6B Q4 启用 Metal Flash Attention 与 Q8 KV 缓存后，在一次真实 MCP 短稿校对中耗时 0.906 秒并保留原稿和引用。实验模板消除了 12 条听写响应中的推理标记，会议响应通过结构校验。固定 12 段混说对照的 CER 维持 10.59%，纠错收益 0%，低于 20% 目标。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-qwen3-q4-本机纠错实测) · [模型研究](EVALUATION.md#qwen3-06b-q4-correction-candidate-2026-12-17)

桌面、CLI、MCP 已共享实际说话人分析进度。75.48 秒公开录音的真实模型回放处理 16 个说话人分析块和 4 个转写窗口并交稿。60 分钟拼接录音的旧候选回放在 486.48 秒取消时完成 86/167 个转写窗口，超过 360 秒目标。本轮验证长录音真实进度和取消，完整交付仍待提速后验证。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-60-分钟真实模型回放)

Apple Silicon 的默认说话人分析改为 4 线程。26 分钟 AliMeeting 的说话人分析从 73.20 秒降到 52.92 秒，461 个区间与标签一致，DER 为 35.20%。75.48 秒 ASCEND 的新旧交付 JSON 一致。Whisper 编码器 Flash Attention 的两条真实短录音开发对照提速 13%–15%，转写和时间戳有变化，仍在实验。 [说话人分析](EVALUATION.md#apple-silicon-speaker-analysis-threads-2026-12-17) · [编码器对照](EVALUATION.md#encoder-only-flash-attention-paired-q5-screen-2026-12-17)

4 线程候选在禁网环境完整交付 60 分钟 ASCEND 拼接录音，耗时 748.31 秒，超出 360 秒目标 388.31 秒。产出 929 段并保留原音引用。167 个转写窗口触发了 98 次重试，其中 69 次在首轮进行，29 次在后续复核阶段进行。 [交付记录](04-testing/03-acceptance-records.md#2026-12-17-60-分钟拼接录音完整交付)

Apple Silicon 默认构建已接入 Whisper 自动语言识别的首窗编码复用。8 组短文件实验和 60 分钟拼接录音的交付 JSON 与基线逐字节一致。长录音配对耗时从 748.31 秒降到 580.96 秒，仍高于 360 秒目标。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-语言检测编码复用的-60-分钟配对) · [实验记录](EVALUATION.md#reusing-whispers-language-detection-encoding-2026-12-17)

Apple Silicon 的文件转写已接入同窗重试的编码复用。60 分钟拼接录音中的 69 次首轮重试均命中复用，完整交付从 580.96 秒降到 525.88 秒，稿件逐字节一致。距 360 秒目标仍差 165.88 秒。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-同窗重试编码复用的-60-分钟配对) · [实验记录](EVALUATION.md#reusing-whisper-encoding-for-immediate-retries-2026-12-17)

六条 ASCEND 标注录音上，三束重试比五束少 18 处整稿字符错误和 8 处英文词错误，累计交付用时从 68.69 秒降至 60.53 秒。跳过延迟复核会失去一处有效纠错。另测的两种温度回退策略未观察到提速。默认策略待整场会议配对验证。 [实验记录](EVALUATION.md#follow-up-with-accepted-reviews) · [温度实验](EVALUATION.md#whisper-temperature-fallback-step)

同策略的 60 分钟分阶段回放用时 503.29 秒，稿件逐字节一致。扣去 87.04 秒重试调用仍超过 360 秒目标 56.25 秒，首轮解码和预处理仍是交付时限的优化重点。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-60-分钟文件转写分阶段计时)

沿用两处编码复用后，Flash Attention 在七条混说录音上减少 306 处字符错误，首轮累计少用 3.61 秒，但延迟复核使完整交付累计慢 2.73 秒。单线程 Silero 在 60 分钟原始 PCM 的单次检测中约快 0.9 秒，六次检测的 632 个区间一致。当前继续用完整会议验证解码策略。 [编码器实验](EVALUATION.md#encoder-flash-attention-with-both-reuse-paths-2026-12-17) · [VAD 实验](EVALUATION.md#silero-cpu-thread-count-on-one-hour-of-pcm-2026-12-17)

26 分钟真实远场会议上，Flash Attention 与三束重试合用将交付用时从 280.82 秒降至 240.97 秒，CER 从 54.79% 降至 54.65%，最终稿 DER 从 63.79% 升至 64.63%。原始说话人 DER 为 35.16%，稿件漏标说话人时间占比超过 60%。两个候选均未达到困难会议质量目标。 [会议配对](EVALUATION.md#flash-attention-and-three-beam-retry-on-a-complete-meeting-2026-12-17)

混元 HY-MT1.5 1.8B Q4 完成十条双向短句的本机禁网筛查。首条含模型加载耗时 2.215 秒，余下九条请求中位 0.343 秒。原预算例句的金额、币种和未批准状态得到保留，车辆载重句仍遗漏术语含义。模型采用限制地域的许可，目前用于本机研究。实时音频链路和长会验收待测。 [模型研究](EVALUATION.md#hy-mt15-18b-bilingual-translation-screen-2026-12-17)

修复被拒绝的复核候选使文件 JSON 无法解析的问题。26 分钟远场录音重跑后可严格按 UTF-8 读取，478 个交付段落与修复前一致。旧任务的 JSON 读取提示重试，实测仍可导出字幕。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-文件稿件诊断-utf-8)

混元模型在一条英文原速音频回放中，冷启动错过译文截止时间。预加载后，句末稿和最终稿送到翻译队列后分别用 0.813 秒和 0.208 秒出译文。首译添加了原文没有的“来解决问题”，稳定译文消除了该错误。真实麦克风和长会未验证。 [音频回放](EVALUATION.md#hunyuan-with-paced-audio-and-the-live-translation-queue)

Whisper 按窗口长度缩短编码上下文，在五条混说录音上交付的 JSON 逐字段一致，累计耗时为 48.07 秒，基线为 48.01 秒。沿用默认上下文。 [上下文研究](EVALUATION.md#whisper-duration-bucketed-encoder-context-2026-12-17)

120 分钟拼接录音禁网交付 1,862 段，用时 939.24 秒，超过 900 秒目标 39.24 秒。新增完整交付 Benchmark 将计时延伸至取稿和 JSON 校验。58.46 秒真实模型回放用时 8.803 秒，稿件与对照逐字节一致。 [验收记录](04-testing/03-acceptance-records.md#2026-12-17-120-分钟拼接录音完整交付) · [执行方法](04-testing/04-benchmark.md#macos-文件完整交付计时)
