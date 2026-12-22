# 项目导览

[贡献指南](../09-contributing/CONTRIBUTING.md) · [模块与源码](04-domain-map.md) · [运行契约](../03-design/01-runtime-contracts.md)

asr-tool 有两个常见工作流程。已有录音要能保存、检索和回听。实时听写要尽快显示文字，并在用户松开按键时完成输入。两者复用模型管理，分开处理音频。

## 从一段录音到一份稿件

1. 用户从文件版、[命令行](../../src/apps/cli/file_task_command.cpp)或 [MCP](../../src/apps/mcp/file_tasks.py) 提交录音。任务 ID 用来查进度、取消和取稿。重试会生成新 ID。
2. [任务执行器](../../src/apps/engine/file_task_runner.cpp)读取选项，选择识别流程。Mac 文件版默认由 [Qwen 工作进程](../../src/adapters/recognition/qwen/qwen_task.py)分窗识别和对齐。Windows 和 Linux 由[设备选择策略](../../src/domains/models/portable.py)选择模型，[Transformers 工作进程](../../src/adapters/recognition/qwen/transformers_task.py)复用相同的分窗和重试逻辑。原生转写通过 [Whisper 适配器](../../src/adapters/recognition/whisper)解码。
3. 中文会议模式增加[发言人归属](../../src/domains/meetings)。同一场会议用匿名编号，重叠发言可保留提示。跨会议的相同编号可能指向不同的人。
4. [稿件模块](../../src/domains/transcripts)负责段落、检索和导出。[SQLite 存储](../../src/adapters/persistence/sqlite)保存任务和结果。桌面保存的 JSON 可单独重开，回听时用指纹核对原音。

**举例**　Agent 搜到一句「预算没有调整」。要检查检索为何漏掉相邻段落，先看[查询规则](../../src/domains/transcripts/search.py)。若文字正确但听到别处的声音，再看[段落取音](../../src/domains/transcripts/paragraph_audio.py)和[桌面原音定位](../../src/apps/macos/Sources/DictationCore/Meetings/RecordingLocations.swift)。

## 从 Agent 或 HTTP 提交任务

[CLI](../../src/apps/cli/main.cpp) 通过[启动脚本](../../src/apps/mcp/launch.sh)进入同一套 [MCP 工具](../../src/apps/mcp/server.py)。stdio 由客户端启动，服务进程退出时停止其工作进程。HTTP 由用户启动，[JSON API](../../src/apps/mcp/http_api.py) 和 Streamable HTTP 共用一组授权。单个 HTTP 请求结束后，任务仍归服务进程管理。

[录音与任务授权](../../src/apps/mcp/file_tasks.py)负责将 ID 映射到本机资源。服务不提前加载识别模型。转写时启动原生任务，取稿时读取已有结果。详见[生命周期表](../05-usage/agents.md#模型什么时候占用内存)。

## 从按键到文字

[桌面应用](../../src/apps/macos/Sources/ASRDictation)处理快捷键和输入焦点。[桌面服务](../../src/apps/engine/desktop_service.cpp)连接采音与识别器，[听写规则](../../src/apps/macos/Sources/DictationCore/Dictation)决定何时定稿、写入哪个范围。复核时先确认用户仍在原输入框。排查延迟时，分别记录首次出现文字和松键后文字稳定的时间。

## 从哪里改起

| 想改的内容 | 先看 | 如何验证 |
| --- | --- | --- |
| 新增导出格式 | [稿件与导出](../../src/domains/transcripts) | 同一稿件比较文字、时间和发言人，再查 [CLI 字幕测试](../../tests/integration/file_task_subtitles.py) |
| 增加识别模型 | [功能清单](../../src/domains/models/catalog.py)、[模型登记表](../../src/domains/models/registry/models.json)、[推理适配器](../../src/adapters/recognition) | 测首次下载、缓存复用和离线缺失，再与同一批录音的原稿对照 |
| 改动会议窗口 | [Swift 工程](../../src/apps/macos/Package.swift) | 跑 [Swift 测试](../../src/apps/macos/Tests)，用已保存的 JSON 检查重开和回听 |
| 调整评测方法 | [计分](../../lab/metrics)、[评测入口](../../lab/benchmarks) | 补[评测单测](../../tests/evaluation)，保留原始参考和历史分数 |

`src/apps` 连接用户入口，`src/domains` 保存业务规则，`src/adapters` 对接平台、存储和推理框架。`src/contracts` 放跨模块约定。`lab` 保存评测和实验代码，产品运行不依赖它。

## 开发数据与安装版

从项目的 `build/` 启动时，任务、设置和自动保存的稿件在 `build/user-data/`。复制安装后，应用使用当前 macOS 用户的任务和设置。遇到「桌面能看到，CLI 查不到」时，先确认两个入口来自同一套程序，再检查是否设置了 `ASR_TASK_DIRECTORY`。

同一用户的不同构建共用模型权重。用 `tools/dev doctor` 查看当前开发目录，用 [模型命令](../05-usage/cli.md#模型)查看缓存和校验状态。完整目录表见[数据位置和清理](../04-testing/development.md#数据位置和清理)。
