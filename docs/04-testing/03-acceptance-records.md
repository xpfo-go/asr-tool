# 验收记录

## 2026-12-17 文件稿件诊断 UTF-8

三束重试候选在 26 分钟 AliMeeting 远场录音上生成了无效 UTF-8。错误位于第 8 条被拒绝复核的 `candidate_text`，旧 CLI 返回成功，但严格 UTF-8 读取整份 JSON 失败。回归测试先复现立即重试、后续复核及失败首稿可能写出无效诊断文本，并构造了含相同缺陷的旧任务库。

修复后，解码器返回的无效诊断文本以空字符串交付，文件任务在发布前检查编码。从旧任务读 JSON 会报错并提示重试，同一旧任务可取回 802 条编码有效的 SRT 字幕。18 项 CTest 通过。

同一三束实验配置在 M2 Pro 禁网重跑完整录音，250.33 秒后经 `task result` 取回可严格解析的 JSON。与旧稿逐字段对比，只有被拒绝候选的诊断文本被清空，478 个交付段落、时间和说话人归属一致。脚本 `verify-beam3-fixed.py`、两代稿件和日志位于 `.cache/evaluation/retry-policy-20261217/`。该配置仍用于实验。 [接口契约](../03-design/01-runtime-contracts.md#macos-文件任务)


## 2026-12-17 JSON 段落原音边界

JSON 发布前会以导出时长的毫秒精度检查各段结束时间，越界时返回失败且不发布文件。回归测试先复现越界段落被保存，修复后覆盖越界拒绝、已有稿件保留以及末尾合法舍入。此检查位于共享输出入口，文件任务失败时不会发布稿件。

M2 Pro 禁网使用真实 Whisper 模型转写 75.48 秒 ASCEND 公开开发录音，JSON 的 3 个段落均在原音范围内，并按首段 1.10–18.66 秒截取出 WAV。真实 CLI 文件任务的查询、取消、重试及取稿回归通过，CTest 16 项通过。越界由测试构造，未在真实录音中观察到解码器产生该错误。本次未运行 MCP 端到端测试。
## 2026-12-17 桌面复核截止后的取消

桌面服务在停录后的一秒复核预算到期时定稿原文，并向正在运行的解码请求取消。M2 Pro 上通过真实服务入口、公开 S1 音频和本地模型注入每次最长六秒且可响应取消的复核延迟。修改前 `run_end` 到下一次 `ready` 为 8.469 秒，修改后为 0.009 秒，两个段落各定稿一次。测试使用禁网文件回放，慢复核由插桩注入。运行 `python3 tests/desktop_review_cancellation.py <构建目录> <模型目录> <S1路径>`，需要 arm64 macOS Unix Makefiles 构建的桌面服务和本地模型。

真实模型的正常禁网回放中，完整 S1 有两个 final 并保留关键句，提前停止一轮的停止到 `run_end` 为 1.010 秒，下一轮可就绪。停录排空故障回归及 15 项 CTest 通过。不可响应取消的适配器仍可能延迟下一轮，真实麦克风及各 Whisper 内部阶段的取消耗时仍待验证。

## 2026-12-17 桌面引擎错误后重试

Swift 进程测试用替身引擎发送 `ready` 和 `error` 后继续运行，模拟服务错误事件与进程退出之间的间隔。修改前收到错误时引擎仍被标记为运行且就绪。修改后收到错误时立即注销并终止旧进程，再通知界面；测试立即启动替代引擎，收到新的 `ready`，旧进程退出没有覆盖新状态或触发故障回调。测试通过 `swift test --package-path macos --skip-update`，全部 48 项 Swift 测试通过。

此验证使用替身子进程和真实 `EngineService`。桌面快捷键、真实麦克风以及错误发生后在界面中再次听写仍需按 DESK-05 实机验证。

## 2026-12-17 桌面服务停录排空故障

在 M2 Pro macOS 上使用真实桌面服务入口和本地模型，以替身采集器在 `STOP` 后的排空阶段注入识别回调故障。修改前服务继续发送 `capture_stopped`，修改后发送 `error` 并以状态码 1 退出，诊断包含故障原因。此测试覆盖服务协议及故障传播，采集故障由替身注入。运行 `python3 tests/desktop_capture_stop_failure.py <构建目录> <模型目录>`，需要 arm64 macOS Unix Makefiles 构建的桌面服务和本地模型。

真实模型禁网回放 S1，完整一轮有两个 final 并保留英文关键句。第二轮提前停止，最后音频位置为 2.56 秒，停止到 `run_end` 为 1.010 秒，同一进程随后可就绪并正常退出。15 项 CTest 通过。该回放使用文件输入，真实麦克风排空故障和桌面 UI 提示仍需验证。

## 2026-12-17 实时 CLI 识别回调故障分类

在 M2 Pro macOS 的真实 CLI 入口注入流式识别异常，替身采集器模拟工作线程捕获异常。修改前结束事件错误地报告 `capture_failed`。修改后标准输出和文件输出均报告 `transcription_failed`，退出码为 4。采集器启动失败的对照仍报告 `capture_failed`。采集实现记录第一个故障来自采集还是识别回调，空异常消息使用诊断文本。测试禁网并加载本机模型，异常和采集均由替身注入，未覆盖真实设备断开和真实采集线程故障。

CLI 与桌面服务目标均重新构建成功。可取消复核截止回归停止到结束事件为 1.004 秒、到进程退出为 1.578 秒，产生一次 final。15 项 CTest 通过。入口测试命令为 `python3 tests/live_cli_transcription_failure.py <构建目录> <模型目录>`，需要 arm64 macOS Unix Makefiles 构建和已准备的模型。

## 2026-12-17 实时 CLI 真实复核回放

在 M2 Pro、16 GB、macOS 15.4.1 上使用 `5f3afe3` 候选、Metal、Zipformer 和 Whisper large-v3-turbo Q8。测试替身将公开音频按 16 kHz 音频时钟以 160 毫秒一块送入真实 CLI，送完后发出停止信号。进程禁网，每轮重新加载模型，停止时间由替身发信号时记录，结束事件和进程退出由测试进程的单调时钟记录。系统内存压力始终为 1。此回放使用真实识别与复核，采集、停止信号和音频均由测试替身提供。

| 公开录音 | 次数 | 停止到 `run_end` | 停止到进程退出 | 结果 |
| --- | ---: | ---: | ---: | --- |
| S1，11 秒 | 3 | 0.929–0.979 秒 | 1.174–1.474 秒 | 每次两个 final，均在截止前完成复核。完整句子为 “And so, my fellow Americans, ask not what your country can do for you, ask what you can do for your country.” |
| ASCEND spk12-ses1 开发组，58.46 秒中英混说 | 1 | 1.010 秒 | 1.889 秒 | 七个 final 覆盖整段音频，最后一段按截止回退。端点原稿混合 CER 135/387，34.88%；最终稿 87/387，22.48%。最终英文词错误 22/65，33.85% |

同一 S1 的三次非实时快速送入回放均触发截止回退，停止到结束事件约 1.010 秒，进程退出为 1.604–1.610 秒。原稿将开头 “and so” 写成 “and saw”，按上述 22 词参考为 1/22 词错误；上一轮完整复核结果为 0/22。原速和快速送入是不同调度条件，此对照用于观察截止回退的质量代价。混说开发样本的结果高于目标 CER 10%，需要继续改进。真实麦克风、两小时运行与独立验收组仍待验证。

S1 音频 SHA-256 为 `59dfb9a4acb36fe2a2affc14bacbee2920ff435cb13cc314a08c13f66ba7860e`。ASCEND 音频和参考稿 SHA-256 分别为 `d27fbc2bd8d9bb2ba787620975fcd0f6a07ec8b25f78c4ae5e8d0aa5df6b94d7`、`153141e967c2384fffa8c7e138bdea0bb7e1115dee618a10efff6b7a88ff2759`。Whisper 权重 SHA-256 为 `317eb69c11673c9de1e1f0d459b253999804ec71ac4c23c17ecf5fbe24e259a1`。替身链接后的原速回放二进制 SHA-256 为 `4f04543c2d3d57ea75883f8cbc2ead0e429df1a50dbfa09a372e27d0d6c3de79`。三组原始事件、脚本和资源记录分别保存在 `.cache/evaluation/live-real-cancellation/`、`live-real-cancellation-paced/` 和 `live-real-cancellation-ascend/`。

## 2026-12-17 实时 CLI 复核截止时间

CLI 停止采音后为复核设置 1 秒预算。到期的段落以原稿和 `review_deadline` 发出一次 final，再发送 `run_end`，并通过解码器取消回调请求中止在途推理。新增单元测试验证实时样本的取消回调传递到解码器。

M2 Pro 禁网入口测试以替身采集器送入 1 秒静音并触发停止，同时注入 6 秒复核延迟。修改前等待约 6 秒才输出结束事件。修改后，模拟可响应取消的复核从停止到结束事件为 1.006 秒、到进程退出为 1.226 秒；模拟不可中断复核分别为 1.006 秒和 6.582 秒。两种情形各产生一次 final，结束事件之后没有新事件。实际 Whisper 推理被取消的耗时、真实麦克风停止到进程退出的分布以及不可中断适配器的隔离仍待验证。测试命令为 `python3 tests/live_cli_review_deadline.py <构建目录> <模型目录> <cooperative或uncooperative>`，需要 arm64 macOS Unix Makefiles 构建。

标准输出和文件输出另以公开 S1 回放，均有两个 final、保留关键句，文件以 `completed` 结束，目标文件竞争对照保留原文件。麦克风启动失败回归及 15 项 CTest 通过。实验日志在 `.cache/evaluation/live-cli-deadline-*.log` 和 `.cache/evaluation/live-cli-deadline-normal/`。

## 2026-12-17 实时 CLI 采集启动失败

在 M2 Pro macOS 上，用替身采集器让实际 CLI 入口的 `start()` 返回失败。修改前回归测试只收到 `run_start`，修改后标准输出和 `-o` 文件均依次给出 `run_start`、`run_end`，结束状态为 `failed`、错误为 `capture_failed`，退出码为 4。测试使用真实本地识别模型，禁网运行，采集失败由替身注入。入口测试需要 arm64 macOS 的 Unix Makefiles 构建、更新后的 `asr_tool` 目标及已准备的模型目录，运行 `python3 tests/live_cli_start_failure.py <构建目录> <模型目录>`。

同一候选以替身采集器回放哈希为 `59dfb9a4acb36fe2a2affc14bacbee2920ff435cb13cc314a08c13f66ba7860e` 的公开 S1 音频，标准输出和文件输出各产生两个 final，文件结束状态为 `completed`，关键句保留。并发创建目标文件的对照保留原文件。15 项 CTest 通过。真实麦克风权限失败和设备断开仍待实机验证。

## 2026-12-17 实时 CLI 结束状态

实时 CLI 的 `run_end` 增加 `status`，采集、转写或复核失败时增加 `error` 类型。测试先因结束状态接口缺失而失败，随后覆盖完成及三类失败的 JSONL 编码。CLI 重新构建，15 项 CTest 通过。多项失败以首先发生的类型作为结束事件的错误，日志仍记录后续失败。输出关闭失败通过进程退出码报告。

本轮未启动真实麦克风或在运行中的 CLI 注入采集故障。结束事件的故障类型由序列化测试验证，实机 `LIVE-01` 仍待执行。

## 2026-12-17 本地纠错推理标记

Qwen3 0.6B 历史实测的听写候选曾把 `<think>` 标记写入交付文本。使用该原稿和候选建立回归，修复前听写和会议共用的轻校正规则均错误采纳，修复后拒绝新增的推理标记并保留原稿。原文已有的同一标记可以保留。Swift 全套 47 项测试通过。

将此前同一组 12 条真实模型候选通过当前 `Transcript.correct` 重新回放，12 条均保留原稿，交付文本没有新插入的 `<think>`。回放程序和结果位于 `.cache/evaluation/macos-reasoning-tag-regression/`。这次没有重跑模型，不能据此判断模型纠错收益或真实设备时延。

## 2026-12-17 解码文本 UTF-8 校验

模拟解码器返回与 token 拼接一致但包含不完整 UTF-8 的首稿时，旧实现成功返回却丢失文字，回归测试先复现该问题。修复后首稿返回失败，重试候选保留原稿并标记复核。测试还覆盖跨 token 的完整中文、过长编码、代理码点和超出 Unicode 范围的编码。15 项 CTest 通过。

在禁网环境用默认 Whisper 转写同一条 75.48 秒 ASCEND 开发录音，完整 JSON 与上一轮逐字段一致。CLI SHA-256 为 `e46c80ff1c73b062310f9d32815f19abc20cc6563551d9fa1a04b94f902d7c3e`，日志和输出位于 `.cache/evaluation/macos-utf8-contract-regression/`。异常输入使用模拟解码器验证，该录音用于正常路径回归。

## 2026-12-17 重试运行时异常回退

模拟解码器在可选重试中抛出运行时异常时，文件转写保留完整首稿，记录告警和 `decode_failed` 诊断，相关片段标记 `decode_retry_failed` 待复核。测试覆盖普通重试、局部重试、无可用首稿和取消传播。无可用首稿时任务失败并保留错误信息。普通重试的回归先复现任务失败，修复后通过。

重新构建 CLI 后，在禁网环境用默认 Whisper 和说话人配置转写同一条 75.48 秒 ASCEND 开发录音，完整 JSON 与上一轮对照逐字段一致。二进制 SHA-256 为 `d3abef5051158d0ab158c36e0e63f18bb8b1f54f75239b69d91c0a6653308dff`。结果和日志保存在 `.cache/evaluation/macos-retry-exception-regression/`。15 项 CTest 通过。真实录音验证正常路径，异常路径由模拟解码器验证。

## 2026-12-17 重试失败回退

首轮结果完整而重试结果的文本与时间片段不一致时，保留首轮稿件，段落标记待复核，解码诊断记录 `inconsistent_decode`。首轮失败且重试不完整时，任务返回失败。首轮失败且重试完整时，允许重试恢复任务。模拟解码器测试覆盖上述情况及文件转写中的局部重试。测试先复现旧行为导致任务失败，再验证修复。

使用 CMake 的 `asr_tool` 目标重新编译 CLI 后，在禁网环境以默认 Whisper 任务重跑同一条 75.48 秒 ASCEND 开发录音，完整 JSON 与既有对照逐字段一致。CLI 二进制 SHA-256 为 `e405537a6bf1ff7c9a6aec40afae2840123f12645ba1f68d09a94a7005d5a896`，耗时 16.23 秒，采样进程树 RSS 峰值 1,274,249,216 字节，系统内存压力峰值为 1。运行期间有轻量测试编译，耗时仅供参考。日志、资源数据和结果保存在 `.cache/evaluation/macos-retry-fallback-whisper/`。

## 2026-12-17 解码文本完整性

共享文件转写流程要求成功解码结果的时间片段拼接后与返回文本完全一致。首轮结果不一致时，任务返回失败及错误信息，避免文本被静默丢弃。重试结果不一致时的回退行为见上方后续记录。空文本和空片段仍可成功返回。模拟解码器测试先复现了文字缺少时间片段却返回成功的问题，修复后覆盖首轮、重试和空结果。

同一 75.48 秒 ASCEND 开发录音在禁网环境重跑 FireRed，完整 JSON 与修改前结果逐字段一致，耗时 30.48 秒、采样进程树峰值 RSS 1,976,729,600 字节，系统内存压力峰值为 1，资源数据和日志位于 `.cache/evaluation/macos-decoder-text-contract/`。该轮记录的 Whisper 二进制未正确重编译，故撤销该轮 Whisper 回归结论，后续重新构建与验证见上方记录。此检查验证文本与片段的对应关系，时间定位准确性仍需另行验证。

## 2026-12-17 自动语言检测取消

Whisper 自动语言流程在音频特征计算和语言检测结束后检查取消。特征计算期间收到取消后不再启动语言检测，两个阶段返回失败时也优先传播已收到的取消。替身测试先复现问题，再覆盖两个阶段成功或失败时的取消及普通失败。完整构建和 17 项 CTest 通过。

禁网使用真实 Whisper Metal 对 20 秒公开音频执行三次自动语言取消探针，请求到返回为 587、375、71 毫秒，取消时刻分别为进入解码后 100、300、600 毫秒。相同音频和测量方法的此前单次结果为 589、397、69 毫秒，样本不足以评估时延变化，底层单次计算仍须完成。75.48 秒公开录音以相同的自动语言及说话人配置回归，完整 JSON 与基线一致。日志和资源记录在 `.cache/evaluation/whisper-preparation-cancel/`，CLI SHA-256 为 `8fd686312e7970574932b1cdd7b2e60af6af49354747f00f81650ca6c83a695e`，真实麦克风停止时延仍待验证。

## 2026-12-17 解码器时间边界

共享转写流程复用已有时间修复逻辑，处理模型返回的非有限、重叠或越界时间，并将修复后的文本标记为近似时间。模拟解码器先复现 NaN 时间造成文字丢失，再验证修复及不可修复结果的处理。该轮新增检查误拒绝了可合并到前一片段的零时长尾部，修复见下方记录。完整构建及 16 项 CTest 通过。

禁网重跑 75.48 秒 ASCEND 开发录音，默认 Whisper 的完整 JSON 与前一版逐字段一致，FireRed 评测适配器的完整 JSON 与此前结果逐字段一致。FireRed 采样进程树峰值 RSS 为 1,975,959,552 字节，内存压力峰值为 1。Whisper 二进制 SHA-256 为 `d2b7ecd13eb15a178a4bd994e32b3d7c34e0a524cdf5c7e55511b86e463860f4`，FireRed 为 `20da1e66b5f4a7512bc2f111c4dc865ba0aa8d56102f026379606bb84bb8a092`。日志和结果位于 `.cache/evaluation/decoder-timing-whisper/` 和 `.cache/evaluation/decoder-timing-firered/`。时间异常使用模拟适配器验证，真实模型验证覆盖正常输出，跨会议时间精度仍待评测。

### 尾部时间回归修复

上一轮检查会将录音窗口末尾多个零时长 token 判作无效，尽管已有组装逻辑可以把它们附加到前一片段。新增共享转写回归先失败，再放行有前置时间区间的窗口末尾零时长 token。首稿和选中的重试均保留完整尾部文字并标记复核。完整构建及 16 项 CTest 通过，新增多个尾部 token 后相关两项测试重跑通过。

禁网使用默认 Whisper 重跑三条 3.52–6.52 秒远场重叠会议片段，完整 JSON 与各自既有结果逐字段一致，日志和资源记录位于 `.cache/evaluation/decoder-tail-meeting-clips/`。CLI SHA-256 为 `3ba5fd400c5f3650f7da7a8c82450eabd08ad560f7d717da8b08cabb59e620bd`。完整 R8001 回归在说话人分析 50% 时因本机内存压力升至 2 被评测器中止，日志和模型清单位于 `.cache/evaluation/decoder-timing-tail-r8001-full-dev/`。完整会议结果待重新验证。

### 空文本 token

模拟解码器输出的首尾空文本 token 曾产生空段落，首个 token 为空时还可能读取空字符串末尾。组装前过滤空文本 token 后，首尾、词中和全空输入均保留预期文字及段落。回归测试先失败，修复后通过。完整构建及 16 项 CTest 通过，增加全空用例后相关测试再次通过。该构建目录运行测试需要将本机 sherpa 动态库目录加入 `DYLD_LIBRARY_PATH`，直接运行有三项因找不到动态库而无法启动。

禁网使用默认 Whisper 重跑上述三条远场片段，完整 JSON 与上一版逐字段一致。日志和输出位于 `.cache/evaluation/empty-token-regression/`，CLI SHA-256 为 `2babc9c43fc8e4d3ddfe795183ac70661fb937297eb0a65f3cdce07540e58237`。空 token 行为由模拟数据验证，真实模型覆盖正常路径。

## 2026-12-17 FireRed 真实模型注入验证

macOS 评测程序通过 `SpeechDecoder` 将 FireRed AED int8 接入现有文件转写流程。模型文件在推理前后核验指纹，解码达到已知 token 预算时拒绝输出，术语参数不被接受。75.48 秒 ASCEND 开发录音在禁网下生成 4 个窗口段落，均标记近似时间和缺失置信度。此程序不进入正常 CLI、桌面或 MCP。 [研究与对照](../EVALUATION.md#firered-aed-through-the-shared-transcription-flow-2026-12-17)

同一录音关闭说话人分析后，FireRed 的 CER 为 64/419（15.27%），Whisper 的 CER 为 250/419（59.67%）。此前记录的空格切词 WER 不适用于这段中英混合语音，CER 也无法衡量缺失的英文词间空格。模型、硬件执行方式、提示历史和重试策略不同，耗时包含不同入口开销。FireRed 存在英文词粘连，近似时间仅定位整个窗口。单一开发样本不足以证明目标达成。真实 FireRed 首次运行因系统内存压力升高中止，单独重试的内存压力峰值为 1。

15 项 C++ 测试通过，包含预算边界、缺失评分与解码策略输出。错误模型和附加术语参数被拒绝且未产生稿件。Whisper 默认任务的完整 JSON 与此前基线一致。

## 2026-12-17 解码器注入与缺失评分

文件转写可注入实现 `SpeechDecoder` 的模型适配器。模拟解码器通过同一转写入口返回无分数结果，文本保留并标记缺失置信度；重复片段触发重试时，双方评分均缺失的候选不会凭分数增益替换原稿。JSON 对缺失候选评分输出 `null`，原有非有限数拒绝检查保留。新增测试先因缺少接口编译失败，再完成实现。C++ 全套 14 项通过，CLI、桌面 helper、实时回放和 VAD 转写候选均构建成功。

同一 M2 Pro 在禁网环境用 Whisper 重跑 75.48 秒公开 ASCEND 录音，完整 JSON 与上一轮逐字段一致。二进制 SHA-256 为 `172e79d24d1944acd950f8ac5df0b6ca2179b3dcea1059076a0db663ed057ccd`，耗时 16.81 秒，进程树采样 RSS 峰值 1,236,008,960 字节，内存压力峰值 1。日志、结果和资源数据位于 `.cache/evaluation/macos-decoder-contract-regression/`。

本次注入验证使用模拟解码器，后续 FireRed 评测程序已验证真实模型通过同一流程。术语能力、细粒度时间定位和资源表现仍待改进。单条回归不证明识别率或整体验收达标。

## 2026-12-17 缺失置信度契约

段落置信度缺失时输出 JSON `null`、设置 `needs_review` 和 `confidence_unavailable`。单元测试区分 `null` 与数值零，并检查非有限数仍被拒绝。实时复核代码遇到缺失置信度时不采纳候选。Swift 和 MCP 的手工 JSON 样本验证两者可读取包含 `null` 的源稿。Swift 46 项和 MCP stdio 3 项测试通过，MCP SDK 在测试中发出 Pydantic 前向引用警告。这些测试未验证诊断的展示。

M2 Pro、macOS 15.4.1 上，默认 CLI 在禁网环境对 75.48 秒公开 ASCEND 录音重跑，完整 JSON 与上一基线逐字段一致。候选二进制 SHA-256 为 `107b14645a289346acd0350cf66a253bf7ef2c9728f06075bbec2f5e661e4841`，耗时 16.45 秒，采样进程树 RSS 峰值 1,257,308,160 字节，系统内存压力峰值 1。日志、资源数据和结果位于 `.cache/evaluation/macos-missing-confidence-regression/`。C++ 13 项及 Swift 46 项测试通过。原测试目录因上次失败残留文件导致首次运行失败，隔离保留残留目录后全套通过。

当时 Whisper 解码结果和候选评分仍要求数值置信度，后续解码器注入迭代已扩展该契约。FireRed 的时间戳与术语能力仍待解决。MCP 与桌面只读取段落正文等字段，尚不向用户暴露该诊断。本次样本和单元测试不代表第二个真实 ASR 已接入。

2026-12-16 已更新目标态验收与 Benchmark 方法。会议稿、Agent、本地快速纠错、实时双语字幕及适配器替换的目标用例待候选执行。以下记录对应当时的版本和环境。 [目标体验用例](02-test-cases.md#目标体验用例) · [Benchmark](04-benchmark.md)

## 2026-12-16 macOS 纠错切片

| 用例 | 结果 | 依据 |
| --- | --- | --- |
| NET-03、COR-01 子项 | Swift 规则回归通过 | 红灯确认听写和文件校对会误采纳候选。两条链路改用同一轻校对规则后，28 个失败断言转绿。覆盖中文金额和大写数字、日期、百分比、英文否定和缩写、大幅改写，另有术语修复和全角数字正例。目标态纠错净收益仍待完整样本 |
| COR-02 子项 | 回环适配器与模拟传输测试通过 | 关闭与本机模式均不查找外部配置，本机请求只发到回环且无授权头。模拟响应校验保留会议段落顺序、时间、说话人与重叠。Swift 全套共 29 项通过。界面已检查原生关闭态渲染，真实麦克风和超时回退的端到端验收待执行 |
| REPLAY-01 子项 | C++ 音频诊断回归通过 | `1bffba6` 将解码诊断移到 stderr。原版新回归因 stdout 有普通日志失败，修复后同一夹具通过。实际 helper 候选回放待原生依赖就绪 |

### 本机快速纠错实验

在 M2 Pro、16 GB、macOS 15.4.1，使用 Ollama 0.11.8 与已缓存 Gemma 3 4B。隔离服务绑定回环地址，输入为合成文本。直接调用本地聊天接口，温度 0。冷启动首条 19.512 秒，其中载入 18.952 秒，未去除语气词。后续 5 条接口耗时 0.357 至 0.558 秒，修正了「空车载动」与混说术语示例，保留了已有的否定、日期及金额。此处计模型返回，应用仍需通过候选规则。 [Ollama 模型资料](https://ollama.com/library/gemma3)

实际 Swift 适配器的听写请求在暖态约 0.56 秒修正「空车载动」。会议接口使用 JSON schema 后能读取段落，单段实验保留原文。此前自由形式响应出现 Markdown 代码块。短提示词与结构化响应已用于本机路径。模型冷启明显超过实时听写目标，下一轮用预热与更小模型做同条件对照，分别统计端到端时延、真实改对率和误改率。

## 2026-12-16 macOS 候选构建与公开回放

M2 Pro、16 GB、macOS 15.4.1。候选构建自 `1bffba6` 上的桌面工作区，源码随后记录于 `1871623`。模型为 Whisper large-v3-turbo Q8、Silero VAD、Zipformer 中英流式模型。Sherpa-ONNX v1.13.8 静态归档通过本机代理下载，SHA-256 与上游发布值 `3d7f9b8a496694af13d9802c33b8133231e397bdef302f543d19468765e83136` 一致。

| 用例 | 结果 | 依据 |
| --- | --- | --- |
| BUILD-01/02 本机 | 通过 | CLI 与 helper 以 Release 构建。10 项 CTest、31 项 Swift 和 61 项 Python 评测工具测试通过，安装脚本回归和桌面包的严格本机签名检查通过。CI 已配置桌面验证，远程运行待核对 |
| CLI-01、CLI-02 公开音频子项 | 通过 | 禁止网络，S1 的 TXT、JSON、SRT、VTT 均可读取并含完整关键句。JSON 检测英语、时长 11 秒、区间有效、归属关闭。候选 CLI SHA-256 为 `92b0bb6db01b3dfa9ff1f046ec188e874469780682ae8a512ef2ad91e357ebe2` |
| REPLAY-01 | 通过 | 包内 helper SHA-256 为 `5bb4a38d2e297bde159aad6d6cab011b58da68ca5d0ca13242511af699f92b9a`。同进程完整与中途停止两轮均为纯 JSONL。完整轮有 2 个 final，含关键句。中止轮最晚事件结束点 2.56 秒。随后下一轮 ready，QUIT 退出 0 |
| FILE-01 保存子项 | 通过 | 桌面候选使用 S1 副本，旧稿与原录音保留，交付 `public.asr-2.txt`。并发测试先复现 12 次保存只产生 2 份文件，改用独占原子发布后产生 12 份完整稿，悬空链接也保留。S4 场景仍待执行 |
| AGT-02 文字冒烟 | 通过 | App 导出的正文与 CLI JSON 的英文词序相同。桌面运行使用 Core ML，CLI 对照用 Metal。此次只比较文字，稳定稿件 ID、段落级引用和归属一致性仍待实现及验证 |

同一 11 秒 S1 的 helper 试跑中，Core ML 到 ready 为 41.94 秒（包内）和 42.15 秒（禁网原生构建），Metal 试跑为 9.13 秒（包内，禁网，以隔离模型目录省略 Core ML 编码器）。包内 Core ML 与 Metal 的完整回放分别为 11.67 秒、12.27 秒，STOP 到 run_end 为 1.15 秒、1.43 秒。Core ML 进程采样停在模型载入。两次包内回放都保留关键句。该对照采用单条公开英文音频，保留现有默认后端，真实听写、中文质量与冷暖启动分布仍需分别测量。

## 2026-12-16 桌面与 CLI 会议段落

- **AGT-02 公开文件子项通过。** M2 Pro、16 GB、macOS 15.4.1，禁网，S1，Whisper large-v3-turbo Q8 使用 Metal，归属使用 ERes2Net，纠错关闭。签名候选 App 的文件回放与包内 CLI JSON 逐段核对。7 个段落的正文、显示起始时间和归属标签一致，JSON 段落 ID 连续，毫秒区间均在原音范围内。完整关键句和原音哈希均保留。App SHA-256 为 `8657c587626fa8b49d9190e0952afa369c988b10a2bd2cbbcbbf44cc505f3500`，包内 CLI 为 `96934213eb328d79c28169ba9aabae513fc65c781e32173181b4f9ed1fc4617f`。S1 是一人演说，回听和多人归属准确度仍待验收。
- **自动回归通过。** 先复现 CLI 缺少统一段落、Swift 忽略统一段落并接受越界输入。共用分段后，10 项 CTest、33 项 Swift 测试通过。新用例覆盖中英拼接、段落时间、归属未知、近似定位、越界及旧 JSON。
- **ASCEND 混说评测受阻。** 已用仓库锁定的两个 Parquet 校验并生成 18 组回放、586 条真实片段，时长 3,098 秒含回放间隔。独立评测选择 `ascend-*-mixed-acceptance` 的 7 组片段，用 Metal、关闭归属、禁网。首场运行时系统内存压力为 2，评测器终止任务，无新分数。`prepare --corpus ascend-mixed --download` 完成，恢复后可以用同一个模型目录和 `--acceptance --cases 'ascend-*-mixed-acceptance' --no-speakers --deny-network` 重跑。 [计分方法](04-benchmark.md) · [数据来源与命令](../EVALUATION.md)
- **ASCEND 复跑完成 2/7 组。** `ascend-spk17-ses1-mixed-acceptance` 和 `ascend-spk17-ses2-mixed-acceptance` 分别为 30.88% 和 53.82% CER，加权 41.90%（274 / 654），与混说目标 ≤10% 差 31.90 个百分点。第三组在 VAD 阶段因内存压力升至 2 被评测器终止。完成组的进程树峰值 RSS 约 1.08 GiB，采样口径不含驱动分配。两个计时来源不一致，本轮不报告速度。忽略目录 `.cache/evaluation/macos-shared-paragraphs-ascend-retry/` 保留报告、候选输出与日志。独立验收组保留用于复评，调整模型或流程用开发组比较。AMI 语料下载在 155 MiB 时超时，留下可续传的部分文件。

## 2026-12-16 CLI 导出保留已有稿件

CLI-03 与 UX-02 的保存项通过。S1 禁网转写时预置 `meeting.txt` 和悬空链接 `meeting-2.txt`，候选保存为 `meeting-3.txt`，保留完整关键句、原录音、旧稿和链接。显式 `-o` 命中旧稿时在推理前返回 4，发布时使用独占操作处理并发占用。10 项 CTest 通过，覆盖硬链接、悬空链接、连续重名及其他失败路径。本机 CLI SHA-256 为 `3ae3d066dd923625de2cc89ba9f67b5e8ea713a597682511f9ded5db45d6d228`。该验证覆盖文件转写，实时 JSONL 和其他平台另行验证。 [测试用例](02-test-cases.md)

### FireRed 中英混说对照准备

已在 macOS 构建开发候选 `firered_aed_gap_candidate`。选用 int8、1.5 秒停顿切窗、贪心解码。历史 ASCEND 开发集 CER 为 13.65%，同组 Whisper Turbo 历史分数为 24.34%。固定 FireRed 导出版本 `374cff185e952c40fcf2f6da972a3b6cf340608d`。官方镜像直连的整文件传输反复超时，使用本机 7890 代理连接镜像时 TLS 握手失败。已改用 HTTP Range 分片从镜像直连取齐两份权重。 [历史对照](../EVALUATION.md#native-aed-beam-experiment) · [权重来源与许可](../THIRD_PARTY.md)

| 文件 | 校验值 |
| --- | --- |
| `encoder.int8.onnx` | SHA-256 `54048d66b6e8f3c80ea7ce95efe794587b0fd81d7271651d0decd3803852ae82` |
| `decoder.int8.onnx` | SHA-256 `b840ce7196ae4a14d05ae84bbf56082b6b61ccec5610fda907dddbcea37354ff` |
| `tokens.txt` | Git blob `50ac9cbd43d638b58f875e90b118ad8c9be51718` |

编码器 SHA-256 `54048d66b6e8f3c80ea7ce95efe794587b0fd81d7271651d0decd3803852ae82`，解码器 SHA-256 `b840ce7196ae4a14d05ae84bbf56082b6b61ccec5610fda907dddbcea37354ff`，tokens SHA-256 `1bc613de2112d257e61a349c3e72d1b1a9cf19c33d3ca954197ad2171e5ea07b`。Range 下载脚本和逐块校验大小的下载分片保存在 `.cache/evaluation/firered-aed-download/`，已验证模型放在 `.cache/evaluation/firered-aed-int8-models/`。

当前源码重新构建的候选 SHA-256 为 `99724c587521c23e77ebf9b6d11459d057f59854223c501e20a6a66e9128a14e`。干净模型目录下的禁网复跑完成 `ascend-spk12-ses1`，CER 为 16.28%（63 / 387），与当轮 Whisper Metal 同组分数相同，用时 24.05 秒，采样峰值 RSS 为 1.96 GiB。报告、日志和清单保存在 `.cache/evaluation/macos-firered-spk12-ses1-current/`，清单 SHA-256 为 `32ea47c65db9641a5fb9067e18e761f72ad94703f3ed7bc61fb28598eebbd9f9`。

早期运行库上的完整当前候选复跑在 `ascend-spk12-ses2` 原生窗口 8/11 时，评测器观察到 macOS 内存压力升至 2 并终止。随后单组复跑 `ascend-spk20-ses2` 在 2/3 窗口被相同条件终止，均未发布不完整稿件。更新至隔离 ONNX Runtime 1.16 运行库后，当前源码候选已完成 ASCEND 11 组开发集复跑，资源与识别结果见本页“FireRed AED 线程数配对复跑”。

随后分别复跑 `ascend-spk12-ses2` 和 `ascend-spk12-ses3`，两次均因系统内存压力达到 2 停止，未生成分数。运行日志保存在 `.cache/evaluation/macos-firered-gap-fbac61f/`。后续实验需测量并控制候选自身的峰值内存。

评测器增加中止时的进程树 RSS、采样峰值和已运行时长，原有内存保护仍生效。62 项 Python 评测测试通过。用同一二进制和权重禁网复跑 `ascend-spk12-ses2`，在首个窗口完成前、运行 5.21 秒时触发压力级别 2。当时 RSS 为 657,375,232 字节，采样峰值为 1,670,283,264 字节。候选已打印模型元数据，未交付完整稿件，因此无 CER。采样峰值只覆盖本次中止前的进程树，无法由此确定系统压力来源或推算完整推理峰值。证据位于 `.cache/evaluation/macos-firered-memory-diagnostic-spk12-ses2/`，清单 SHA-256 为 `072c772cc3275f9896613846c0eabb8011d8a247b9270ba782f6300d4d9ae0f1`。

已存档的完整 11 组 FireRed gap 开发报告与当前 Metal 基线使用相同的 11 个参考哈希。历史 FireRed 得分为 13.65%（868 / 6361），峰值 RSS 1.95 GiB；当前 Whisper Metal 为 23.96%（1524 / 6361），峰值 RSS 1.18 GiB。

| 完整开发组记录 | CER | 总耗时 | 音频总时长 | 实时因子 | 进程树峰值 RSS |
| --- | ---: | ---: | ---: | ---: | ---: |
| 当前 Whisper Metal | 23.96% | 139.95 秒 | 1163.08 秒 | 0.120 | 1.18 GiB |
| 已存档 FireRed AED gap | 13.65% | 447.52 秒 | 1163.08 秒 | 0.385 | 1.95 GiB |

历史候选二进制 SHA-256 为 `68902df7b7b30b63f67738aa8977157b5c2b11139180ec40d1dc85bb99da956b`，评测清单 SHA-256 为 `3c83ee50b1dc8bc3414f2de7a92970eb5859fd7956a0626391ee89472982a2cc`。当前 Whisper CLI SHA-256 为 `b765b0f82c7c647bb3fd39cb9dd4cd03a2df088ca30ae432e161058baec596ef`，语言连续性配对清单 SHA-256 为 `19b7454fd0c3769b2b48c5e8b57a9d0b600c222f0c6d59c3f72610904835c772`。当前构建首组 CER 与 FireRed 历史值逐字得分一致。完整历史分项见 [模型评测](../EVALUATION.md#native-aed-beam-experiment)。当前源码候选已完成 11 组开发集重新评分，模型选择仍待独立验收样本验证。

## 2026-12-16 macOS 会议稿回听

MTG-02 的桌面回听子项已有验证。M2 Pro、16 GB、macOS 15.4.1，签名候选在禁网环境转写 S1，显示 7 个带时间戳的段落并保存全文。用 `--file-replay <S1> --replay-output <截图.png>` 复现。桌面程序 SHA-256 为 `7b66c4195fb01d83b63e467e09cd40a487c6773f6fb11f6afa5f641de9bc75ad`。

35 项 Swift 测试通过。新增测试用真实 WAV 和 AVPlayer 核对 0.500 秒定位、0.900 秒自然结束和同路径替换拒绝。桌面在转写前后核对源文件 SHA-256，回听前再次校验。当前支持 AVFoundation 可播放且时间轴从零开始的单音轨文件。界面已检查签名候选截图，实际鼠标点击、多人会议回听准确度、跨任务和 Agent 引用仍待验证。 [桌面使用](../../macos/README.md)

## 2026-12-16 macOS 原音指纹与 Agent 截取

MTG-02 和 AGT-02 的公开文件子项在 M2 Pro、macOS 15.4.1 上验证。禁网、Metal、ERes2Net、纠错关闭。CLI JSON 的 `source.sha256` 与 S1 原文件一致，桌面读取相同字段，导出逐段匹配 CLI 的 7 段。按公开说明取第 3 段，得到 4.290–5.550 秒对应的 1.260 秒 WAV。同一命令对末尾篡改一个字节的原音副本拒绝截取。同条件在两次音频解码之间改动测试素材，CLI 返回 4，输出路径未生成稿件。

10 项 CTest、36 项 Swift 测试通过。签名包内 App SHA-256 为 `b51f9dbcd89952c5b6f6b512de11641985d6b90f932554b33da36563fe26468a`，CLI 为 `b90a01a90246d679fee6812651c486c6457c3b5177a833a6f2f9b758af43d84e`。该证据覆盖调用方提供原录音的 macOS 单音轨用例。桌面稿件跨重启读取、多人会议回听及 API/MCP 待验收。 [字段与复现命令](../03-design/01-runtime-contracts.md#按段落截取原音)

## 2026-12-16 桌面会议稿跨进程重开

MTG-02 和 AGT-02 增加桌面稿件重开场景。在 M2 Pro、macOS 15.4.1 上用签名候选断网转写 S1，输出 `公开录音.asr.json` 和纯文本。将 JSON 和录音复制到新目录，退出进程后用 `--meeting-replay <JSON> --replay-output <截图.png>` 和空模型目录重开。新进程载入 7 个段落，界面显示原有起始时间与归属。按公开的 Agent 命令从搬迁后的同一份 JSON 截取第 3 段，得到 1.260 秒 WAV。

38 项 Swift 测试通过，覆盖原音文件名、指纹、定稿正文、区间精度、重叠状态、目录搬迁及非法路径和时间。最终包通过严格签名检查，App SHA-256 为 `a2344161674feea13b27e3b856121ddbfb391fdbcd37850320c2dcc480478f6f`。菜单按钮的鼠标操作与真实多人会议仍待执行。 [桌面操作](../../macos/README.md) · [Agent 复现命令](../03-design/01-runtime-contracts.md#按段落截取原音)

## 2026-12-16 双人开发对照与会议稿计分

用 ASCEND 开发组 `ascend-spk12-ses1-mixed-dev` 和 `ascend-spk20-ses2-mixed-dev` 的各前三个片段交替拼接。每段前加入 0.5 秒静音，复用原有人工逐字稿和说话人标注。成品为 16 kHz、单声道 PCM16，37.390 秒，SHA-256 `09ca493fe5f27e3a88b26cfdc5ebaa763ba1fdacddd61d99f15924596f78d9c5`。标注、报告和候选输出在 `.cache/evaluation/macos-two-speaker-control/`。

M2 Pro、macOS 15.4.1，禁网，Metal 和 ERes2Net，纠错关闭。包内 App SHA-256 为 `a2344161674feea13b27e3b856121ddbfb391fdbcd37850320c2dcc480478f6f`。桌面与 CLI 的原音指纹一致，归属未知统一解释为空值后，12 个段落逐段相同。

| 指标 | 实测 |
| --- | --- |
| 最终段落混合 CER | 10.59%（27 / 255） |
| 最终段落 DER | 8.93%，标注时长 34.390 秒，漏判 3.041 秒，错归 0 秒，虚报 0.031 秒 |
| 内部片段 DER | 10.21% |
| 声学时间线 DER | 5.07% |

该组为无重叠的开发拼接样本。正式多人会议仍需评分。AMI 下载重试时固定 Parquet 遇到 TLS 错误，官方单麦录音请求返回 503，标注压缩包续传超时。62 项 Python 评测测试通过，含内部归属满分但交付稿漏判一位说话人的用例。 [评分口径](04-benchmark.md#计分与计时)

## 2026-12-16 本机纠错的中英混说回归

M2 Pro、macOS 15.4.1、Ollama 0.11.8、Gemma 3 4B。用 37.390 秒双人开发对照产生的同一份 12 段原稿，分别调用实际 Swift 听写与会议校对适配器。探针只允许访问 Ollama 回环端口。听写逐段调用，无额外术语或前文，交付文本经过实际 `Transcript.correct`。会议使用同一稿件单批处理。测量含请求、响应解码及候选校验。

| 模式 | 混合 CER | 请求时间 |
| --- | --- | --- |
| 关闭纠错 | 10.59%（27 / 255） | — |
| 听写旧规则 | 13.33%（34 / 255） | 中位 0.316 秒，最大 0.732 秒 |
| 听写新规则 | 10.59%（27 / 255） | 中位 0.323 秒，最大 0.734 秒 |
| 会议新规则 | 10.59%（27 / 255） | 单批 5.267 秒 |

同一个 `bed time → 睡前时间` 候选在新规则下被拒绝，原稿保留。混合文本中的拉丁字母片段按顺序保护，允许大小写、间隔和标点调整，中文同音错字仍可修正。听写两轮各 12 次请求全部返回。38 项 Swift 测试通过。样本和参考见上一节双人开发对照，探针与候选明细保存在 `.cache/evaluation/macos-local-correction-mixed-control/`。本轮净收益 0%，距 COR-01 的 ≥20% 目标仍有差距。真实松键到稳定稿、60 分钟文件校对和完整误改率继续按验收用例测量。

## 2026-12-16 本机听写纠错等待上限

签名候选在 M2 Pro、macOS 15.4.1 用 Metal 回放 S1。应用只可访问回环端口。模拟纠错服务收到请求后等待 2.6 秒。候选在 1.8 秒的纠错预算到期时取消仍在运行的请求，两个请求均未改写输出，正文与关闭纠错时一致。停录确认到稳定稿分别为 1.911 秒和 1.624 秒。39 项 Swift 测试通过，覆盖到期边界和停录确认不能重置预算。候选 SHA-256 为 `7d691d46c9d6b1e4db449f8bd1255e1c63ec83fdecea1d5293d2fa3e92fb65b8`。回放脚本和两份诊断保存在 `.cache/evaluation/macos-correction-deadline/`。

真实快捷键从应用收到停止动作时计时，自动回放从收到停录确认时计时。纠错到期时如 ASR 仍在收尾，继续接收末尾原稿。此次回放未测真实麦克风、松键事件延迟和 P95。

## 2026-12-16 桌面停录后的音频复核

M2 Pro、macOS 15.4.1，禁网，Metal，Zipformer 与 Whisper large-v3-turbo Q8。每个输入和候选四轮，在同一 helper 进程内按采样速度回放，使用读取 JSONL 的单调时钟测量 `capture_stopped` 到 `run_end`。英文为 S1。中英混说为 ASCEND 开发组 `ascend-spk12-ses1-mixed-dev` 的 5.230–11.450 秒区间，样本 SHA-256 为 `35654cd56f8115089de81cb0b20d3ee8e4fb5edfa696849bd19c1c0db19d7259`。

| 输入 | 基线范围 | 候选范围 | 交付结果 |
| --- | --- | --- | --- |
| 6.22 秒中英混说 | 1.447–1.574 秒 | 1.002–1.010 秒 | 四轮正文逐字一致，基线复核均被拒，候选均按超时保留原稿 |
| 11 秒英文 | 0.858–0.894 秒 | 0.882–0.903 秒 | 四轮正文逐字一致，保留英文音频复核结果 |

候选给停录后的复核 1 秒。到期即交付流式原稿，正在执行的推理仍需退出后才开放下一轮采音。10 项 CTest 通过，包含在途与排队段落各只定稿一次、丢弃迟到复核的回归。REPLAY-01 完整播放和提前 STOP 通过，提前 STOP 到结束为 1.014 秒。候选 helper SHA-256 为 `0023fecf15aa51c1a11b329f82ba1fc25f2999d307c3f5a2e9621210d163d21b`。对照脚本和记录保存在 `.cache/evaluation/macos-live-review-deadline/`。真实松键、下一轮启动间隔和复核超时对更大样本的准确率影响待测。

## 2026-12-16 连续听写复用流式模型

M2 Pro、macOS 15.4.1，禁网，Metal、双语 Zipformer int8 和 Whisper large-v3-turbo Q8。用上一节同一段 6.22 秒混说音频，在同一 helper 进程内按采样速度回放五轮，收到 `run_end` 和下一次 `ready` 时读同一个单调时钟。基线为 `aeea222`，候选将流式模型权重常驻，每轮仍创建独立的解码流。

| helper | 出稿到下一次就绪范围 | 中位 |
| --- | --- | --- |
| 基线 | 1051–1331 毫秒 | 1063 毫秒 |
| 候选 | 441–462 毫秒 | 446 毫秒 |

两版十轮正文逐字一致，均因复核超时保留原稿。每轮从段落 1 开始，每个段落定稿一次。候选通过 10 项 CTest 和禁网 REPLAY-01，覆盖英文关键句、提前 STOP、下一次就绪及正常退出，提前 STOP 到结束为 1.010 秒。候选 helper SHA-256 为 `e14753a03d800a0b115b66462a92e33e71f78abd3687374d820d40c39757db97`。复现脚本及计时记录保存在 `.cache/evaluation/macos-live-turnover/`。复核线程仍需退出后才开放下一轮，实际松键时延和近讲准确率按 DCT-01 另测。

## 2026-12-16 ASCEND 独立混说基线

`5ab23ce` 的 CLI 在 M2 Pro、16 GB、macOS 15.4.1 上禁网完成七组独立混说回放。使用 Metal、Whisper large-v3-turbo Q8 与 Silero VAD，自动选语言，关闭说话人和文本纠错。对最终交付段落计分。

| 样本 | 混合 CER |
| --- | --- |
| `ascend-spk17-ses1` | 30.88% |
| `ascend-spk17-ses2` | 53.82% |
| `ascend-spk17-ses3` | 21.21% |
| `ascend-spk17-ses4` | 18.30% |
| `ascend-spk3-ses1` | 10.82% |
| `ascend-spk3-ses2` | 8.76% |
| `ascend-spk3-ses3` | 9.90% |
| 参考字符加权 | **14.84%（1428 / 9620）** |

距混说目标 ≤10% 差 4.84 个百分点。合计音频 1934.92 秒，七次任务耗时合计 195.91 秒，实时因子 0.101。两种时钟逐组一致，进程树采样峰值 1.19 GiB，系统内存压力全程为 1。样本由人工标注语料片段拼接，速度记录包含各次 CLI 启动与写入。真实会议的连续音频、归属与长文件耗时另行验证。

CLI SHA-256 为 `b765b0f82c7c647bb3fd39cb9dd4cd03a2df088ca30ae432e161058baec596ef`。配置、样本指纹和每组报告保存在 `.cache/evaluation/macos-ascend-holdout-5ab23ce/`，`manifest.json` SHA-256 为 `82b2ef13c1475c3321d4688ca7a0da0f40f898385f473e46d116ff355a02cbef`。FireRed 编码器续传至 70,318,213 字节后超时，已保留断点，暂缺同机候选分数。 [计分与时钟](04-benchmark.md#计分与计时)

### 转写语言对照

同一二进制与模型在禁网环境跑三组 ASCEND 开发集，每组依次使用 `auto`、`zh`、`en`。其余配置同上一节，按交付段落字符加权。

| 开发组 | 自动 | 中文 | 英文 |
| --- | --- | --- | --- |
| `ascend-spk12-ses1` | 16.28% | 19.12% | 124.03% |
| `ascend-spk7-ses2` | 44.35% | 49.72% | 44.35% |
| `ascend-spk20-ses2` | 22.65% | 22.65% | 24.60% |
| 加权 CER | 27.62%（290 / 1050） | 30.48%（320 / 1050） | 67.90%（713 / 1050） |

固定中文较自动快 6.02 秒，三组多 30 处字符错误。固定英文在第一组的编辑次数超过参考字符数，插入也计入错误。保留默认语言检测，后续在开发集比较按停顿切窗和双语模型。脚本、配置、输出和日志保存在 `.cache/evaluation/macos-ascend-language-probe/`。

### 停顿切窗对照

在同三组开发集上，固定模型、VAD 和自动语言检测。候选只改相邻语音区间的合并条件，其余窗口规则沿用基线。

| 两段语音间允许合并的最大停顿 | 加权混合 CER | 三组任务耗时 |
| --- | --- | --- |
| 4 秒（基线） | 27.62%（290 / 1050） | 19.98 秒 |
| 1.5 秒 | 27.62%（290 / 1050） | 20.17 秒 |
| 0.75 秒 | 30.48%（320 / 1050） | 31.24 秒 |

0.75 秒在 `ascend-spk7-ses2` 少 1 处错误，另两组共多 31 处。保留 4 秒默认值。九次禁网运行的计时时钟一致，系统内存压力为 1。脚本、候选差异、报告和配置保存在 `.cache/evaluation/macos-ascend-pause-probe/`，`manifest.json` SHA-256 为 `ea831dbc06686bdaa3dd4776e83e3273ae6901d4b38df58858f42edf41af17a9`。

## 2026-12-16 实时 CLI 输出保护

`--live -o` 在加载模型前检查已占用路径，并在写首行前独占创建文件。10 项 CTest 通过，覆盖已有稿件、悬空链接、缺失目录及模型缺失时不创建文件。禁网集成测试以 S1 PCM 替换麦克风输入，保留实际识别模型、复核、`SIGINT` 和 CLI 输出。stdout 和新文件各收到两段定稿，包含英文关键句，末尾事件报告 176,000 个样本和空复核队列。路径在预检后被占用时返回 4，并保留对方内容。音频替身、复现脚本和日志保存在 `.cache/evaluation/macos-live-output/`。真实麦克风按 LIVE-01 验证。

## 2026-12-16 ASCEND 开发集语言连续性消融

在 11 组 ASCEND 混说开发集上，用同一 macOS CLI、Whisper large-v3-turbo Q8、Metal、VAD、窗口、纠错与禁网条件进行配对测试。候选只在每段自动语言识别时取消上一段的语言延续，允许每个窗口独立选择语言。两侧各 11 次运行的计时来源全部一致，内存压力均为 1。

| 策略 | 字符错误数 | 参考字符 | 加权混合 CER | 任务耗时合计 |
| --- | ---: | ---: | ---: | ---: |
| 当前语言连续性 | 1524 | 6361 | 23.96% | 139.95 秒 |
| 每窗口独立选语言 | 1532 | 6361 | 24.08% | 142.31 秒 |

候选在 `ascend-spk7-ses2` 少 8 个错误，在 `ascend-spk12-ses4` 多 15 个错误，其余差异为 0 或 1 个字符。总体错误多 8 个，耗时多 2.36 秒。保持现有语言连续性。脚本、两个二进制、全部输出与日志在 `.cache/evaluation/macos-ascend-language-continuity/`，配对评测清单 SHA-256 为 `19b7454fd0c3769b2b48c5e8b57a9d0b600c222f0c6d59c3f72610904835c772`。逐组指标及单项耗时见 `all-dev-report.json`。此实验仅覆盖开发集识别文字，不评价发言归属与用户真实会议。

### 2026-12-16 复核判定审计与中英替代解码

对归档的 32 条开发集二次解码建议，使用录音对应的人工参考稿独立评分。3 条已采纳候选中有 2 条改善，在可评分范围内将错误从 183 降至 154（341 字符）；1 条持平。24 条未采纳且可评分的候选中，9 条单看字符错误会改善，7 条会恶化，8 条持平，净改进仅 2 处错误；另 5 条跨越参考语句边界，按既定口径不评分。该结果只审计已经触发的候选，不能据此声称总体纠错收益。审计脚本和分项结果位于 `.cache/evaluation/macos-ascend-review-audit/`，结果 SHA-256 为 `c698e677bac51586d21cc57f92e626a3f86f3a0c5f4520c0e325ad6fced4bad6`。

另对 `ascend-spk7-ses2-mixed-dev` 做一条开发集单样本实验。只在英文与中文分数均有支持、且原语言较不确定时，将现有 beam 复核改为另一语言，并继续通过既有交付保护。窗口 43.67–55.98 秒实际触发一次 `en → zh`。CER 从同组 Metal 基线 44.35%（157/354）升至 48.59%（172/354），运行时间为 9.02 秒，基线为 7.92 秒。被替换的英文候选原可将该窗口错误数从 77 降至 62；替代中文候选未通过选择判定。此开发样本不支持加入替代语言重试规则。实验源码 SHA-256 为 `b6c2d0f9b55e8bcf62ad0261d43c4eeed82d8f788f5ed02dd8838ad63845906a`，候选 SHA-256 为 `23fd7cd94382c74ead295dbf1a59d9e0de1957354980af2369234e6b66a29122`，输入与人工参考稿指纹分别为 `f467402890c3bbaac93680a26f27278dc86f60f392d355eef3b07fe1aaded94d` 和 `ef5621ae7b2e3e4a5fc79fad36d34dfb1dbbc52bce11f22177bf81df1fac3c84`。配对清单保存在 `.cache/evaluation/macos-ascend-alternate-language-wide-spk7-ses2-v2/`。

## 2026-12-16 ASCEND 开发集 Core ML 与 Metal

同一禁网 macOS CLI 在 M2 Pro、16 GB、macOS 15.4.1 上，对 11 组 ASCEND 混说开发集作配对回放。两组使用相同 Whisper large-v3-turbo Q8 权重、VAD、窗口规划、纠错与输入。Core ML 组明确核对日志中的 Core ML model loaded，Metal 组未加载 Core ML。每组时钟一致，系统内存压力为 1。

| 编码后端 | 字符错误数 | 参考字符 | 加权混合 CER | 1163.08 秒音频耗时 | 实时因子 | 进程树峰值 RSS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Metal | 1524 | 6361 | 23.96% | 158.50 秒 | 0.136 | 1.18 GiB |
| Core ML | 2284 | 6361 | 35.91% | 134.99 秒 | 0.116 | 1.21 GiB |

Core ML 总耗时低 14.8%，多 760 个字符错误，CER 升高 11.95 个百分点。`ascend-spk12-ses4` 从 27.73% 升至 69.39%，`ascend-spk7-ses3` 从 41.12% 降至 21.03%。据此将 Metal 设为新构建的默认后端。脚本、已加载模型的核验、配对输出及日志保存在 `.cache/evaluation/macos-coreml-ascend/`，清单 SHA-256 为 `336707996d8a0904e345adebe3c34fea76d8a3dbde51b61b5827f67b17591c46`。

### Metal 默认构建回归

在 M2 Pro、16 GB、macOS 15.4.1 的禁网环境中，使用已有 Core ML 编码器的本机缓存运行默认构建。S1 保留完整英文关键句，ASCEND 开发组 `ascend-spk12-ses4` 的十段与原 Metal 对照一致。桌面 helper 完整回放后可再次就绪，下一轮提前停止后在 1.002 秒结束并正常退出。日志均显示 Metal。10 项 CTest 通过。另在同一构建目录先开启再关闭 Core ML，项目开关和 Whisper 子项目开关同步切换。显式开启路径本轮验证到 CMake 配置。

独立集 7 组全部复跑成功。原音和参考稿指纹、86 个交付段落及分项字符错误数均与 `5ab23ce` 基线一致。加权 CER 14.84%（1,428 / 9,620），最高 53.82%，距加权目标 10% 差 4.84 个百分点。总音频 1,934.92 秒，用时 201.15 秒，RTF 0.104，进程树采样峰值 RSS 1.21 GiB。此项覆盖公开回放及后端回归，真实麦克风与快捷键时延待实机验证。CLI SHA-256 为 `a05a4081b4c6359c5520c2a834b0b71dbd11a1aff0cca8aa0030eecbacca0646`。日志和输出位于 `.cache/evaluation/macos-metal-default/` 和 `.cache/evaluation/macos-ascend-metal-default/`，独立集清单 SHA-256 为 `5380dfdcc8e7e3e5726622b1672cf0355ff06ef166bcae15b801488afcf983da`。

### MCP 读取桌面与 CLI 稿件

AGT-02 已通过只读子项。M2 Pro、macOS 15.4.1，官方 Python MCP SDK 1.26.0 客户端和 stdio 服务均在禁网环境运行。读取 37.390 秒的 ASCEND 公开双人拼接录音对应的两份现有产物，CLI 和桌面稿件的 12 个段落在文字、时间、归属、重叠和时间精度上逐项相同。稿件 ID 与各自的字节指纹一致，原音指纹相同。以第 1 号段落的 3380–4300 毫秒区间定位原录音，核验指纹后用 FFmpeg 实截 0.920 秒。结果保存在 `.cache/evaluation/macos-mcp-transcript/`，报告 SHA-256 为 `41b3af37461ac0f1d0e7612c735edeafa8c15e2f54b8f31c362bf9cf2e304a72`。

3 项 MCP 测试覆盖分页、取用范围、稿件校验和无原音指纹时读取文字。10 项 CLI 相关 CTest 通过。此项验证稿件和引用的接口语义。AGT-01 完整任务、跨入口提交和取消，以及真实会议回听仍待验证。 [MCP 使用](../03-design/01-runtime-contracts.md#mcp-读取稿件)

### macOS 文件转写取消

M2 Pro、macOS 15.4.1、Metal、禁网。用可阻塞的 FFmpeg 夹具复现旧版收到 `SIGTERM` 后退出并遗留转码子进程。候选在 0.398 秒退出，返回 130，子进程和暂存目录均已回收。原音和已有稿件字节不变。换回真实 FFmpeg 重试 37.390 秒的双人回放，成功生成 2 段文字。

用约 232 秒的 `ascend-spk12-ses2-mixed-dev` 真实回放，在第一处解码进度后向 CLI 发 `SIGINT`。候选在 0.799 秒退出，返回 130，目标路径无稿件。S1 禁网正常转写的关键句、段落和原音指纹与 Metal 基线一致。实时 helper 完成禁网 S1 完整回放、中途停止、再次就绪及退出，提前停录到结束为 1.010 秒。10 项 CTest 通过。候选 CLI SHA-256 为 `b32841a81a52814b15aeaff73baf55914390c0834d5de5f8f5d4a03f37683707`。日志位于 `.cache/evaluation/macos-file-cancel/`。

这组结果覆盖 UX-02 与 AGT-01 的 CLI 文件取消、重试子项。VAD 和说话人分析只在算子返回后检查取消，尚未测量长文件中这些阶段的最坏响应。跨入口任务查询和持久化状态待接入共享引擎。 [复现用例](02-test-cases.md#cli-与引擎)

### macOS 文件任务存储

M2 Pro、macOS 15.4.1，链接系统 `libsqlite3`。禁网运行 11 项 CTest。任务存储测试用两条独立连接验证 32 次取消与发布竞争，每次仅一方生效，结果可见性与最终状态一致。测试还核对不完整稿件、缺指纹与错误指纹不能发布，重试保留原任务关联且不接收原尝试的晚到稿件。另由子进程领取任务后直接退出，重开数据库能标记中断，并保留待执行顺序。

在禁网环境用候选 CLI 和 Metal 实测 S1，以原音 SHA-256 提交任务，发布 1,522 字节 JSON 后关闭并重开数据库。读取结果与写入字节完全一致，发布后取消无效。稿件 SHA-256 为 `978832c134c3c00776ef8c20ddc35f671e5101c36a3bc4d6927e51b68ad37ea7`，日志、复现驱动及临时数据库位于 `.cache/evaluation/macos-task-store/`。该轮验证仅覆盖原生存储边界，跨入口任务执行与授权尚待联调。 [存储契约](../03-design/02-target-runtime-contracts.md#并发取消与发布)

### macOS CLI 文件任务

M2 Pro、macOS 15.4.1、Metal、禁网。候选 CLI 通过 `task run` 提交 S1，FFmpeg 夹具进入转码后，独立进程查询到 `running`，同一任务目录的第二个执行收到忙碌结果。独立进程取消后，原执行退出 130，FFmpeg 子进程和稿件暂存均已回收，取稿返回无已发布结果。

切回真实 FFmpeg 后重试，得到关联原任务的新 ID，读取有效段落和匹配 S1 的原音指纹。再次取消已发布任务仍返回 `succeeded`。修改原音副本后拒绝重试，已发布稿件可继续读取。11 项 CTest 通过。CLI SHA-256 为 `7b598e8ffe3061463f44e8ca958865b50e3db955654e37a02fc061c9da05e464`。协议日志位于 `.cache/evaluation/macos-file-task-cli/`。此项覆盖 AGT-01 的 CLI 查询、取消、重试与取稿，常驻引擎、真实长会议和跨入口任务控制待验收。 [复现用例](02-test-cases.md#cli-与引擎) · [任务命令](../03-design/01-runtime-contracts.md#macos-文件任务)

### MCP 与 CLI 共用文件任务

M2 Pro、macOS 15.4.1，禁网，官方 MCP SDK 1.26.0，S1 公开音频。MCP 发现授权录音并提交。CLI 用同一 ID 取消，MCP 读到取消状态且无法取稿。MCP 重试后，CLI 与 MCP 均读取到已发布结果，段落和原音指纹一致，MCP 返回的稿件 ID 等于 CLI 所得 JSON 的 SHA-256。新会话仅能查询已授权的任务，未经授权的旧任务无法查询、读稿、取消或重试。用阻塞转码夹具验证关闭 stdio 后任务进入 `cancelled`，FFmpeg 进程退出。

3 项只读 MCP 回归和 11 项 CTest 通过。跨入口运行日志位于 `.cache/evaluation/macos-mcp-file-tasks/`，SHA-256 为 `a16acb00d4aeb5984987a170adcb2c39f23f16dfb745244d6e9051a2e0020719`。AGT-02 已覆盖 MCP 与 CLI 的任务控制子项，桌面任务控制、HTTP API、常驻执行和真实长会议仍待验收。 [MCP 配置](../03-design/01-runtime-contracts.md#mcp-文件任务)

### 桌面文件转写接入共享任务

M2 Pro、macOS 15.4.1、Metal，签名候选禁网执行 S1 文件回放，关闭纠错，术语设为 `United States`。任务库保留术语并记录成功状态。以 App 输出的任务 ID 调用包内 CLI 读取同一稿件，8 个段落的文字、区间、归属、重叠及时间精度一致，英文关键句和原音 SHA-256 一致。桌面同时导出文本和可回听归档。

39 项 Swift 测试和 11 项 CTest 通过。CLI 重试复跑验证了含引号与中文标点的术语，MCP 跨入口用例通过。证据位于 `.cache/evaluation/macos-desktop-file-task/`。App 可执行文件 SHA-256 为 `d0e21a0730545481a060678b050dc46e4cf56ef0133ed641ce6dfb2fd810c252`，包内 CLI 为 `3091ff288fbf999ea498b5392c4e63175f7ff0c8e2304576c18427340b4fde33`。本轮覆盖桌面共享任务的正常路径。桌面实机取消、开启纠错后的导出以及真实长会议待复测。 [桌面回放](../../macos/README.md#验证)

### 桌面文件任务进度与取消

App 从子进程 stderr 读取已完成的转写窗口和复核窗口，将百分比及复核计数更新到状态栏。4 项进度和任务测试检查进度行解析、无关日志忽略、任务成功取稿和收到窗口进度后取消执行进程。取消测试用进程级可控脚本，收到 SIGTERM 后写入终止标记，任务以 `CancellationError` 返回。

签名候选禁网回放 S1 产生“正在本地转写录音”与“正在转写录音 100%”两条 App 进度回调，任务库最终状态为 succeeded，关键句及归档正常。11 项 CTest 和完整 45 项 Swift 测试通过。App SHA-256 为 `6e02f18f91481e48117ea6fed7baee2d981e1b19259364ba329676a8fefedc9d`。日志 SHA-256 为 `2236e0a4b0790df06fe21b8e7907717524c54db4a99de01ce7a9f16046074762`。证据位于 `.cache/evaluation/macos-desktop-progress-final/`。

后续检查发现 CLI 在低置信窗口的进度行附带 `[自动选优完成]`，桌面解析器此前会忽略该行。已按 CLI 实际输出修复。先通过解析器和子进程替身复现丢失的 100% 进度，再验证普通与附带后缀的行都能更新桌面回调，46 项 Swift 测试通过。

随后以 `96f44a3` 构建本机签名 App，在禁网、隔离任务目录下回放 75.48 秒 ASCEND 开发录音 `ascend-spk7-ses1-mixed-dev`。桌面依次收到 25%、52%、80%、99% 进度并成功归档，原音 SHA-256 为 `a0a9bb7e4bb1bf3abe479ddaba06084aa0d060eb8e6096a937a7e49870bf1eb6`。同一 App 包内 CLI 对同一音频独立复跑时，52% 和 80% 行包含自动选优标记，19 段正文、时间与归属及原音指纹与桌面归档一致。两次为独立运行，桌面进程没有保留原始 CLI 进度行。桌面运行耗时 24.44 秒，采样进程树 RSS 峰值 1,406,730,240 字节，系统内存压力峰值为 1。App 可执行文件 SHA-256 为 `7eb73dab4b4ca00233faef873cacb257d85c290c2f899b085d03c8ac223de434`，CLI 为 `b30a2bb19a3b407a26dd2dbd66f6bf21d7d34d0b767b5cebdad9295aad4799f9`。日志与稿件保存在 `.cache/evaluation/macos-progress-reviewed-static/` 和 `.cache/evaluation/macos-progress-reviewed-cli/`。

首次构建误用了先前模型实验的动态库替身，签名包启动 CLI 时因缺少 `@rpath/libsherpa-onnx-c-api.dylib` 失败。改用项目固定版本的静态依赖重新构建后完成上述回放，失败日志保存在 `.cache/evaluation/macos-progress-reviewed-run/`。

新增 2 项 FloatingPanelTests 直接调用“结束听写”按钮的 AppKit target-action，核对活动任务时按钮显示、完成时隐藏，以及点击后停止回调触发一次。FileTranscriptionTaskTests 进一步验证进度回调会取消正在运行的任务子进程。系统 UI 自动化没有枚举到该菜单栏 App 的浮窗，真实鼠标点按和长任务中实时观察进度仍待实机确认。

### FireRed AED 单线程资源复跑

固定同一 FireRed AED int8 模型、11 窗口策略和输入，仅将 ONNX Runtime 线程数从 4 降至 1，禁网运行 ASCEND 开发组 `ascend-spk12-ses1`。模型运行尚未产出假设稿件，评测器在 11.28 秒时因 macOS 内存压力达到 2 中止，采样进程树峰值 RSS 为 1,768,606,720 字节。此项未生成 CER；降低线程数在当前主机状态下不足以解除压力。候选 SHA-256 为 `d541b79d08733ce3e0a0edef4f11493a007eb83d8aafa5adedd9f89e57654be5`，修改后候选源码 SHA-256 为 `e7587f8e5db3eef71ff4a0aded6df297a3fa8eb18541ed826c6ff64cb11faec5`。运行日志和构建脚本位于 `.cache/evaluation/firered-aed-gap-threads1/`。没有用不完整输出评分。

### FireRed AED 线程数配对复跑

在 M2 Pro、macOS 15.4.1 上，固定同一 FireRed AED int8 权重、11 组 ASCEND 混说开发集、60 个窗口边界、VAD 与解码参数以及评分器，仅比较 ONNX Runtime CPU 线程数 1 和 4。运行使用隔离的 ONNX Runtime 1.16.3、禁网执行。两组的 11 个音频哈希、参考稿哈希、窗口采样数与边界均匹配。两组 CER、WER 和逐窗口识别文字逐项一致。

| ORT CPU 线程数 | 字符错误 / 参考字符 | 加权 CER | 推理耗时合计 | 峰值采样进程树 RSS | 系统压力峰值 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 868 / 6,361 | 13.65% | 463.52 秒 | 2,451,996,672 字节（2.28 GiB） | 1 |
| 4 | 868 / 6,361 | 13.65% | 299.49 秒 | 2,427,486,208 字节（2.26 GiB） | 1 |

四线程耗时减少 164.03 秒（35.4%），峰值 RSS 少 24,510,464 字节（约 1.0%）。两次均未触发系统内存压力保护。该测量是在同一主机状态下先后执行的一轮配对筛查，不是多轮方差评估；进程树 RSS 不包含驱动或 ANE 分配。四线程候选可用于后续开发集实验，但当前 13.65% CER 仍高于 10% 的产品目标，且最差组 CER 为 21.21%，不能据此判为识别质量验收通过。

运行目录为 `.cache/evaluation/macos-firered-sdk-ort116-threads1-ascend-dev/` 与 `.cache/evaluation/macos-firered-sdk-ort116-threads4-ascend-dev/`。前者候选二进制 SHA-256 为 `cecb1b9643a9644d07344bd123a062babec01ec4a194a48dd99c348ac919e97d`，后者为 `abbfe94ddf65e0e8ee3cca88c72bfd3fcd314775938fe76a310722e0f096724e`。运行清单记录同一组模型权重哈希。逐窗口 JSON 含各自计时字段，因此文件哈希不同，识别文字经逐组逐窗口比较一致。

### Whisper 解码代码拆分

将 Whisper 分词和单窗口解码移到独立源码文件，原窗口规划、重试和结果组装仍使用相同数据。CLI、桌面 helper 和实时回放目标均成功构建，11 项 CTest 通过。同一机器禁网运行 `ascend-spk7-ses1-mixed-dev`，最终候选与拆分前 CLI 的完整任务结果 JSON 逐字段一致，四条窗口进度也一致。候选 CLI SHA-256 为 `af62b75ac8f2da26703cae0de1f7f310e4226ede855b0f6d4610ab250a747784`，结果 SHA-256 为 `45f25a7937d5b44e4bce6411aea5ad0eb099b58b2a9ac14dc70978c1ba2126b7`。运行耗时 16.31 秒，采样进程树峰值 RSS 为 1,365,016,576 字节，系统内存压力峰值为 1。记录位于 `.cache/evaluation/macos-whisper-decoder-final/`，对照位于 `.cache/evaluation/macos-progress-reviewed-cli/`。该对照覆盖一个开发录音，桌面 helper 本次验证到构建，模型替换能力尚未完成。

后续将 Whisper 上下文的初始化与释放迁入解码器，由解码器负责自身模型生命周期。测试先验证缺失模型无法初始化，最终 12 项 CTest 通过，CLI、桌面 helper 与实时回放目标构建成功。同一音频禁网复跑的完整任务 JSON 与上述候选逐字段一致。候选 CLI SHA-256 为 `cd152aa6605843bdaf30747c2c3a5faf3cd6ffd1c384206fc73bc6bdc4bdf37c`，运行耗时 15.68 秒，采样进程树 RSS 峰值为 1,337,753,600 字节，内存压力峰值为 1。结果与日志位于 `.cache/evaluation/macos-whisper-decoder-owner/`。桌面 helper 本次验证到构建。

## 2026-12-16 本机纠错模型替换实验

桌面纠错客户端此前会接受 Chat Completions 中标记为 `length` 的截断文本。现有响应包含结束原因时，只有 `stop` 可作为纠错结果，缺少该字段的兼容服务仍按原约定处理。先用测试复现 `length`、`content_filter` 和 `tool_calls` 被错误接受，再修复并运行 46 项 Swift 测试，全部通过。局部 HTTP 替身覆盖本机纠错入口拒绝截断响应，真实服务截断和用户界面回退尚待实测。

让本机 Ollama 复用已有端口与模型选择契约，避免为更换本地校对模型改写听写和会议流程。单测确认默认 `gemma3:4b` 不变，也可把模型指定为 `qwen3:0.6b`。Gemma 3 4B 在隔离端口 11435 重跑同稿后，听写 CER 仍为 10.59%（27 / 255），原稿 CER 也为 10.59%。Gemma 仅采纳了 1 处有效改动，等待中位数 0.323 秒、最大 0.724 秒。会议批量纠错为 8.02 秒，交付字词不变。记录位于 `.cache/evaluation/macos-local-correction-model-reuse/`。

后续经授权的 `127.0.0.1:7890` 代理从 ModelScope 下载 Qwen3 0.6B Instruct Q8_0。文件为 639,446,688 字节，SHA-256 `9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031`，许可为 Apache-2.0。Ollama 0.11.8 使用隔离模型目录和 11435 回环端口，Metal 运行。相同的 12 段、255 字符开发稿由实际 Swift 纠错适配器调用。单段请求中位 0.158 秒、最大 0.203 秒，唯一被接受的标点候选包含 `<think>` 标记。此前报告的 10.59% CER 未计入该标记，不能代表实际交付文本。后续规则已拒绝新增标记，历史 12 条候选重新回放均保留原稿。会议请求 2.32 秒后因输出结构和段落身份校验失败而回退，交付原稿，CER 为 10.59%，段落 DER 为 8.93%。因此未证明模型有纠错净收益。

第一版 Ollama Modelfile 使用空默认模板和 96-token 生成上限，会议 JSON 被截断。改用 Qwen3 chat 模板、`/no_think` 并提高生成上限后，结构化响应语法有效，但模型合并相邻段落、重复内容；12 项数组约束仍未保持逐段文字与 ID 的对应。应用拒绝实际会议响应，保留原稿。一个听写候选含 `<think>` 内容。此次没有更换应用适配器，也没有放宽其校验。

Qwen 推理过程中 macOS 内存压力曾达到 2，停止隔离 Ollama 后回到 1。Ollama runner 报告模型与运行分配合计 1.8 GB，该值不是进程 RSS。权重、候选模板、直接接口探针和完整输出留存在忽略目录 `.cache/evaluation/`。既有基线和结果由仓库 evaluator 复算一致。此模型不设为默认，纠错仍默认关闭。Ollama 模型替换入口单测覆盖，`swift test --package-path macos` 最近一次完整结果为 39 项通过。

## 2026-12-15 项目梳理与公开样本冒烟

环境为 Apple Silicon M2 Pro、macOS 15.4.1，模型已缓存。源码基线为 `1144819` 加已有桌面工作区。CLI、helper 使用下表注明的本机产物。公开回放在系统进程配置中禁止网络，设备现场验证另行记录。

| 用例 | 状态 | 实际观察 |
| --- | --- | --- |
| CLI-01 | 本机已安装 CLI 通过 | `asr-tool 2.0.0-rc.2-dirty` 的 SHA-256 为 `1939825b508f3370b9bd1a3cee5d842c0ccf2bcd5a02657974d17c17c5686b74`。S1 退出 0、英语、11.00 秒、1 个合法时段，关键句含 `not`，关闭说话人后 `speakers_available=false`，音频哈希前后一致 |
| REPLAY-01 | 回放行为通过，协议检查失败 | `0.1.0 (2)` 包内 helper 的 SHA-256 为 `588f7e7766a81a9d6c093ea71ec59e1fbb7f73471fe6e97e3e22474b125bd840`。一次在 35 秒测试等待上限内未收到 `ready`，延长等待后收到。按 Swift 行为跳过 4 行普通日志后，同一进程完整回放的 final 包含关键句。中途 `STOP` 一轮最大事件结束时间为 2.56 秒，两轮均收到 `capture_stopped` 与 `run_end`，随后 `QUIT` 退出 0。严格 JSONL 解析见到 `[INFO] 转换音频格式: jfk.wav` 时失败。 [音频适配器](../../src/audio.cpp) · [Swift 解码](../../macos/Sources/ASRDictation/EngineService.swift) |
| NET-03 | 核心规则失败 | 同日代码审查用合成响应复现两例。实时 `Transcript.correct` 接受改金额且去否定的中文句。会议 `MeetingDocument.isLightEdit` 接受删除英文 `not`。真实服务和实际编辑器联调未执行 |
| BUILD-01 | 部分通过，CMake 受阻 | 同日代码审查通过 61 项 Python 评测工具测试和安装脚本检查。源代码全量配置下载 sherpa-onnx 时未完成，未执行候选 CTest 或 Linux/Windows 运行检查 |
| BUILD-02 | 部分验证，CI 有缺口 | 工作区 Swift 测试 25 项通过。已安装 `0.1.0 (2)` 的 `codesign --verify --deep --strict` 通过，包含 Swift 主程序、`asr-engine` 和 `asr-tool`。现有 CI 缺桌面 job 及 `macos/**` 触发。候选 `.app` 重建和签名待执行 |
| DESK-01 至 DESK-05、LIVE-01、FILE-01/02、NET-01/02 | 待按候选验收 | 真实麦克风、真实编辑器输入、文件取消、HTTP 故障与出站字段仍需用对应版本操作。早期回放和单元测试见桌面 README |
| CLI-02 至 CLI-04、Q-01 至 Q-03 | 待按候选验收 | 当前候选的多格式、错误路径、短会、长会和性能对照仍需执行 |

本机本轮的 CLI 和 helper 输出保存在 macOS 临时目录 `asr-docs-smoke.xMOoSr`。用例与输入来源见 [测试用例](02-test-cases.md)。

## 2026-12-16 VAD 接口与评测进程清理

Whisper GGML 和 sherpa-onnx Silero VAD 实现共同的检测接口，文件转写可注入检测器，默认继续使用 GGML。自动测试覆盖缺失模型，另用真实模型验证 1 秒静音、75.48 秒公开 ASCEND 音频存在语音以及预先取消。GGML 模型 SHA-256 为 `2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987`，ONNX 模型为 `597d30b3ec076608d059477bb14cfeffdf951bf5cae370d38f65d33bbfe82004`。这不证明两者的区间或识别质量相同。ONNX 经转写器的完整任务尚未验证。

CLI 二进制 SHA-256 为 `6c55ae2f9c131ead8ac3b5aca6ee0ec05cd8596591bca4ba0c571f2e9b96744a`。两次禁网回放均在约 2 秒时触发系统内存压力 2，评测控制进程被终止。发现文件任务 worker 使用独立进程组，旧评测器未终止该 worker，两次 worker 随后完成并生成稿件，其中重试稿件与改造前完整 JSON 逐字段相同。控制进程未正常完成，不能据此确认任务状态或性能。日志位于 `.cache/evaluation/macos-vad-adapter/` 和 `.cache/evaluation/macos-vad-adapter-retry/`。

评测器现于异常退出时先结束已发现的子孙进程，再结束原进程组。独立进程组的回归用例在修复前失败、修复后通过。默认构建和桌面 helper、实时回放及 VAD 候选构建成功，13 项 CTest 和 68 项 Python 评测测试通过。完整转写需在内存压力允许时使用修复后的保护重新验证。

## 2026-12-17 VAD 替换的转写流程验证

M2 Pro、macOS 15.4.1 下使用禁网环境和修复后的内存压力监控。`vad_transcriber_candidate` 以同一 Whisper large-v3-turbo Q8 CPU 转写器分别注入 GGML 和 ONNX VAD，输入为 ASCEND 公开录音的前 12 秒，音频 SHA-256 为 `c8e181ac9ad5f7b60d87e5dd53423a8f8782900a3b8a41a604ce503a889056d5`。两个结果均为 3 段，文字相同，段落起点分别为 1.100 秒和 1.104 秒，段落置信度也存在差异。GGML 总耗时 12.18 秒、进程树 RSS 峰值 1,128,972,288 字节，ONNX 为 12.24 秒、1,144,946,688 字节。耗时包含加载模型，仅为单次冒烟记录。两个结果都存在英文识别错误，不能证明识别质量达标或推断两模型整体性能相同。

用可控检测器验证离线转写对空检测结果执行两次检测并返回空稿提示，检测异常返回失败，取消向调用者传播。真实 VAD 替换后的整场质量、长音频和入口级选择仍待验证。候选二进制 SHA-256 为 `0ce079bab489e25284460f54051601b9739693af0937c44ed82a762acf33a6e3`，模型指纹、日志、稿件及资源记录位于 `.cache/evaluation/macos-vad-transcriber/`。

复现时构建 `vad_transcriber_candidate`，依次传入 ASR 模型路径、VAD 模型路径、音频路径、检测器类型和输出 JSON 路径。类型支持 `whisper`、`onnx`、`empty`、`failure` 和 `cancel`，后三者使用可控检测器。真实模型与音频应固定指纹，并记录环境和资源。

默认 CLI 在独立任务目录中重跑 75.48 秒录音，任务状态为 `succeeded`，经 `task result` 取回的完整 JSON 与 `0ece37d` 对照逐字段相同。耗时 16.41 秒，进程树采样 RSS 峰值 1,397,391,360 字节，系统内存压力峰值 1。日志及结果位于 `.cache/evaluation/macos-vad-adapter-guarded/`。该对照验证本次默认路径的行为，识别率仍需按独立验收集评估。

## 2026-12-17 语言上下文边界

跨窗口的高置信语言与历史语言以语言代码在转写器和 Whisper 解码器间传递，编号转换由解码器完成。编译期契约测试在改动前失败、改动后通过，Whisper 支持的语言编号逐项经过代码往返检查，语言连续性规则测试通过。

M2 Pro、macOS 15.4.1 上使用 Whisper large-v3-turbo Q8、Metal 和禁网环境，对 75.48 秒公开 ASCEND 混说录音运行默认文件任务。任务成功，结果与 `afb800f` 同条件结果的完整 JSON 逐字段一致。候选 CLI SHA-256 为 `bd49a4a87c9232c4eae1a151fbfbab7bcade50f7c81e78cf19f10459445a35cf`，耗时 16.67 秒，采样进程树 RSS 峰值 1,317,683,200 字节，系统内存压力峰值 1。日志与结果位于 `.cache/evaluation/macos-language-code/`。默认程序、桌面 helper、实时回放和 VAD 转写候选构建成功，13 项 CTest 通过。本次单条录音对照不能证明全部语言切换场景，现有规则测试覆盖弱证据延续与强证据切换。

## 2026-12-17 提示上下文边界

转写器以文本保存术语与上一窗口接受的历史，Whisper 适配器分别分词并保留术语末尾 160 token 和历史末尾 64 token。编译期上下文测试先失败后通过。默认程序、桌面 helper、实时回放和 VAD 转写候选构建成功，13 项 CTest 通过。

以 75.48 秒公开 ASCEND 混说录音、Whisper large-v3-turbo Q8、Metal、关闭说话人、禁网及内存压力监控运行两组配对任务。普通中英文术语与超过 160 token 的术语各运行改造前后版本，四次均成功，两组完整 JSON 均逐字段一致，超长提示均返回截断警告。改造前 CLI SHA-256 为 `bd49a4a87c9232c4eae1a151fbfbab7bcade50f7c81e78cf19f10459445a35cf`，候选为 `e5d312829afa2563a65d45a34b417280701a28f4deaea296676244b0fb242300`。运行日志、输出及资源记录位于 `.cache/evaluation/macos-asr-prompt-boundary/`。重复分词对长任务的稳态性能影响尚未单独测量。

超长术语基线任务的进程日志中，输出提示词与推理库日志交错切断 UTF-8 字节序列，文本模式读取失败。任务本身成功，使用原始字节定位任务 ID 后取回合法 JSON 完成对照。原始日志保留供复现，后续修复及验证见下节。

## 2026-12-17 文件任务日志编码

文件任务将工作进程的标准输出重定向到标准错误。超长术语使标准输出的缓冲区在多字节字符处保留未写完的数据，随后 Whisper 初始化日志写入同一目标，切断该字符。现在在初始化模型前刷新标准输出，保留提示词原有内容。

新增 `tests/file_task_log_encoding.py`，以真实文件任务、合并输出、超长中英文术语和 75.48 秒公开录音验证完整 UTF-8、完整提示行及成功状态。修复前用同一用例复现 `UnicodeDecodeError`，修复后连续三次通过。候选 CLI SHA-256 为 `d29ff86bb95c131e56d44a61d7a5febf6fd377902fe2f8ba1249ec00f4b1e94e`，每次系统内存压力峰值为 1。独立运行任务生命周期脚本通过查询、取消、重试和取稿，13 项 CTest 通过。日志和资源记录位于 `.cache/evaluation/macos-task-log-utf8/`。本次使用本地模型，未隔离网络。验证脚本需传入已构建 CLI 和公开音频路径。

## 2026-12-17 MCP 文件任务启动输出中断

使用 MCP 官方 stdio 客户端提交文件任务，替身执行器写入诊断后关闭标准输出并继续运行。修复前请求在 3 秒内未返回，修复后返回诊断错误，替身进程已退出。该用例验证可响应终止信号的执行器；忽略终止信号的执行器仍可能延迟清理。

真实 CLI 与公开 JFK 音频的集成脚本通过 MCP 提交、CLI 取消、MCP 重试、CLI 成稿、授权取稿及断线清理 FFmpeg。MCP stdio 测试 4 项和 CTest 15 项通过。模型使用本机缓存，本轮真实模型集成未隔离网络。

## 2026-12-17 MCP 术语提示

MCP `submit_file_task` 支持可选 `prompt`，与 CLI 的 `-p` 使用同一任务选项。官方 stdio 客户端加替身执行器验证中文和英文术语及关闭说话人选项准确传递，修复前该测试发现提示词未传入。真实 CLI 与 JFK 音频集成中，首次任务和取消后重试均保存 `赛轮 SAP` 与关闭说话人选项，随后成功成稿、取稿并通过断线清理。MCP stdio 5 项通过。模型使用本机缓存，本次未隔离网络。此测试验证参数传递和任务行为，未测量术语识别收益。

## 历史证据

- [公开评测](../EVALUATION.md) 记录公开样本的人工参考、分割、指标、耗时和产物指纹。
- [本地会议记录](../VALIDATION.md) 保存当时的真实会议、文字和归属观察。观点归属未通过可靠性验收。
- [归属改进记录](../ACCURACY-2026-10-16.md) 包含同音频候选比较、真实会议差异与分阶段公开复测结果。
- [桌面回放记录](../../macos/README.md#验证) 包含 Codex 编辑器与 WebKit 夹具的历史操作结果，真实麦克风与目标候选仍按本页跟踪。

## 新一轮记录格式

| 日期与用例 | 提交或产物 SHA-256 | 平台、样本与配置 | 结果与实际差异 | 证据或阻塞原因 |
| --- | --- | --- | --- | --- |
| 填实际执行项 | 填版本及工作区状态 | 填设备、模型、权限、断网或模拟服务以及输入 ID | 填通过、失败、受阻或未运行 | 填日志、报告、截图或复现步骤 |

## 2026-12-16 ASCEND 开发集 VAD 0.15 实验

在 M2 Pro、macOS 15.4.1 上以禁网方式完成 ASCEND 11 组混说开发集回放。固定 Whisper large-v3-turbo Q8、Metal、自动语言、空提示词、关闭说话人评分和音量归一化，候选只调整 VAD 阈值。参考字符为 6,361，全部 11 组按 ID、参考稿指纹、评分器指纹和候选二进制指纹核对。VAD 0.15 候选 SHA-256 为 `031c62d09bdcea37293ca922738ece3d89f54d6b51d442183fcc3b2576a44806`。

| 阈值 | 字符错误 | 加权 CER | 11 组推理耗时合计 | 最大进程树 RSS |
| ---: | ---: | ---: | ---: | ---: |
| 0.5 基线 | 1,524 / 6,361 | 23.96% | 139.95 秒 | 1.16 GiB |
| 0.15 候选 | 1,704 / 6,361 | 26.79% | 158.45 秒 | 1.16 GiB |
| 0.3 候选 | 1,875 / 6,361 | 29.48% | 142.23 秒 | 1.16 GiB |

0.15 比 0.3 少 171 个错误，但比 0.5 多 180 个错误。spk7-ses1 CER 从 59.67% 降至 32.94%，spk7-ses3 从 41.12% 降至 36.45%；spk7-ses2 从 44.35% 升至 53.95%。spk12-ses1 从 16.28% 升至 42.12%，spk12-ses4 从 27.73% 升至 39.92%。因此不将 0.15 设为产品默认。系统内存压力峰值为 1，未触发评测保护。

实验中发现 `macos-vad-threshold-015-ascend-spk20-remainder` 目录实际使用阈值 0.3，嵌入设置和二进制指纹均与 0.15 不符。该目录保留作追溯，不纳入本次 0.15 汇总。spk20 的三组已用正确候选重跑，spk7 的三组补跑后完成 11 组全集。详细逐组报告和指纹见 [公开评测记录](../EVALUATION.md#ascend-vad-threshold-015-screen-2026-12-16) 及被忽略的 `.cache/evaluation/` 目录。本结果属于开发集实验，不作为独立验收集通过证明。

## 2026-12-16 ASCEND 多识别器逐录音上限估算

按同一 ASCEND 11 组开发集、参考稿指纹和 6,361 字符分母，核对 Whisper、FireRed CTC、FireRed AED gap 贪心和 FireRed AED gap beam3 的现有完整报告。四者分别为 1,524、1,354、868 和 804 个字符错误。使用参考稿事后为每组挑选错误最少的识别器，合计 787 个错误（12.37%），比固定 beam3 少 17 个错误（0.27 个百分点）。beam3 在 5 组独有最优，AED 贪心在 2 组独有最优，Whisper 在 1 组独有最优，另 3 组并列最优。CTC 没有独有最优组。

这是基于同一开发集结果的路由上限估算，选择依据直接使用了人工参考稿，不代表可实现的在线模型选择。没有引入产品配置或逻辑。Beam3 固定方案仍比 whisper 基线慢约 45%，且资源更高，故下一轮应优先降低单候选错误和推理资源，再用独立语料验证。逐组数据和限制见[公开评测](../EVALUATION.md#cross-model-recording-oracle)。

## 2026-12-16 FireRed AED CoreML provider 冒烟

使用 M2 Pro、macOS 15.4.1 和 ASCEND 开发组 `ascend-spk12-ses4-mixed-dev` 的前 26 秒固定音频窗口。运行环境中的 sherpa-onnx Python 1.13.8 动态库绑定 ONNX Runtime 1.16.3，初始化时报告请求 API 28、当前仅支持 API 1–16 并崩溃。为诊断这一环境错配，经 `127.0.0.1:7890` 代理从清华 PyPI 镜像取得 macOS arm64 `onnxruntime==1.28.0` wheel，SHA-256 为 `26ff0fdd06efb6c155bae95387a09db1a2be89c7a03e4d0bffd5a171cc2826da`，在 `.cache/evaluation/` 隔离目录加载，没有安装到全局或应用环境。

换用 API 28 的运行库后，FireRed AED int8 模型开始加载；探针请求 CoreML provider、单线程和单个 26 秒窗口。评测保护于 11.42 秒观察到系统内存压力达到 2 并终止进程，进程树 RSS 峰值为 5,113,151,488 字节。没有生成识别稿或 CER。

另用同文件前 6 秒比较请求 CoreML 与 CPU provider 的单窗口加载加推理。两者输出文本逐字一致，系统内存压力均为 1。CoreML 请求路径耗时 12.81 秒、进程树 RSS 峰值 3,852,451,840 字节；CPU 耗时 3.80 秒、RSS 峰值 1,856,438,272 字节。计时含模型加载，不是稳态性能比较。调试日志没有确认实际执行节点所用 provider，因此不据此评价 CoreML 兼容性或识别率。两个候选探针日志、脚本保存在 `.cache/evaluation/macos-firered-coreml-screen/`，隔离运行库保存在 `.cache/evaluation/onnxruntime-1.28.2/`。

### 2026-12-17 实验性实时翻译管道

仓库内 JSONL 管道通过 11 项测试，覆盖原文版本更新、迟到结果、最终版本保护、模型退出、无效响应、队列满、超时及终止。完整 CTest 16 项通过。本机禁网条件下，真实流式与复核模型处理 3.936 秒公开录音，实验管道生成了绑定端点和最终原文版本的英译中候选。另以已捕获的真实混说最终事件验证中译英，错误方向模型返回可定位的翻译失败并保留原文。具体输出、资源和限制见 [研究记录](../EVALUATION.md#experimental-live-translation-pipe-2026-12-17)。

该记录验证实验管道行为。译文出现原文没有的“时间”，固定方向、语义质量、真实麦克风和 60 分钟双向会话均未达到或尚未验证 TRN-01、TRN-02。

### 2026-12-17 英文流式模型接入

M2 Pro 本机完整构建和 CTest 16 项通过。模型管理测试覆盖并发准备、下载失败、缺失文件和同尺寸词表损坏。使用禁网沙箱、真实英文流式模型与 Whisper 复核模型，对 1 条公开英文开发录音进行原速文件回放，携带术语提示时完成识别。另验证 `auto` 选择双语模型，以及旧缓存下 `-l en` 显示提示并回退双语模型。三次事件中的模型名称均与实际选择一致。

该验证使用文件替代麦克风采集，未证明真实麦克风、长会议和独立验收集达到要求。此前 30 条英文开发集比较使用研究模型映射，结果和局限见 [研究记录](../EVALUATION.md#english-only-streaming-candidate)。本次接入脚本和日志保留于 `.cache/evaluation/english-adapter-validation/`。

随后用正式接入路径复跑 30 条英文开发录音，禁网、原速送入，最终文本与研究映射逐条一致，WER 为 35/333（10.51%）。本次为同一开发集复验，逐条日志和评分保留在 `.cache/evaluation/english-adapter-full-dev/`，独立验收仍待执行。

### 2026-12-17 实验翻译超时恢复

先用受控模型复现超时后无法翻译后续语句，再验证超时区间、排队区间、旧进程退出和后续语句恢复。真实 OPUS 英译中模型在禁网条件下注入首条请求延迟，重启后第二条产出候选，耗时 2.131 秒且包含冷启动。完整 CTest 16 项通过。真实长会及 TRN-02 仍待验证。 [实验记录](../EVALUATION.md#translation-recovery-after-an-inference-timeout-2026-12-17)

### 2026-12-17 实验翻译进程故障恢复

受控测试先复现启动失败与进程退出后无法恢复，再验证下一条语句触发重启、原区间报错和旧进程退出。禁网条件下分别注入真实 OPUS 模型工作进程退出和模型启动失败，第二条语句均产生候选，包含冷启动的耗时为 2.119–2.130 秒。受控恢复与超时测试重复 10 次通过，完整 CTest 16 项通过。真实长会、恢复期间的连续字幕体验及 TRN-02 尚未验收。 [实验记录](../EVALUATION.md#translation-recovery-after-worker-failure-2026-12-17)

### 2026-12-17 MCP 执行器终止超时

使用忽略 `SIGTERM`、关闭标准输出并输出诊断的替身，通过 MCP stdio 调用文件任务。修改前调用在 4 秒内未完成。修改后 5 秒正常退出等待结束，适配器强制结束该执行器，返回原诊断，进程已回收。等待时间高于原生控制器的 3 秒子进程取消窗口。

本机禁网运行 MCP stdio 测试 6 项通过。真实 CLI 与公开音频的集成测试通过提交、取消、重试、读取和断连后 FFmpeg 回收。现有构建的 CTest 16 项通过。故障注入使用单个替身进程，尚未验证原生控制器完全失去响应时其独立进程组内的子进程清理。


### 2026-12-17 文件任务控制器异常退出

真实 CLI 在转码阶段使用慢速 FFmpeg 替身时，强制结束任务控制器。修改前 FFmpeg 在 5 秒内仍存活。修改后工作进程通过取消检查发现父进程退出，回收 FFmpeg 并释放任务锁，后续重试将原任务标记为 `interrupted`。禁网故障注入连续 5 次通过。该检测依赖工作进程执行取消检查，模型加载和不可中断推理期间的退出延迟尚未测量。

本机重新构建通过，CTest 16 项通过。真实 CLI 的取消、重试、取稿以及 MCP 的提交、取消、重试和断连清理回归通过。复现命令为 `python3 tests/file_task_orphan.py <asr-tool> <公开音频>`。


### 2026-12-17 文件任务异常退出状态查询

真实 CLI 配合慢速 FFmpeg 替身验证活跃任务返回 `running`。强制结束控制器、等待工作进程释放锁后，状态查询返回 `failed / interrupted`，SQLite 中原状态仍为 `running`。随后取消操作保留失败状态并写入 `interrupted`，重试创建新尝试。修改前该查询持续返回 `running`。

本机重建和 CTest 16 项通过。禁网真实 CLI 取消、重试、取稿及 MCP 提交、取消、重试、断连清理回归通过。控制器强退遗留的暂存目录仍待处理。


### 2026-12-17 文件任务暂存目录恢复

新建暂存目录记录在任务库中。后续文件任务取得独占锁后清理已登记的残留，清理失败的登记会保留以便下次重试。控制器强退故障注入覆盖直接重试及取消后重试，确认原暂存目录移除，未登记的相邻目录、越界路径和指向外部目录的符号链接保留。真实 CLI 和 MCP 的取消、重试及断连清理回归通过，完整 CTest 16 项通过。

旧版本生成的目录没有登记，不能可靠关联到任务。创建目录后、写入登记前若控制器强退，也可能留下未登记目录。两种残留均保留，等待可确认归属的恢复机制。

### 2026-12-17 排队文件任务恢复

使用 SQLite 夹具模拟控制器提交后、认领前退出，禁网运行真实 CLI 和本地模型。CLI 与 MCP 分别通过现有重试入口创建关联的新任务，旧任务变为 `cancelled`，新任务成功成稿并保留原音指纹和选项。执行锁被占用时拒绝重试，原音改变时拒绝重试且旧任务保持 `queued`。回归测试先复现旧版拒绝重试排队任务，修复后通过。

本机 CTest 16 项、MCP stdio 6 项、控制器强退回归通过。夹具模拟了故障点，未在提交与认领之间实际强退进程。取消旧任务与创建新任务是两次存储操作，后一步失败时旧任务可再次重试。自动接续排队任务仍待常驻引擎实现。

### 2026-12-17 说话人适配接口

文件转写支持注入说话人分析与复核实现。模拟适配器通过同一转写入口验证模型名、告警、归属与复核结果。模拟分析抛出异常时继续交付文字并告警，模拟复核修改结果后抛出异常时保留原归属并告警。复核异常用例先复现未捕获异常，再验证回退。

本机完整构建与 16 项 CTest 通过。禁网使用默认 Whisper 和说话人模型转写 75.48 秒 ASCEND 开发录音，完整 JSON 与既有基线逐字段一致。CLI SHA-256 为 `1a0795ed5b8d5084bd07571b5565987c07c52b24b4e0923c1e54d4c1e23f571f`，输出与日志位于 `.cache/evaluation/speaker-adapter-final/`。替代模型的真实接入、输出契约和跨会议效果仍待验证。

### 2026-12-17 说话人适配器输出检查

分析和复核输出要求时间为音频范围内的有限非空区间，置信度有限，说话人标签与原标签不小于 -1。允许重叠，按开始时间稳定排序。无效分析结果保留文字并告警，无效或空的复核结果保留原始归属并告警。模拟适配器覆盖 NaN、无穷值、负时间、空区间、越界、非法标签、无效置信度、乱序和空复核，测试先失败后通过。

本机完整构建及 16 项 CTest 通过。禁网使用默认模型重跑 75.48 秒 ASCEND 开发录音，完整 JSON 与上一版逐字段一致。CLI SHA-256 为 `e0b94678398b7a7eccf6dbc6506a1ef0bfcdefb69ebcf50b1b2c01a2d38718a7`，结果 SHA-256 为 `45f25a7937d5b44e4bce6411aea5ad0eb099b58b2a9ac14dc70978c1ba2126b7`，记录位于 `.cache/evaluation/speaker-contract-final/`。完整 R8001 回归两次因 macOS 内存压力升至 2 而被评测器中止，第二次运行至 12/68 个转写窗口，日志分别位于 `.cache/evaluation/speaker-contract-r8001-full-dev/` 和 `.cache/evaluation/speaker-contract-r8001-retry-full-dev/`。长会议的本轮结果尚未取得，真实替代模型及其跨会议表现仍待验证。

### 2026-12-17 段落原音导出

MTG-02 和 AGT-01 的原音导出子项使用现有 S1 公开稿件验证。禁网 MCP stdio 会话通过 `list_transcripts` 和 `read_transcript` 取得第 0 段及原音 SHA-256。新仓库命令按该段落导出 330–10,360 毫秒，WAV 的 160,480 个 PCM 采样与原录音逐样本一致。WAV SHA-256 为 `af898da50092b88054f2e9f9d1ada29079a8ca8c079526da9da54d950e7f9a59`。脚本和日志保存在 `.cache/evaluation/agent-paragraph-excerpt-20261217/`。

运行 `python3 tests/test_extract_paragraph.py` 可复测。七项用例使用真实 FFmpeg，覆盖采样一致性、指纹不匹配、已有输出、原音时长不足、段落 ID 重复、空区间和多音轨。本次使用已生成的 S1 稿件，未重新运行 ASR 或评价归属准确率。 [使用命令](../03-design/01-runtime-contracts.md#按段落截取原音)

### 2026-12-17 共享文件任务指定语言

AGT-01 和 AGT-02 的任务选项回归覆盖 MCP 提交和 CLI 重试。禁网使用公开 CoVoST 录音、真实 MCP stdio、原生 CLI 和临时 SQLite 任务库。MCP 提交指定英文、术语和关闭说话人分析，CLI 重试沿用三项设置。旧格式任务省略语言字段，重试使用自动识别。无效语言在任务入库前被拒绝。

探针在 FFmpeg 转换阶段注入失败，以核对模型运行前的参数传递和持久化。完整 CTest 17 项、MCP stdio 6 项通过。探针不计入识别准确率。脚本和输出保存在 `.cache/evaluation/task-language-20261217/`。 [任务契约](../03-design/01-runtime-contracts.md#macos-文件任务)

### 2026-12-17 CLI 和 MCP 文件任务进度

UX-02 和 AGT-01 的查询子项用 75.48 秒公开 ASCEND 录音验证。禁网运行真实 FFmpeg、VAD、原生任务控制器和 MCP stdio，解码器由可取消的测试替身提供结果。MCP 和 CLI 都看到转写与复核阶段，各规划四个窗口。CLI 取消后，两端都报告 `cancelled`。MCP 重试产生新任务，CLI 可读到已发布稿件。两个终态均已清除窗口进度。

完整 CTest 17 项和 MCP stdio 7 项通过。测试替身用于控制进度并触发复核，真实 Whisper 的时延与识别质量待实测。探针和日志保存在 `.cache/evaluation/task-progress-20261217/`。 [状态契约](../03-design/01-runtime-contracts.md#macos-文件任务)

### 2026-12-17 桌面共享文件任务进度

桌面通过 `task run --progress` 消费与 CLI 状态查询、MCP 相同的阶段和窗口计数。Swift 测试覆盖转写百分比、复核计数、在收到进度后取消、进度日志与标准输出隔离以及完成稿导出。完整 Swift 测试 48 项和 CTest 17 项通过。

禁网原生探针使用 75.48 秒公开 ASCEND 录音、真实 FFmpeg 和 VAD、可取消解码替身。进度流先报告转写再报告复核，最后一个复核快照为 4/4，发布成功。默认 CLI 前台调用仍输出首尾两行。探针、事件和日志在 `.cache/evaluation/desktop-structured-progress-20261217/`。真实模型和桌面手动操作仍待验证。 [状态契约](../03-design/01-runtime-contracts.md#macos-文件任务)

### 2026-12-17 桌面文件任务故障提示

UX-02 的缺模型与缺 FFmpeg 子项使用 75.48 秒公开 ASCEND 录音、真实 macOS 桌面 App 和原生 CLI 验证。用 `--file-replay` 启动禁网测试包，分别指向空模型缓存和禁用 FFmpeg 执行。面板显示「缺少转写模型，请重新打开应用」和「缺少 FFmpeg，安装后重试」。CLI 查询相同任务返回 `failed` 以及对应的 `model_unavailable` 或 `ffmpeg_unavailable`。两次均无桌面导出，原音逐字节相同。缺模型任务的 CLI 取稿也失败且标准输出为空。

测试先复现非零退出掩盖结构化错误，再验证一致任务 ID、失败无导出、非零退出拒绝成功事件及取消回归。Swift 51 项和 CTest 17 项通过。日志、状态和截图保存在 `.cache/evaluation/desktop-file-task-failure-20261217/`。本轮覆盖故障识别和恢复提示，实际安装后重试及不可写目录仍待验证。

### 2026-12-17 只读目录的桌面稿件交付

UX-02 的回归测试先复现只读目录返回保存权限错误，再验证 App 保留当前稿件、时间戳及原音指纹。向其他目录导出同一稿件时生成 JSON 和纯文本并保留两处已有稿件。原音的 SHA-256 一致。Swift 53 项通过，包含深色模式正文颜色和保存入口检查。

在禁网桌面包中回放 75.48 秒公开 ASCEND 录音。使用真实 FFmpeg、VAD、任务库与解码替身。只读目录显示四个段落和「保存稿件…」，CLI 可按同一任务 ID 读取原稿。可写目录自动生成 JSON 和纯文本，原音和同名旧稿均保留。截图及日志在 `.cache/evaluation/desktop-file-read-only-20261217/`。另选目录的文件写入由 Swift 测试验证，系统选目录对话框尚未手动走查。

### 2026-12-17 强制取消清理中间 WAV

UX-02 和 AGT-01 的强制取消回归在禁网环境运行原生任务控制器。转码替身写入部分 PCM 后挂起工作进程，通过另一个 CLI 进程取消，触发控制器的超时终止。基线留下系统临时目录中的部分 PCM。修复版返回 130，任务状态为 `cancelled`，任务目录和隔离的系统临时目录均无残留，原音 SHA-256 一致，取稿命令失败且标准输出为空。

控制器异常退出后直接重试和先取消再重试两条回归路径均通过。原生 CTest 17 项通过。本次验证强制清理，不测实际 VAD 或模型的取消时延。 [复现脚本](../../tests/file_task_orphan.py)

### 2026-12-17 已完成任务的字幕交付

AGT-01 的字幕子项用实际 Whisper Q5 转写的公开 CoVoST 2 第 681 条稿件验证。将已生成稿件载入隔离任务库，通过禁网的原生 CLI 和 MCP stdio 分别读取同一任务。SRT 和 WebVTT 对应的跨入口输出逐字节一致。FFprobe 读得字幕起点 0.980 秒、时长 2.940 秒，与稿件区间一致。隔离环境没有原录音或模型目录，任务库仍只有原任务。

CTest 18 项、MCP stdio 8 项通过，覆盖说话人标签、重叠、WebVTT 转义、空稿、旧版段落稿、取消任务及未授权访问。复现脚本、日志和字幕保存在 `.cache/evaluation/task-subtitles-20261217/`。本轮使用已生成的稿件，完整十项 Agent 验收和长会字幕质量待测。

### 2026-12-17 MCP 文件任务原音

AGT-01 和 MTG-02 的取音操作在禁网环境通过实际原生 CLI、MCP stdio 与 FFmpeg 验证。将已生成的 S1 公开稿件载入隔离任务库，使用 `read_file_task` 取得第 0 段引用，再以独立授权的录音 ID 调用 `read_file_task_audio`。返回的 WAV 与 CLI 截取产物逐字节一致，330–10,360 毫秒的 160,480 个采样亦与原录音逐样本一致。WAV SHA-256 为 `af898da50092b88054f2e9f9d1ada29079a8ca8c079526da9da54d950e7f9a59`。

9 项 MCP stdio 和 7 项裁剪回归通过。授权及指纹失败时不返回音频。复现脚本和日志在 `.cache/evaluation/mcp-paragraph-audio-20261217/`。这次复用了已生成的稿件。真实多人会议的归属准确率和用户在客户端的播放操作仍待验收。

### 2026-12-17 Agent 本机纠错开关

AGT-01 的纠错开关使用实际 Whisper Q5 生成的 CoVoST 2 第 681 条稿件验证。通过隔离任务库、真实原生 CLI、MCP stdio 和 Swift 校对程序执行原稿读取、显式校对和服务失败回退。测试进程只允许本机回环通信。模拟 Ollama 的 HTTP 200 响应使结尾标点生效，HTTP 503 使该批次保留原文并设置 `correction_fallback`。原稿读取未调用服务。段落 ID、毫秒范围、说话人、重叠标记和原音指纹一致，任务库中的原始稿件逐字节一致。

Swift 54 项、MCP stdio 10 项通过。回归覆盖授权、停用、回退和稿件身份。真实 Qwen3 0.6B 的回放在模型加载后 2.10 秒触发本机内存压力保护，未返回校对稿。脚本及日志在 `.cache/evaluation/agent-local-correction-20261217/`。实际纠错收益与长稿耗时仍待计分。

### 2026-12-17 AGT-01 十项操作回放

在 M2 Pro、16 GB 上执行禁网 CLI 与 MCP stdio。短文件使用 CoVoST 2 第 681 条和 Whisper Turbo Q5，字幕、结构化稿件和回听复用 S1 已生成稿件。运行中的窗口进度使用 75.48 秒 ASCEND 录音与可取消解码替身。另用 60 分钟 ASCEND 拼接录音执行真实 VAD 阶段取消。隔离的 Ollama 试验仅允许回环通信。

| 操作 | 结果 | 证据 |
| --- | --- | --- |
| 普通文件 | 实测通过 | 首次因本机内存压力中止，恢复后真实任务 1.67 秒出稿。11 个参考词匹配，MCP 可按任务 ID 读取 |
| 中英术语 | 部分验证 | 两次尝试均保留「项目 Alpha，赛轮 SAP」。目标词识别待用对应录音核对 |
| 字幕 | 实测通过 | SRT、WebVTT 的 CLI 与 MCP 产物逐字节一致，FFprobe 能解析 |
| 结构化稿件 | 实测通过 | CLI 与 MCP 的段落及原音指纹一致，稿件 ID 匹配 JSON 字节指纹 |
| 纠错开关 | 部分验证 | 模拟回环服务已验证开启、关闭和失败回退。真实 Qwen3 0.6B 在 2.05 秒因内存压力中止 |
| 查询长任务 | 部分验证 | 真实 60 分钟任务可报告 `running`。四个转写窗口的进度通过替身验证，真实长文件窗口进度待测 |
| 取消 | 实测通过 | 60 分钟拼接录音在真实 Silero VAD 阶段收到 MCP 取消后，3.16 秒内返回 CLI 130。取稿被拒绝，暂存目录已移除 |
| 重试 | 实测通过 | 重试首次中断的任务，新 ID 关联原任务，1.49 秒交付完整稿件。CLI 与 MCP 原音指纹和段落一致 |
| 失败解释 | 实测通过 | 缺模型返回 `model_unavailable`，无成稿。未授权任务无法读取 |
| 原音引用 | 实测通过 | MCP 返回的 160,480 个 PCM 采样与原音逐样本一致 |

七项取得实测证据，三项取得部分证据。回放由开发侧脚本执行，仍需由独立 Agent 仅凭公开说明走完十项并记录干预次数。脚本、资源采样、稿件和日志在 `.cache/evaluation/agent-acceptance-20261217/`。

### 2026-12-17 长录音准备状态和跨入口取消

AGT-01 与 UX-02 的准备阶段用 60 分钟 ASCEND 拼接录音回放。候选 CLI 在禁网环境使用真实 FFmpeg 和 Silero VAD。CLI `task run --progress`、CLI `task status` 和 MCP `file_task_status` 都返回 `preparing`，计数为 0/1。进入 VAD 后由 MCP 取消，3.18 秒后 CLI 返回 130。终态为 `cancelled`，取稿被拒绝，任务暂存目录已清理。

准备阶段的转写器、桌面标签和 MCP 契约均先测试失败再修复。CTest 18 项、Swift 55 项、MCP stdio 10 项通过。桌面标签由 Swift 用例验证，真实模型的长录音窗口进度和长任务成稿仍待测。原生候选 SHA-256 为 `38f11ac8b37e0687a8dc80dce98c39d93e2770a171e275429420649d20376fff`，拼接音频 SHA-256 为 `95bb756bded5f20233f5ea07f5b8fd82cb1bb9c37b4e7f1cd19747c5ef88c9dd`。脚本、日志和结构化结果保存在 `.cache/evaluation/task-preparing-20261217/`。 [状态契约](../03-design/01-runtime-contracts.md#macos-文件任务)

### 2026-12-17 本机纠错保留币种和星期

COR-01、COR-02 的候选注入先复现四种金额单位变化和英文星期变化被听写与会议稿采纳。修复后，共用的轻量校验拒绝美元与欧元互换、币种代码变化、删除「元」及改变中英文星期。补标点、调整大小写与星期内部空格的回归仍通过。完整 Swift 55 项通过。本轮验证规则和回退行为，真实模型的净收益与误改率仍待评分。 [模型研究](../EVALUATION.md#qwen3-06b-q4-correction-candidate-2026-12-17)

禁网 MCP 联调使用真实 Swift 校对程序及模拟回环服务。模拟服务同时改币种和星期时，校对稿保留原段落。只改标点时采纳结果，HTTP 503 时回退。三次调用后仍可取到同一原稿，原稿字节、段落 ID、说话人及原音引用保持一致。脚本与结果在 `.cache/evaluation/qwen06-q4-correction-20261217/fact-guard-mcp.py` 和 `fact-guard-mcp.json`。

### 2026-12-17 Qwen3 Q4 本机纠错实测

AGT-01 通过真实 MCP、Swift 和 Ollama 处理 CoVoST 2 第 681 条已有原稿。开启 Metal Flash Attention 与 Q8 KV 缓存后，本机压力 2 级时校对调用在 0.906 秒返回，未回退。参考的 11 个英文词仍全部匹配，原稿字节、原音指纹和段落引用一致。MCP 关闭纠错时可直接读取同一原稿。单条录音验证用户路径和保留原稿行为。

COR-01 与 COR-02 的固定 12 段 ASCEND 对照使用相同模型和缓存设置。听写候选全部含推理标记并被拒绝，会议响应校验失败后交付原稿。混合 CER 维持 10.59%，纠错收益为 0%，低于 20% 目标。听写请求中位 0.624 秒，最大 0.700 秒。会议单批耗时 3.090 秒。实际松键时延、长会议纠错耗时及正式误改率仍需测试。 [模型研究](../EVALUATION.md#qwen3-06b-q4-correction-candidate-2026-12-17)

### 2026-12-17 说话人分析进度

在禁网环境使用 75.48 秒公开 ASCEND 录音、真实 Silero VAD、Pyannote、ERes2Net 和 Whisper Turbo Q5。CLI 进度流从 `preparing` 进入 `analyzing_speakers`，观察到 1/16 至 16/16 个块，随后转写 4/4 个窗口并交付稿件。MCP 在运行中查询到 1/16，完成后查询到 `succeeded`，终态没有进度。原音指纹一致，稿件有说话人归属。短回放与长录音转写有时间重叠，结果用于验证状态、稿件和归属字段。

原生、Swift、MCP 对新增阶段的测试先失败再通过。CTest 18 项、Swift 55 项、MCP stdio 10 项通过。Swift 用例覆盖桌面「正在分析说话人」和对应百分比。候选 SHA-256 为 `355bb39935e2dbb3b3d01c226525bc032078201c326a23687f3b69d1db764870`。脚本、事件和稿件保存在 `.cache/evaluation/long-model-progress-20261217/`。 [状态契约](../03-design/01-runtime-contracts.md#macos-文件任务)

### 2026-12-17 60 分钟真实模型回放

在 M2 Pro、16 GB 上禁网回放 60 分钟 ASCEND 拼接录音。旧候选 `5783595` 的原生 CLI 使用真实 FFmpeg、Silero、Pyannote、ERes2Net 和 Whisper Turbo Q5。MCP 在转写时查到 9/167 个窗口，在 86/167 时请求取消。运行共 486.48 秒，已超过 360 秒开发目标，未生成完整稿。CLI 返回 130，暂存目录清理，另行取稿被拒绝。MCP 取消调用 0.023 秒返回，这个时间仅涵盖状态更新。

运行中观测到的系统内存压力均为 2 级。六分钟后另起短回放验证新进度阶段，两次回放有时间重叠。该开发回放定位长任务耗时和验证取消路径。正式 60 分钟和 120 分钟交付测试仍需独占测量。日志、状态和取消响应保存在 `.cache/evaluation/long-model-progress-20261217/`。 [Benchmark 口径](04-benchmark.md#计分与计时)

### 2026-12-17 Apple Silicon 说话人分析提速

M2 Pro 上的 26 分钟 AliMeeting 禁网对照中，Pyannote 与 ERes2Net 各使用 4 线程后，说话人分析从 73.20 秒降至 52.92 秒。461 个区间与标签一致，DER 均为 35.20%。完整 18 项 CTest 通过。使用新候选重放 75.48 秒 ASCEND 文件，输出 JSON 与 2 线程对照一致。MCP 查询到说话人进度 1/16，CLI 完成 4/4 个转写窗口后交稿，终态可查询。新候选 SHA-256 为 `e36ada498e75942ddd601c60fd3bb50fffd6af26b532bce85ad3d2d240c4a293`。 [研究记录](../EVALUATION.md#apple-silicon-speaker-analysis-threads-2026-12-17)

### 2026-12-17 60 分钟拼接录音完整交付

用 `40b6c03` 对应的 arm64 候选在 M2 Pro、16 GB 上禁网处理 60 分钟 ASCEND 拼接录音。实际用时 748.31 秒，距 360 秒目标差 388.31 秒。系统内存压力采样为 1 至 2 级，`time -l` 的最大 RSS 为 977,125,376 字节。说话人分析进度抵达 809/809。稿件报告转写 167 窗，共重试 98 次，其中 69 次在首轮进行，29 次在后续复核阶段进行。

任务终态为 `succeeded`。独立查询和取稿成功，929 个段落的最后结束位置为 3,599,995 毫秒。原音指纹一致，暂存目录已清理。CLI 采样在 166/167 后直接观察到复核阶段，原回放脚本要求观察到 167/167，因而在任务成功后提前退出。以持久化状态和稿件计数复核后保留了交付证据。拼接音频用于开发性能验证，完整人工标注会议的质量与 120 分钟交付仍待验证。

原音 SHA-256 为 `95bb756bded5f20233f5ea07f5b8fd82cb1bb9c37b4e7f1cd19747c5ef88c9dd`，稿件为 `ae091c40a02c63f72978e45fe5dfb38af4439145bf03e211c99779e54a6475c0`。日志、稿件和复核汇总在 `.cache/evaluation/native-acceleration-20261217/`。 [计分与计时](04-benchmark.md#计分与计时)

### 2026-12-17 Apple Silicon 默认复用语言检测编码

Apple Silicon 上的 Whisper 自动语言识别复用首窗编码。原生测试先复现自动路径调用常规解码，再检查自动路径复用、指定语言走常规解码，以及语言准备失败或取消时停止调用。18 项 CTest 通过，CLI 和桌面辅助进程均构建成功。

禁网的正常 CLI 文件任务重跑 CoVoST 2 英文第 681 条，自动语言识别的交付 JSON 与基线逐字节一致。该短回放与 60 分钟评测有时间重叠，短回放只用于验证功能。CLI SHA-256 为 `a5060413242406f1b86660762a61a072ab1a88789a255d1315b31c7dc20e3485`，稿件 SHA-256 为 `d8380edc836ab9bb8b6a6c67a061f54b914c3dde407e53714bc183544c047d1b`。桌面实际麦克风时延与 60 分钟优化后的交付时限仍待确认。 [配对研究](../EVALUATION.md#reusing-whispers-language-detection-encoding-2026-12-17)

### 2026-12-17 语言检测编码复用的 60 分钟配对

同一份 60 分钟 ASCEND 拼接录音用四线程说话人分析和 Whisper Turbo Q5 完成禁网配对。编码复用候选耗时 580.96 秒，前一轮基线耗时 748.31 秒，实测缩短 167.35 秒，仍超出 360 秒交付目标 220.96 秒。两份交付 JSON 逐字节一致，含 929 个段落、661 个说话人区间、1,189 个识别片段和 98 条重试记录。末段结束于 3,599,995 毫秒。

两轮的系统内存压力均为 1 至 2 级。编码复用回放与短文件验证和构建有时间重叠，耗时用于开发参考。候选 SHA-256 为 `c0830eca0d326c3b67832373336365a22ac68db8cc18567b4edfe7054a3b27c1`，稿件 SHA-256 为 `ae091c40a02c63f72978e45fe5dfb38af4439145bf03e211c99779e54a6475c0`。对照汇总在 `.cache/evaluation/whisper-reuse-encoder-20261217/hour-comparison.json`。

### 2026-12-17 Apple Silicon 默认复用同窗重试编码

文件解码成功后若立即重试同一音频窗口，Apple Silicon 上的 Whisper 会在原编码仍可用时复用编码。未成功解码、延迟复核和编码偏移变化时重新准备所需的输入。原生回归先复现没有调用同窗重试的问题，再验证重试时的取消和故障行为。18 项 CTest 通过，桌面辅助进程构建成功。

正常 CLI 禁网重跑 ASCEND `spk12` 第 1 场混说录音。交付 JSON 与基线逐字节一致。CLI SHA-256 为 `489cea273c76b30695a06bdfcf499ba6f587123eba8acf8ba76b7d9d4719f050`，稿件为 `d7a0cbdde785f6748bb16a95db6838fb6dafd95fd04c0ad90aa1ecc2c34e3e7a`。短回放和构建与长录音实验有时间重叠。 [实验记录](../EVALUATION.md#reusing-whisper-encoding-for-immediate-retries-2026-12-17)

### 2026-12-17 同窗重试编码复用的 60 分钟配对

使用同一份 60 分钟 ASCEND 拼接录音、Whisper Turbo Q5 和四线程说话人分析进行禁网回放。实验候选完整交付耗时 525.88 秒，前一轮仅复用语言检测编码时为 580.96 秒，实测减少 55.07 秒。距 360 秒目标仍差 165.88 秒。69 次首轮重试均复用编码，29 次延迟复核仍单独解码。交付 JSON 逐字节一致，含 929 个段落和 661 个说话人区间。两轮采样到的内存压力均为 1 至 2 级，本轮与产品构建和短文件验证重叠。

实验候选 SHA-256 为 `f62687c1b0b38c87478aadb4c2cda3e3cf951ba6df22c3416b66841daa6fb069`，稿件为 `ae091c40a02c63f72978e45fe5dfb38af4439145bf03e211c99779e54a6475c0`。运行日志、稿件、资源采样和 `hour-comparison.json` 保存在 `.cache/evaluation/whisper-reuse-retry-20261217/`。 [实验记录](../EVALUATION.md#reusing-whisper-encoding-for-immediate-retries-2026-12-17)

### 2026-12-17 60 分钟文件转写分阶段计时

沿用同窗编码复用与 5 束重试，在 M2 Pro 上完成同一份拼接录音的禁网计时。交付耗时 503.29 秒，较 360 秒目标多 143.29 秒。929 段稿件 JSON 与上一轮逐字节一致。首轮除重试外耗时 273.19 秒，首轮 69 次重试耗时 38.21 秒，延迟复核阶段耗时 48.90 秒，其他阶段合计 142.99 秒。系统内存压力采样为 1 至 2 级。两次同策略回放相差 22.59 秒，后续性能判断需结合多次对照。 [分阶段研究记录](../EVALUATION.md#full-hour-timing-breakdown)
