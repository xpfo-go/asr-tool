# 架构设计与目录评审

> 历史资料。文中的路径和支持范围以当时为准，当前版本见 [3.0.0](../../releases/v3.0.0.md)。

本文保留迁移前的评审与文件名。当前入口与依赖请查[业务代码地图](../04-domain-map.md)。

2026-12-15 · 现状基于 `1144819` 和工作区中的桌面端实现。最后一节为建议实施顺序。

新设计的能力边界与选型顺序见 [目标架构与适配器边界](../03-target-architecture.md)。

## 当前调用关系

```mermaid
flowchart TD
    CLI["CLI · main.cpp"] --> File["文件识别 · Transcriber"]
    CLI --> Live["流式识别与复核 · StreamingTranscriber / LiveReviewQueue"]
    App["macOS App · AppController"] -->|"进程 stdin / JSONL stdout"| Engine["asr-engine · desktop_service.cpp"]
    Engine --> Live
    App -->|"文件转写启动 bundled asr-tool"| CLI
    App -->|"仅可选文字纠错"| Provider["配置的文字服务"]
    File --> Models["FFmpeg / Whisper / sherpa-onnx"]
    Live --> Models
    Live --> Capture["AVFoundation 麦克风或本地回放"]
```

| 模块 | 当前目录与入口 | 归属评审 |
| --- | --- | --- |
| 文件转写与会议归属 | `src/transcriber.cpp`、`src/meeting.cpp`、`src/speaker_refinement.cpp`、对应 `include/` | 窗口、时间戳和归属规则已有独立入口。`Transcriber` 同时承载 Whisper 调用和文件编排，涉及模型替换或复核时会跨多段规则，现阶段按实际改动逐项隔离 |
| 实时转写 | `src/streaming.cpp`、`src/live.cpp`、`src/live_capture.mm`、`src/desktop_service.cpp`、`src/main.cpp` | 流式识别、复核队列与设备采集已有边界。CLI 和桌面辅助进程各写一份「低分、重复及置信门槛」判定，两套 CMake 目标还各列一份共享源文件 |
| 平台、模型和输出 | `src/audio.cpp`、`src/diarizer.cpp`、`src/model_manager.cpp`、`src/platform.cpp`、`src/output.cpp` | 外部依赖有明确落点。`output.cpp` 连接 CLI 文件格式和实时事件编码，公开字段变更需核对两个入口和 Swift 解码端 |
| 桌面听写与文件任务 | `macos/Sources/ASRDictation/`、`macos/Sources/DictationCore/` | AppKit 与 C++ 进程分开合理，已有 `EngineService`、`TextInsertion` 和 `FileTranscription`。`AppController` 同时决定会话状态、超时、纠错任务、浮窗状态及剪贴板动作。关键竞态缺少独立的可控测试入口 |
| 桌面文字纠错 | `DictationCore/Transcript.swift`、`MeetingDocument.swift`、`CorrectionClient.swift`、`CodexConfiguration.swift` | 同一 Swift target 同时放了状态、校对候选规则、HTTP 通信和配置读取。实时与文件的候选规则各自执行，保留数字和否定的共同约束已出现偏差 |
| 测试与研究 | `tests/`、`macos/Tests/`、`tests/evaluation/` | 单元测试、桌面夹具、公开评测目录有可识别入口。桌面夹具的完整操作和结果需要靠用例与记录连接到实际 `.app` |

## 最需要调整的边界

1. **按会话建模。** 由可独立测试的听写会话负责开始、请求停止、等待本地收尾、等待纠错、用户中断和完成。它接收引擎、键盘与焦点事件，决定写入、显示和复制动作。`AppController` 负责装配与界面，计时、AX、剪贴板、进程和网络由现有系统组件执行。用「松键后编辑草稿，随后收到旧纠错」检查新边界。 [现状入口](../../../src/apps/macos/Sources/ASRDictation/AppController.swift) · [DESK-04](../../04-testing/02-test-cases.md#desk-04)
2. **让两个纠错入口执行共同底线。** 实时和文件共用数字、否定和危险改写的最低保护。各自保留实时延迟与文件轻度编辑要求。`CorrectionClient` 负责请求、响应和传输异常，会话或文件用例在应用候选前调用规则。 [实时状态](../../../src/apps/macos/Sources/DictationCore/Dictation/Transcript.swift) · [文件规则](../../../src/apps/macos/Sources/DictationCore/Meetings/MeetingDocument.swift) · [NET-03](../../04-testing/02-test-cases.md#net-03)
3. **让 CLI 与桌面共用实时复核规则。** 先抽取同一份候选判定，给定同一解码结果时，两端应作出同一决定。再把真正共享的本地引擎源码收拢为 CMake 内部目标，两个入口各自装配采集、协议和错误呈现。变更后比较 CLI JSONL、桌面 helper replay 和各平台构建结果。 [CLI 入口](../../../src/apps/cli/main.cpp) · [桌面辅助进程](../../../src/apps/engine/desktop_service.cpp) · [构建配置](../../../CMakeLists.txt)

## 目录演进与验证顺序

短期沿用 `src/`、`include/`、`macos/`、`tests/`。先建立验收和会话测试入口，再按上面的实际职责从现有文件抽取。C++ 只有形成稳定的实时与会议职责边界后才为对应源码和头文件迁移目录。Swift 先在现有 targets 内就近归置文件，待依赖关系明确再决定是否需要拆 package target。

首个重构切片用 `DESK-04` 和 `NET-03` 锁住用户编辑优先、旧候选无效和原文保护。共享 C++ 规则时用 `LIVE-01`、`REPLAY-01` 和 `BUILD-01` 核对兼容性。默认模型、包格式、CLI 参数和公开数据字段在对应验收项中约束。 [测试用例](../../04-testing/02-test-cases.md) · [运行契约](../../03-design/01-runtime-contracts.md)
