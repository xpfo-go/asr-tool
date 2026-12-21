# 3.0.0 业务模块与依赖

从用户动作查找业务代码。跨入口的规则由相应模块负责。进程、数据库、音频设备与推理框架各有接入点。本文描述现有实现，长期方向见[目标架构](03-target-architecture.md)。

## 从任务找到代码

| 用户动作 | 业务判断 | 入口与实现 |
| --- | --- | --- |
| 提交、取消、重试、取回稿件 | [任务状态与重试条件](../../modules/jobs/file_task.hpp)和[识别选项](../../modules/transcription/file_options.hpp) | [CLI](../../apps/cli/file_task_command.cpp)解析参数，[执行器](../../apps/engine/file_task_runner.cpp)编排任务，[进程锁与启动](../../adapters/platform/worker_process.cpp)和[SQLite 原子写入](../../adapters/persistence/sqlite/)保护并发与发布 |
| 从音视频出稿 | [原生转写](../../modules/transcription/)维护分窗、检测与解码接口，[模型管理](../../modules/models/)负责准备资源 | [音频输入](../../adapters/media/)接入文件，[Whisper](../../adapters/recognition/whisper/)接入原生识别。[Qwen 文件工作进程](../../adapters/recognition/qwen/qwen_task.py)有独立的分窗和对齐实现 |
| 查找发言人、核对原音 | [会议归属](../../modules/meetings/)对齐发言人与文字，[稿件](../../modules/transcripts/)处理成段、查询与导出 | [声纹与分段](../../adapters/speakers/sherpa/)提供证据。[原音位置](../../apps/macos/Sources/DictationCore/Meetings/RecordingLocations.swift)只在同一录音的打开窗口间共享，播放前仍核对指纹 |
| 实时听写和复核 | [听写](../../modules/dictation/)管理实时队列，[纠错](../../modules/correction/)判断是否接受改写 | [桌面服务](../../apps/engine/desktop_service.cpp)连接[采音](../../adapters/platform/)和[识别器](../../adapters/recognition/)，[Swift 听写核心](../../apps/macos/Sources/DictationCore/Dictation/)控制定稿时限和写入范围 |
| 翻译实时字幕 | [译文质量与定稿覆盖](../../modules/translation/)按原文修订号核对结果 | [翻译适配器](../../adapters/translation/live_translation.py)负责模型进程、排队、超时与事件读写 |
| Agent 查询 | [检索](../../modules/transcripts/search.py)保留数字和英文单词边界，限制跨段拼接 | [MCP](../../apps/mcp/)管理授权与分页，回听复用[音频工具](../../tools/transcripts/) |

## 边界和验证

- [共享契约](../../contracts/native/)只放多个原生模块共同使用的数据与取消、时间和音频接口。直接包含所需业务声明。任务状态属于 jobs，SQLite 负责事务。
- [macOS 工程](../../apps/macos/Package.swift)按 SwiftPM 组织。DictationCore 放纯规则，CorrectionAdapters 连接纠错服务，ASRDictation 处理交互。文件选择和听写预算已拆出，AppController 仍负责应用生命周期与会话切换。
- [生产构建](../../CMakeLists.txt)单独编译 `asr_rules`。规则不链接模型库。原生转写编排仍提供默认实现，模型管理和输出仍使用平台文件工具。添加新模型优先复用现有解码、检测与说话人接口。
- [评测](../../evaluation/)保存数据准备、计分、来源隔离及回放入口。[研究](../../research/)保留候选和特殊硬件实验。产品入口不导入这两个目录。业务测试靠近模块，[跨入口测试](../../tests/integration/)与[真实流程验收](../../tests/acceptance/)单独维护。
- 修改发言人导航时，先看[导航规则](../../apps/macos/Sources/DictationCore/Meetings/SpeakerNavigation.swift)和[规则测试](../../apps/macos/Tests/DictationCoreTests/Meetings/SpeakerNavigationTests.swift)，再跑[窗口回听测试](../../apps/macos/Tests/ASRDictationTests/Meetings/MeetingPlaybackTests.swift)。无需重新生成历史稿件。
