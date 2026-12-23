# 业务模块与依赖

从用户动作查找业务代码。跨入口的规则由相应模块负责。进程、数据库、音频设备与推理框架各有接入点。本文描述现有实现，长期方向见[目标架构](03-target-architecture.md)。

## 从任务找到代码

| 用户动作 | 业务判断 | 入口与实现 |
| --- | --- | --- |
| 提交、取消、重试、取回稿件 | [任务状态与重试条件](../../src/domains/jobs/file_task.hpp)和[识别选项](../../src/domains/transcription/file_options.hpp) | [CLI](../../src/apps/cli/file_task_command.cpp)解析参数，[执行器](../../src/apps/engine/file_task_runner.cpp)编排任务，[进程锁与启动](../../src/adapters/platform/worker_process.cpp)和[SQLite 原子写入](../../src/adapters/persistence/sqlite)保护并发与发布 |
| 选择推理设备 | [Whisper 设备选择](../../src/domains/transcription/inference.hpp)按设备可用性和内存预算选后端，[听写配置](../../src/domains/dictation/runtime.hpp)按实测数据选择流式模型 | [平台检测](../../src/adapters/platform/platform.cpp)读取设备信息，[hardware 命令](../../src/apps/cli/hardware.hpp)输出 JSON |
| 从音视频出稿 | [原生转写](../../src/domains/transcription)维护分窗、检测与解码接口，[模型管理](../../src/domains/models)负责准备资源 | [音频输入](../../src/adapters/media)接入文件，[Whisper](../../src/adapters/recognition/whisper)接入原生识别。[Qwen 文件工作进程](../../src/adapters/recognition/qwen/qwen_task.py)有独立的分窗和对齐实现 |
| 查找发言人、核对原音 | [会议归属](../../src/domains/meetings)对齐发言人与文字，[稿件](../../src/domains/transcripts)处理成段、查询与导出 | [声纹与分段](../../src/adapters/speakers/sherpa)提供证据。[原音位置](../../src/apps/macos/Sources/DictationCore/Meetings/RecordingLocations.swift)只在同一录音的打开窗口间共享，播放前仍核对指纹 |
| 实时听写和复核 | [听写](../../src/domains/dictation)管理实时队列，[纠错](../../src/domains/correction)判断是否接受改写 | [桌面服务](../../src/apps/engine/desktop_service.cpp)连接[采音](../../src/adapters/platform)和[识别器](../../src/adapters/recognition)，[Swift 听写核心](../../src/apps/macos/Sources/DictationCore/Dictation)控制定稿时限和写入范围 |
| 翻译实时字幕 | [译文质量与定稿覆盖](../../src/domains/translation)按原文修订号核对结果 | [翻译适配器](../../src/adapters/translation/live_translation.py)负责模型进程、排队、超时与事件读写 |
| 跨机器转写 | [远程任务](../../src/apps/mcp/hosted_tasks.py)管理排队、重试和过期，推理复用本机任务执行器 | [传输与存储](../../src/adapters/remote)供 [HTTP](../../src/apps/mcp/remote_api.py)、[CLI](../../src/apps/mcp/remote_cli.py) 和 [MCP](../../src/apps/mcp/remote_proxy.py) 使用 |
| Agent 和 HTTP 查询 | [检索](../../src/domains/transcripts/search.py)保留数字和英文单词边界，限制跨段拼接 | [MCP](../../src/apps/mcp)和 [HTTP API](../../src/apps/mcp/http_api.py)共用授权与分页规则，回听复用[音频工具](../../src/domains/transcripts/paragraph_audio.py) |

[Windows 托盘原型](../../src/apps/windows/dictation.cpp)单独构建，快捷键和录音设备的处理见[平台说明](../05-usage/platforms.md#windows-听写预览)。

## 资源与依赖

[模型需求](../../src/domains/models/catalog.py)按功能列出所需组件。[准备入口](../../src/modelctl.py)只处理模型名称，调用[缓存适配器](../../src/adapters/model_sources/cache.py)查找、校验和下载。CLI 和桌面从各自可执行文件定位脚本。缓存视图按脚本与登记表的内容区分，权重按内容复用。新增模型时在登记表固定来源和校验值，更新功能清单与调用入口，无需让构建脚本下载权重。

## 边界和验证

- [共享契约](../../src/contracts/native)只放多个原生模块共同使用的数据与取消、时间和音频接口。直接包含所需业务声明。任务状态属于 jobs，SQLite 负责事务。
- [macOS 工程](../../src/apps/macos/Package.swift)按 SwiftPM 组织。DictationCore 放纯规则，CorrectionAdapters 连接纠错服务，ASRDictation 处理交互。文件选择和听写预算已拆出，AppController 仍负责应用生命周期与会话切换。
- [生产构建](../../CMakeLists.txt)单独编译 `asr_rules`。规则不链接模型库。原生转写编排仍提供默认实现，模型管理和输出仍使用平台文件工具。添加新模型优先复用现有解码、检测与说话人接口。
- [评测](../../lab)保存数据准备、计分、来源隔离及回放入口。[研究](../../lab/experiments)保留候选和特殊硬件实验。产品入口不导入这两个目录。业务测试靠近模块，[跨入口测试](../../tests/integration)与[真实流程验收](../../tests/acceptance)单独维护。
- 修改发言人导航时，先看[导航规则](../../src/apps/macos/Sources/DictationCore/Meetings/SpeakerNavigation.swift)和[规则测试](../../src/apps/macos/Tests/DictationCoreTests/Meetings/SpeakerNavigationTests.swift)，再跑[窗口回听测试](../../src/apps/macos/Tests/ASRDictationTests/Meetings/MeetingPlaybackTests.swift)。无需重新生成历史稿件。
