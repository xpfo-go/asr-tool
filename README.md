# asr-tool 3.0.0

在 Mac 上听写、转写音视频、回听会议原音，或让 Agent 查询已授权的录音和稿件。语音识别在本机执行。文字纠错默认关闭，启用联网纠错前请确认可以发送相应文本。

[文档索引](docs/Index.md) · [macOS 操作](docs/05-usage/macOS.md) · [CLI 与 Agent](docs/05-usage/cli.md) · [English](docs/05-usage/README_en.md)

## 本机正式版

默认交付目录为 `~/Developer/asr-tool-releases/v3.0.0/`。两款 App 可以单独移动。使用 `asr-file` 时请将它和文件版 App 放在一起。3.0.0 独立交付，不再维护旧版兼容。

| 想做什么 | 使用哪个入口 |
| --- | --- |
| 转写录音或视频 | 打开 `ASR 文件转写.app`，中文和中英混说选中文模式，英文为主选自动识别 |
| 核对多人会议 | 选中文会议，打开 JSON 稿件，按发言人或选区回听。重叠提示和发言人编号需核实 |
| 实时听写 | 打开 `ASR Dictation.app`，按提示授权，按住右 Option 说话，松开定稿 |
| 接入 Agent | 通过 `asr-file mcp` 明确提供可读取的音频或稿件，参见[授权与查询](docs/05-usage/macOS.md#共用本机文件版) |

```bash
cd "$HOME/Developer/asr-tool-releases/v3.0.0"
./asr-file models download transcription
./asr-file verify
./asr-file task run "/path/to/录音.m4a" --qwen -l zh --progress
./asr-file task result TASK_ID
```

把录音路径和 `TASK_ID` 换为本机文件和上一步返回的任务编号。源码存档不包含模型、虚拟环境和录音。依赖、校验和验收边界见[本机发布说明](docs/releases/v3.0.0.md)。

## 开发

在 Apple Silicon Mac 上安装 Xcode 命令行工具、CMake、Python 3、FFmpeg 和 uv。从源码根目录执行以下命令。

```bash
tools/dev doctor
tools/dev build
tools/dev check
tools/dev package
```

[业务模块地图](docs/02-architecture/04-domain-map.md)说明产品和研究的边界。[开发与评测](docs/04-testing/development.md)说明新机器如何获取数据集和复现测试。

首次使用时按所选功能检查共享模型，缺失时联网下载并校验。已缓存的相同权重供同一用户的 App、CLI 和 Agent 复用。要求离线时设置 `ASR_OFFLINE=1`。详见[模型与存储](docs/05-usage/cli.md#模型)。

## 公开安装渠道

以下命令安装 GitHub 上的公开版本。本机 3.0.0 未推送，使用本版无需执行该命令。

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh | bash
```
