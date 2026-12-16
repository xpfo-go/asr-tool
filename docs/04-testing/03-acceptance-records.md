# 验收记录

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

已在 macOS 构建开发候选 `firered_aed_gap_candidate`。选用 int8、1.5 秒停顿切窗、贪心解码。历史 ASCEND 开发集 CER 为 13.65%，同组 Turbo 为 24.34%，因此先复现这条路径。固定 FireRed 导出版本 `374cff185e952c40fcf2f6da972a3b6cf340608d`。镜像接口给出以下文件身份，文件齐备并校验后再运行。编码器下载达到 15,509,111 字节后超时，解码器传输也只取得部分数据。本轮无新模型分数。 [历史同组对照](../EVALUATION.md#native-aed-beam-experiment) · [权重来源与许可](../THIRD_PARTY.md)

| 文件 | 校验值 |
| --- | --- |
| `encoder.int8.onnx` | SHA-256 `54048d66b6e8f3c80ea7ce95efe794587b0fd81d7271651d0decd3803852ae82` |
| `decoder.int8.onnx` | SHA-256 `b840ce7196ae4a14d05ae84bbf56082b6b61ccec5610fda907dddbcea37354ff` |
| `tokens.txt` | Git blob `50ac9cbd43d638b58f875e90b118ad8c9be51718` |

下载断点在 `.cache/evaluation/firered-aed-int8-models/`。校验后使用 `tests/evaluation/evaluate.py run --candidate firered-aed --no-speakers --deny-network --cases 'ascend-*-mixed-dev'` 和新的 `--label`，指定该模型目录及候选二进制。完成开发组复现后再用独立组与 Turbo 同条件对照。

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

## 历史证据

- [公开评测](../EVALUATION.md) 记录公开样本的人工参考、分割、指标、耗时和产物指纹。
- [本地会议记录](../VALIDATION.md) 保存当时的真实会议、文字和归属观察。观点归属未通过可靠性验收。
- [归属改进记录](../ACCURACY-2026-10-16.md) 包含同音频候选比较、真实会议差异与分阶段公开复测结果。
- [桌面回放记录](../../macos/README.md#验证) 包含 Codex 编辑器与 WebKit 夹具的历史操作结果，真实麦克风与目标候选仍按本页跟踪。

## 新一轮记录格式

| 日期与用例 | 提交或产物 SHA-256 | 平台、样本与配置 | 结果与实际差异 | 证据或阻塞原因 |
| --- | --- | --- | --- | --- |
| 填实际执行项 | 填版本及工作区状态 | 填设备、模型、权限、断网或模拟服务以及输入 ID | 填通过、失败、受阻或未运行 | 填日志、报告、截图或复现步骤 |
