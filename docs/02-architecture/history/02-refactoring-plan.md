# asr-tool 重构实施方案

> 历史资料。文中的路径和支持范围以当时为准，当前版本见 [3.0.0](../../releases/v3.0.0.md)。

2026-12-21 已拆分纠错适配器、会议导航、原生分窗与归属，统一实时复核判定和构建清单。[实际目录](../04-domain-map.md)及[验证范围](../../04-testing/records/01-2026-12-21.md#2026-12-21-本机候选冻结)以本机候选为准。下文的完整会话迁移、跨平台构建和设备验收尚未全部执行。

2026-12-15 · 原始实施计划。按仓库当前的 CLI、macOS 桌面听写和桌面文件转写推进。 [架构现状](01-architecture-design.md) · [运行契约](../../03-design/01-runtime-contracts.md) · [验收记录](../../04-testing/03-acceptance-records.md)

本文用于现有实现的局部修复和迁移。新能力、模型与入口的选型按 [目标架构与适配器边界](../03-target-architecture.md) 的端到端切片和产品硬指标验证。

## 目标与基线

优先解决三条直接影响维护与交付的链路。纠错结果在写回之前可验证，开始和结束听写的规则能在脱离 AppKit 的测试中被复现，C++ 的 CLI、桌面引擎和评测执行同一套生产版实时复核判定。目录按实际文件归属逐步收拢，第一轮沿用现有 Swift package targets、CMake 入口和可执行文件名。

开始实施时核对 `git status --short --branch`、当前提交、暂存前后差异和未跟踪文件。预期基线为 `1144819` 加现有桌面工作区。独立 checkout 需要包含这些桌面源码和构建文件，单独检出 `1144819` 缺少桌面实现。用同一份源码构建 CLI 和完整 `.app`，记录二进制哈希、模型、平台及样本。现有已安装产物的回放记录可用于复现和诊断。

兼容性验收覆盖 CLI 参数、退出码、四种输出和公开 JSONL，App 继续按约定处理右 Option、写入范围、剪贴板和本地转写。候选修复应改变两个可观察结果，危险校对保留原文，桌面 helper 的 stdout 每行都可解析为 JSON。重构测试对联网分别使用显式关闭和启用本地模拟服务。 [产品边界](../../01-requirements/01-product-scope.md) · [目标态硬指标](../../01-requirements/02-product-goals.md)

## 第一阶段 · 修复已证实的问题并建立候选构建

1. **纠错保护。** 从 `NET-03` 两个失败样例开始，给实时 `Transcript.correct` 和文件校对入口加回归。把共用的数字和否定保护放到 `DictationCore` 中独立的候选校验规则，在应用修改前执行。首轮用确定性规则保护阿拉伯数字、中文数字及常见中英文否定表达，包括英文缩写和同一句中移动否定位置的反例。核对按顺序的受保护内容及其所属语句，遇到有歧义的改写保留原文。用原样返回、标点和可信同音字的正例验证基本可用性。文件保留现有轻度编辑约束、段落 ID、时间、说话人及重叠。`CorrectionClient` 负责传输和响应解析，已存在的 `correctMeeting` 调用点可在此阶段直接复用纯规则。 [实时应用点](../../../src/apps/macos/Sources/DictationCore/Dictation/Transcript.swift) · [文件应用点](../../../src/apps/macos/Sources/DictationCore/Meetings/MeetingDocument.swift) · [NET-03](../../04-testing/02-test-cases.md#net-03)
2. **引擎协议。** 在真实 helper 进程测试中逐行严格解析 stdout。先查回放入口调用的 `AudioReader`，将该入口的诊断输出定向到 stderr，核查其他依赖和失败路径是否也写 stdout。保持 stdout 只发已有命令对应的状态和转写事件。Swift 的行缓冲与宽容解析可继续处理异常输入，验收直接读取 helper 实际输出。测试完整回放、2.5 秒中途停止、同进程第二轮及退出，单独记录等待 `ready` 时间。 [回放入口](../../../src/apps/engine/desktop_service.cpp) · [音频读入](../../../src/adapters/media/audio.cpp) · [REPLAY-01](../../04-testing/02-test-cases.md#replay-01)
3. **持续验证。** 让 `macos/**` 触发桌面 CI 检查，在支持桌面候选的 runner 上跑 `swift test`、显式编译 helper 和 `.app` 组装与签名校验。CLI 矩阵继续提供 Linux、macOS 和 Windows 的构建证据。公开样本回放可在有模型缓存的 runner 或目标 Mac 完成，标注真实执行环境。首次构建若卡在 sherpa-onnx，记录依赖阶段与错误，可用哈希已核对的依赖缓存复跑。 [现有 CI](../../../.github/workflows/ci-build-all.yml) · [构建脚本](../../../tools/build/build-macos-app.sh) · [BUILD-02](../../04-testing/02-test-cases.md#构建与质量)

阶段完成时，记录 `NET-02/03`、`REPLAY-01`、`BUILD-01/02`。用该候选跑一轮真实右 Option、麦克风、编辑器选区和松键后手动编辑。把这里得到的设备行为和计时作为下一阶段对照。 [真实 macOS 操作](../../04-testing/02-test-cases.md#真实-macos-操作)

## 第二阶段 · 把听写会话从 AppController 抽出

在 `DictationCore` 增加一个会话类型，复用现有 `Transcript`、`CorrectionTask` 与选区规则。会话接收平台无关事件，输出需要执行的动作与状态。由现有 `@MainActor` 控制器负责事件顺序，调用实际组件，并把操作结果送回会话。单元测试可直接按顺序送入事件，控制超时与迟到响应。

| 归属 | 迁移后负责 |
| --- | --- |
| 听写会话 | 空闲、等待就绪、采音、收尾、完成的状态转换。决定何时发开始和停止、何时接受纠错、用户接管后何时取消和结束、何时写入或复制 |
| `Transcript` | 维护单句本地版本、文本与候选版本。接收合格候选后更新当前文本 |
| `AppController` | 绑定菜单、窗口、权限、快捷键和会话组件。保留文件任务入口，按会话输出更新 UI，记录可复核诊断 |
| `EngineService`、`TextInsertion`、`CorrectionClient` | 分别管理进程与 pipe、AX 选区及事务、HTTP 请求。计时、Task 取消、写入结果和失去焦点由相应组件执行并回报 |

迁移分两次。先搬开始、就绪与停止判定，覆盖模型未就绪先松键、启动后立即松键、设备错误及下一轮重新开始。再搬本地排空、纠错和写入收尾。会话以本轮标识和 utterance revision 核对返回值，过期计时或旧纠错只能被丢弃。引擎事件继续以进程 generation 过滤旧进程，并在同一 helper 的 `ready` 和 `run_end` 等边界验明归属。仅在现有协议无法区分有效事件时，再提出协议演进。

| 顺序用例 | 可观察结果 |
| --- | --- |
| 按下 → 松键 → 引擎才就绪 | 这轮未发送 `START`，下一次长按可开始 |
| 松键 → 本地仍在收尾 → 用户修改草稿 → 旧纠错返回 | 本轮写入权限失效，草稿保留，剪贴板和悬浮窗没有后续动作 |
| 本地结束 → 纠错超时 → 纠错迟到 | 交付一次可用文本，迟到结果不会重开会话 |
| 文本已收到 → AX 写入仍未确认 → 用户取消或切换焦点 | 丢弃未确认的本轮更新，等待过期回调后再次开始可正常写入 |
| 正常完成两次 → 一次主动停止 | 每轮独立，停止和完成动作各执行至约定次数，直接输入与悬浮模式的剪贴板结果符合各自规则 |

完成时重跑 Swift 测试和 `DESK-01` 至 `DESK-05`。`DESK-04` 同时需要可控顺序测试和目标编辑器实测。对照前一阶段记录的首字、停录、final 延迟与失败次数。 [手动编辑用例](../../04-testing/02-test-cases.md#desk-04) · [性能测量](../../04-testing/01-acceptance-criteria.md#质量测量和放行)

## 第三阶段 · 统一 C++ 实时复核和构建归属

1. 从 `TranscriptionResult` 到 `LiveReviewResult` 提取一处复核判定。先锁定低置信、重复、`.65` 边界与转写失败，再让 CLI、helper 和 `live_replay_candidate` 的生产策略走同一个函数。评测如有刻意使用不同策略的实验模式，仍由实验入口显式选择。 [实时 CLI](../../../src/apps/cli/main.cpp) · [桌面引擎](../../../src/apps/engine/desktop_service.cpp) · [评测回放](../../../lab/experiments/recognition/live_replay.cpp)
2. 在独立切片内建立生产共享 CMake 目标，逐步收拢重复列出的源码及链接依赖。平台采集和入口装配留在各目标，保留 Linux/Windows 动态库复制、RPATH、安装产物和编译器选项。评测候选 `whisper_vad_candidate`、`whisper_no_history_candidate` 通过宏重新编译 `transcriber.cpp`。迁移时给实验变体明确的编译入口，分别验证宏确实作用于该源文件。 [目标及实验定义](../../../CMakeLists.txt) · [受宏影响的实现](../../../src/domains/transcription/transcriber.cpp)
3. 在同样音频与模型下比较迁移前后的 CLI 文件产物和生产回放结果。核对事件的版本、时间范围、复核原因和正文。比较不同入口时按对应契约去除运行时采集指标，分别报告首字、final、内存及模型加载次数。至少显式构建两个宏候选、`live_replay_candidate` 和桌面 helper，并运行 `LIVE-01`、`REPLAY-01`、`CLI-01/02` 和 `BUILD-01/02`。

## 验收与回退

| 改动切片 | 留存证据与回退点 |
| --- | --- |
| 纠错、协议与 CI | 分别评审和留存测试记录。候选存在文字保护或协议回归时，用对应切片前的产物复现差异，保留独立已通过的修复，下一版重跑受影响用例 |
| Swift 会话迁移 | 保留本阶段前已验证的完整 `.app`，以同一份录音和编辑器草稿 A/B 核对。回退失败切片时恢复此前的控制器入口，整包切换 App 和 bundled helper |
| C++ 规则及构建 | 保留迁移前的候选产物和测试输出。出现平台链接或实验变体退化时，优先只回退构建目标迁移，单独验证可复用的判定函数是否仍通过 |

交付记录写入现有验收页。每个切片附源码版本、样本与模型指纹、通过和失败项。发布前用同一候选完成真实设备操作与短、长会议的相关回归。会议准确率按 `Q-01` 至 `Q-03` 与 `v2.0.0-rc.2` 同条件比较，历史会议数据用于参照，当前候选结果单独记录。 [用例与命令](../../04-testing/02-test-cases.md) · [验收记录](../../04-testing/03-acceptance-records.md)
