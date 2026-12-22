# asr-tool

在 Mac 上把录音、视频和口述内容转成文字。打开会议稿，点时间戳就能听到原话。也可以让 Agent 搜索已授权的稿件，找出相关段落和对应的音频。

[Skill 安装](#1-安装-skill) · [MCP 接入](#2-让-agent-通过-mcp-调用) · [命令行](#3-本机-cli) · [HTTP](#4-http-服务) · [macOS App](#5-macos-app) · [Benchmark](#benchmark) · [模型对比](#模型对比) · [项目对比](#项目对比) · [文档与贡献](#文档与贡献) · [参考项目与论文](#参考项目与论文) · [Acknowledgements](#acknowledgements) · [English](docs/05-usage/README_en.md)

## 快速开始

| 我想做什么 | 选择 | 模型什么时候加载 |
| --- | --- | --- |
| 给 Codex 或 Claude Code 一段录音，让它转成文字 | Skill | Agent 调用 CLI 时 |
| 让 Agent 查稿、回听、提交任务 | 本机 MCP | 提交转写时，查稿无需加载 |
| 在终端生成文字、JSON 或字幕 | CLI | 每次转写时 |
| 让脚本或另一台电脑调用 Mac 上的识别能力 | HTTP 服务 | 服务保持运行，转写按需加载 |
| 手动核对会议稿或随时口述 | macOS App | 文件版按需加载，听写版后台待命 |

### 1. 安装 Skill

**使用 GitHub 公开版**，在终端运行安装脚本，选择 Codex 或 Claude Code。脚本同时安装共享 CLI。安装后重开终端和 Agent 会话。

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh | bash
```

**使用本分支的 3.2.0 开发版**，在 Apple Silicon Mac 上准备 Xcode 命令行工具、Git 和 Python 3，从仓库根目录运行。下面的 MCP 和 HTTP 示例使用本分支新入口，尚未随公开版发布。

```bash
brew install cmake ffmpeg uv
tools/dev build
export PATH="$(tools/dev path):$PATH"
tools/dev skill codex claude
```

只装一个就用 `tools/dev skill codex` 或 `tools/dev skill claude`。项目级 Skill 在本仓库内生效。只用 MCP、CLI 或 HTTP 可以跳过最后一行。新终端需重新执行上面的 `export PATH`。

把录音放到 `datasets/会议.m4a`，在本仓库打开新会话试试。

- Codex　`$asr-tool 请把 datasets/会议.m4a 转成中文稿，保留英文术语。`
- Claude Code　`/asr-tool 把 datasets/会议.m4a 转成 SRT 字幕。`

### 2. 让 Agent 通过 MCP 调用

不用安装 Skill。先创建一个专门放授权录音的目录，再按客户端选一条注册命令。客户端会自动启动和停止 stdio 服务。首次运行 `mcp --help` 会用 uv 准备依赖。

```bash
mkdir -p datasets/inbox
asr-tool mcp --help
```

**Codex**

```bash
codex mcp add asr -- "$(command -v asr-tool)" mcp --inbox "$PWD/datasets/inbox"
```

**Claude Code**

```bash
claude mcp add --scope local --transport stdio asr -- "$(command -v asr-tool)" mcp --inbox "$PWD/datasets/inbox"
```

把录音放进 `datasets/inbox/` 后，告诉 Agent「列出可用录音，转写今天的中文会议，找出涉及预算的原话并附上时间」。以后放入的新录音也会开放给该客户端。只授权一份时，把 `--inbox` 和目录换成 `--audio "$PWD/datasets/会议.m4a"`。[只读查稿、取消授权和工具参数](docs/05-usage/agents.md)

### 3. 本机 CLI

```bash
asr-tool "datasets/会议.m4a"
asr-tool "datasets/会议.m4a" -o "datasets/会议.srt"
```

Apple Silicon 上两条命令默认用 Qwen3-ASR 1.7B 8-bit，分别生成 TXT 和字幕。需要匿名说话人编号时加 `--meeting`，要用 Whisper 时加 `--whisper`。需要保存任务、重试或反复取稿时，用下面的命令，将 `TASK_ID` 换成返回的任务编号。

```bash
asr-tool task run "datasets/会议.m4a" --progress
asr-tool task result TASK_ID > datasets/meeting.json
```

中断后用 `asr-tool task list` 找到任务，再用 `asr-tool task resume TASK_ID --progress` 恢复。中文会议需要核对说话人归属或数字分歧时，在录音路径后加 `--meeting --review`。首次准备前用 `asr-tool models plan transcription` 预估空间，运行 `asr-tool doctor` 检查环境。

中文夹英文用 `zh`，英文为主用 `auto`。实时麦克风转写用 `asr-tool --live`，按 Ctrl-C 停止。[CLI 参数和模型准备](docs/05-usage/cli.md)

### 4. HTTP 服务

在同一个终端生成临时令牌并启动服务，等看到启动完成提示后再查询。服务仅监听本机，`/v1` 提供 JSON API，`/mcp` 提供 Streamable HTTP。

```bash
export ASR_HTTP_TOKEN="$(openssl rand -hex 32)"
asr-tool serve --audio "$PWD/datasets/会议.m4a" &
asr_pid=$!
```

```bash
base=http://127.0.0.1:8765
curl -fsS -H "Authorization: Bearer $ASR_HTTP_TOKEN" "$base/v1/recordings"
curl -fsS -H "Authorization: Bearer $ASR_HTTP_TOKEN" -H 'Content-Type: application/json' \
  -d '{"recording_id":"1","mode":"qwen"}' "$base/v1/tasks"
```

第二条请求会提交一份转写任务，返回任务编号。完成后执行 `kill "$asr_pid"` 停止服务。完整的[提交、查进度、取稿和远程连接示例](docs/05-usage/http.md)也适用于长期运行的 Mac。

### 5. macOS App

桌面版需要 macOS 15 或更新版本。在仓库根目录打包，已有交付目录时直接打开应用。

```bash
tools/dev package
open "build/releases/v3.2.0/ASR 文件转写.app"
```

选择录音后，点击段落时间戳回听。想边说边写，打开同目录的 `ASR Dictation.app`，按住右 Option 说话，松开定稿。[macOS 操作指南](docs/05-usage/macOS.md)

识别在运行程序的机器上完成，各入口共用模型缓存。首次使用会下载缺少的权重。Agent 客户端会收到你请求的文字或音频。听写的联网纠错默认关闭。[各入口的模型生命周期](docs/05-usage/agents.md#模型什么时候占用内存)

## 工作原理

文件转写使用 Qwen3-ASR 1.7B 8-bit，在 Apple Silicon 上通过 MLX 每次处理 60 秒音频。对齐模型把文字映射回录音时间。会议模式再标注匿名发言人和重叠区域。实时听写走独立流程，边说边显示文字。[项目导览](docs/02-architecture/project.md)介绍各入口如何共用任务、稿件和模型。

## Benchmark

用同一批录音对比模型，或通过 CLI 测完整出稿时间。参见 [3.1.0 评测快速开始](docs/04-testing/benchmark/quickstart.md)，了解数据准备、消融实验和版本回归。

```bash
tools/dev bench compare --models qwen-1.7b-q8,whisper-turbo --suite mixed
tools/dev bench run --pipeline transcription --suite mixed
```

下表来自 [RC3.3 文件版的 23 份单声道开发回放](docs/04-testing/results.md#文件转写)。测试机为 M2 Pro、16 GB。沿用原始参考稿，关闭文字纠错、额外复核和说话人分析。字错率（CER）和词错率（WER）越低越好。

| 数据集 | 场景 | 份数 | 错误率 | 音频总时长 | 出稿总耗时 |
| --- | --- | ---: | ---: | ---: | ---: |
| SpeechIO | 普通话演讲 | 6 | CER 2.29% | 1,413.35 秒 | 114.63 秒 |
| ASCEND | 中英混说 | 11 | CER 10.82% | 1,163.08 秒 | 119.63 秒 |
| CoVoST | 英文朗读 | 6 | WER 4.50% | 210.48 秒 | 36.33 秒 |

混说中的英文单独计算，WER 为 **24.31%**。在另一次[六段远场会议测试](docs/04-testing/results.md#多人会议)中，文字 CER 为 14.65%，说话人分离错误率（DER）为 30.01%。多人抢话时，建议回听后再引用发言。

3.0.0 沿用了上述文件识别配置。[版本验证记录](docs/04-testing/v3.0.0.md)列出了这次构建、跨入口和非语音测试的结果。以上开发数据已用于选型，独立验收仍待完成。

## 模型对比

从四个开发集各取一份录音，比较两套本地转写方案。各列统一报告 CER，包括英文列。Qwen 固定分窗 60 秒，Nano 按静音位置切分，窗口上限 35 秒。

| 方案 | FLEURS 普通话 | ASCEND 混说 | SpeechIO 演讲 | CoVoST 英文 |
| --- | ---: | ---: | ---: | ---: |
| Qwen3-ASR 1.7B 8-bit | 5.52% | 13.62% | 3.11% | 1.14% |
| Cohere Transcribe 2 Nano 450M | 6.16% | 15.03% | 7.66% | 2.65% |

Qwen 在这四份录音上分别少错 5、10、41、4 个字符，因此保留为文件版默认方案。[对照条件与复现方法](docs/04-testing/results.md#模型对比)

## 项目对比

| 项目 | 主要用途 | 适合的任务 |
| --- | --- | --- |
| asr-tool | macOS 应用、命令行和 MCP 服务 | 从录音生成可回听的稿件，让 Agent 定位原话 |
| [FireRedASR](https://github.com/FireRedTeam/FireRedASR) | 中文、方言和英语识别模型 | 用 Python 或命令行比较 AED 和 LLM 两种识别模型 |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) | C/C++ Whisper 推理库与工具 | 在原生应用中嵌入 Whisper，选择硬件后端和量化模型 |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | 跨平台语音处理工具包 | 自行组合流式识别、语音活动检测和说话人分析 |

## 文档与贡献

[Skill 与 MCP](docs/05-usage/agents.md) · [命令行](docs/05-usage/cli.md) · [HTTP API](docs/05-usage/http.md) · [macOS 操作](docs/05-usage/macOS.md) · [项目导览](docs/02-architecture/project.md) · [贡献指南](docs/09-contributing/CONTRIBUTING.md) · [全部文档](docs/Index.md)

## 参考项目与论文

- [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) 提供文件识别和时间对齐模型。[MLX](https://github.com/ml-explore/mlx) 与 [mlx-audio](https://github.com/Blaizzy/mlx-audio) 支持本机推理。
- [Whisper](https://arxiv.org/abs/2212.04356) 和 [whisper.cpp](https://github.com/ggml-org/whisper.cpp) 用于原生转写和交叉核对。[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 支持流式识别和说话人分析。
- [CB-Whisper](https://aclanthology.org/2024.lrec-main.262/) 和 [CTC 关键词检测](https://arxiv.org/abs/2406.07096) 是术语识别研究的参考。更多论文和实验结论见[研究笔记](docs/07-research/literature.md)。

## Acknowledgements

感谢上述项目以及 [FFmpeg](https://ffmpeg.org/)、[Silero VAD](https://github.com/snakers4/silero-vad)、[3D-Speaker](https://github.com/modelscope/3D-Speaker) 的维护者。感谢 ASCEND、SpeechIO、CoVoST、FLEURS 和 AliMeeting 的贡献者提供公开录音和标注。

项目源码采用 [MIT 许可证](LICENSE)。模型、数据和第三方组件按各自的条款使用，详见[组件清单](docs/06-licensing/components.md)和[第三方声明](docs/06-licensing/THIRD_PARTY_NOTICES.txt)。
