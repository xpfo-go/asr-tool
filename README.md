<h1 align="center">
  <img src="docs/05-usage/assets/asr-tool.svg" alt="asr-tool" width="100%">
</h1>

<p align="center">本地语音识别工具，支持音视频转写、实时听写和会议记录，可接入 Codex 和 Claude Code。</p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#平台与硬件">平台与硬件</a> ·
  <a href="#benchmark">Benchmark</a> ·
  <a href="#项目对比">项目对比</a> ·
  <a href="https://github.com/xpfo-go/asr-tool/releases/latest">下载</a> ·
  <a href="docs/Index.md">文档</a> ·
  <a href="docs/05-usage/README_en.md">English</a>
</p>

## About

asr-tool 可以把手机录音、会议录音和视频里的语音转成文字或字幕。你可以在终端处理文件，也可以安装 Skill，让 Codex 或 Claude Code 调用本机的识别程序。

在 macOS、Windows 和 Linux 上，命令行、MCP 和 HTTP 可以访问同一份转写任务。比如你在终端转写了一场会议，之后可以让 Agent 搜索“预算”，列出原文和时间戳。查已有的稿件不用再跑一次识别。

默认在本机识别。你也可以把录音交给[自己的服务器](docs/05-usage/http.md)处理，客户端无需安装语音模型。命令行、桌面应用和服务共用[模型缓存](docs/05-usage/cli.md#模型)，已有的 Hugging Face 权重可以直接复用。首次使用时自动下载缺少的模型。通过 Agent 查询时，客户端会收到请求的文字或音频片段。[Agent 能访问哪些内容](docs/05-usage/agents.md)

## 功能

- 转写单声道或立体声音视频，导出 TXT、JSON、SRT 或 VTT。
- 在 Mac 上按住右 Option 说话，文字会出现在当前输入框里，松开后定稿。
- 用 macOS 会议模式区分发言人、标记同时说话的片段。点击时间戳可以回听原录音。
- 在 Mac 上复核中文会议稿。Qwen3-ASR 和 Whisper 对数字、否定词或英文的识别结果有出入时，程序会标出对应段落。

开发者可以用[评测适配器](docs/04-testing/benchmark/quickstart.md#接入研究模型)接入新的识别程序，在同一批录音上比较模型和推理引擎的错误率、速度与内存占用。

## 平台与硬件

[3.4.2 下载](https://github.com/xpfo-go/asr-tool/releases/tag/v3.4.2) · [版本说明](docs/releases/v3.4.2.md) · [Windows 和 Linux 安装指南](docs/05-usage/platforms.md)

| 平台 | 文件转写 | 桌面应用 | CLI、Skill、MCP 和 HTTP |
| --- | --- | --- | --- |
| macOS · Apple Silicon | Qwen3-ASR 1.7B 8-bit（MLX）、Whisper（Metal） | [文件转写和听写](#5-macos-app) | 支持 |
| Windows · x86-64 | Qwen3-ASR（Transformers）、Whisper | [托盘听写预览](docs/05-usage/platforms.md#windows-听写预览) | 支持 |
| Linux · x86-64、ARM64 | Qwen3-ASR（Transformers）、Whisper | 无 | 支持，[Docker 部署](docs/05-usage/platforms.md#docker-部署) |

Windows 和 Linux 会根据可用内存和显存选择 Qwen3-ASR 1.7B 或 0.6B。优先用 NVIDIA 显卡，也能在 CPU 上运行。资源不足时，默认转写会选 Whisper。运行 `asr-tool models plan portable` 查看 Qwen 的选择，`asr-tool hardware` 查看 Whisper 设备。Windows 正式包的 Whisper 使用 CPU。需要 `--whisper-device cuda` 时请按[平台指南](docs/05-usage/platforms.md#windows-上的-whisper-cuda-构建)单独构建并完整解压 CUDA 包。[Windows 与 NVIDIA 实测](docs/07-research/experiments/windows-nvidia.md)列出了速度、显存和混说退化样例。

三端共用 60 秒分窗、静音跳过和超长输出重试策略。需要标注发言人时，Windows 和 Linux 用 `--whisper`，Mac 还可以用 `--qwen-meeting`。[选型与构建](docs/05-usage/platforms.md) · [推理引擎对比](docs/04-testing/benchmark/quickstart.md#对比推理引擎)

## 快速开始

[Skill](#1-安装-skill) · [MCP](#2-让-agent-通过-mcp-调用) · [CLI](#3-本机-cli) · [HTTP](#4-在另一台电脑上转写) · [macOS App](#5-macos-app)

### 1. 安装 Skill

准备好 Git、Python 3 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。在终端运行安装脚本，选择 Codex 或 Claude Code。脚本会一起安装 CLI。Windows 请使用 Git Bash。Linux ARM64 请[从源码构建或用 Docker 部署](docs/05-usage/platforms.md#linux-服务)。

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh | bash
```

只装 CLI 时，下载 [install.sh](https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh) 后运行 `bash install.sh --cli-only`。

重新打开终端，运行 `asr-tool --version` 检查安装结果。Windows 从旧版升级后请[核对私有安装目录](docs/05-usage/platforms.md#windows-安装和升级)。把示例路径换成自己的录音，在新的 Agent 会话中试一下。

- Codex　`$asr-tool 请把 datasets/会议.m4a 转成中文稿，保留英文术语。`
- Claude Code　`/asr-tool 把 datasets/会议.m4a 转成 SRT 字幕。`

<details>
<summary>在 Apple Silicon Mac 上从源码构建</summary>

先安装 Xcode 命令行工具、Git 和 Python 3。在源码根目录运行以下命令。

```bash
brew install cmake ffmpeg uv
tools/dev build
export PATH="$(tools/dev path):$PATH"
tools/dev skill codex claude
```

最后一行只为当前项目安装 Skill。只用一个客户端时，运行 `tools/dev skill codex` 或 `tools/dev skill claude`。只用 CLI、MCP 或 HTTP 时可以跳过这一步。新终端需要重新执行 `export PATH` 那一行。

</details>

### 2. 让 Agent 通过 MCP 调用

安装 CLI、uv 和 FFmpeg。Windows 用户可直接使用 [PowerShell 示例](docs/05-usage/platforms.md#windows-听写预览)。MCP 可以单独使用，无需安装 Skill。首次运行 `asr-tool mcp --help` 时，uv 会安装依赖。

```bash
mkdir -p datasets/inbox
asr-tool mcp --help
```

把允许 Agent 读取的录音放进 `datasets/inbox/`。以后放入的文件也会对该客户端开放。只想授权一份录音时，把下面的 `--inbox` 和目录换成 `--audio "$PWD/datasets/会议.m4a"`。

Codex

```bash
codex mcp add asr -- "$(command -v asr-tool)" mcp --inbox "$PWD/datasets/inbox"
```

Claude Code

```bash
claude mcp add --scope local --transport stdio asr -- "$(command -v asr-tool)" mcp --inbox "$PWD/datasets/inbox"
```

客户端会自动启动和关闭本地 MCP 服务。连接后可以说「列出可用录音，转写今天的中文会议，找出涉及预算的原话并附上时间」。[只读查稿、取消授权和工具参数](docs/05-usage/agents.md)

### 3. 本机 CLI

旧版用户可以用 `asr-tool models migrate --dry-run` 预览[离线迁移](docs/05-usage/cli.md#迁移旧版权重)，让其他 Hugging Face 客户端复用已有权重。

用 `asr-tool doctor` 检查运行环境。在 Mac 上，`asr-tool models plan transcription` 可以估算默认模型还要下载多少数据。

把 `datasets/会议.m4a` 换成录音或视频的路径。第一条命令在原文件旁生成 TXT，第二条生成 SRT 字幕。

```bash
asr-tool "datasets/会议.m4a"
asr-tool "datasets/会议.m4a" -o "datasets/会议.srt"
```

中文为主、夹杂英文时可以加 `-l zh`，英文为主时用 `-l auto`。需要发言人标签时，三端都可以用 `--whisper`，Mac 还可以用 `--meeting`。在 Mac 上运行 `asr-tool --live` 可以实时转写麦克风输入，按 Ctrl-C 停止。

三端都可以保存任务。记下第一条命令返回的任务编号，等转写完成后，替换第二条命令里的 `TASK_ID`。

```bash
asr-tool task run "datasets/会议.m4a" --progress
asr-tool task result TASK_ID > datasets/meeting.json
```

任务中断后，用 `asr-tool task list` 找到编号，运行 `asr-tool task resume TASK_ID --progress` 重试。Mac 上的中文会议可以加 `--meeting --review` 复核发言人和关键数字。[CLI 参数和模型准备](docs/05-usage/cli.md)

### 4. 在另一台电脑上转写

例如，录音在笔记本上，模型跑在 Linux 工作站。两端都安装 asr-tool 3.4.2 和 uv，工作站还需要 FFmpeg。先在工作站设置随机令牌并启动服务。

```bash
export ASR_HTTP_TOKEN="$(openssl rand -hex 32)"
asr-tool serve
```

服务默认监听 `127.0.0.1:8765`。在笔记本上打开 [SSH 隧道](docs/05-usage/http.md#从另一台电脑访问)，将工作站的令牌安全地传给客户端环境变量 `ASR_TOKEN`。然后选一种方式使用。Codex 还需要[配置令牌环境变量](docs/05-usage/agents.md#录音在客户端模型在服务器)。

```bash
# 把字幕存到笔记本
asr-tool meeting.mp4 --server http://127.0.0.1:8765 -o meeting.srt

# 让 Agent 从笔记本选择已授权的录音
codex mcp add asr-remote -- asr-tool mcp --server http://127.0.0.1:8765 --audio "$PWD/meeting.mp4"

# 直接通过 HTTP 上传并取回文字
curl -fsS -H "Authorization: Bearer $ASR_TOKEN" -F file=@meeting.mp4 \
  -F model=auto http://127.0.0.1:8765/v1/audio/transcriptions
```

[注册远程转写 MCP](docs/05-usage/agents.md#录音在客户端模型在服务器) · [部署、续传与删除](docs/05-usage/http.md) · [Docker](docs/05-usage/platforms.md#docker-部署)

### 5. macOS App

[下载桌面版](https://github.com/xpfo-go/asr-tool/releases/download/v3.4.2/asr-desktop-macos-arm64.zip)，需要 Apple Silicon 和 macOS 15 或更高版本。解压后有两个应用。

- `ASR 文件转写.app` 用于导入录音和视频。点击段落时间戳可以回听原音。按 ⇧⌘G 粘贴 Agent 返回的 `稿件ID#段落编号`，可以直接跳到对应段落。
- `ASR Dictation.app` 在菜单栏运行。授权麦克风和辅助功能后，按住右 Option 说话。听写时 Zipformer 先显示文字，句末再由 Whisper 复核。退出应用会释放听写模型。

[中英混说自动选模](docs/05-usage/macOS.md#中英混说原稿听写)目前只在 [M2 Pro（10 核，16 GB）](docs/07-research/experiments/30-hardware.md)上开放，需要手动开启。

常规听写可接入 Ollama、llama.cpp 或 MLX LM 做文字纠错。X-ASR 默认只做内置整理。[纠错效果对比](docs/07-research/experiments/29-runtime.md) · [macOS 操作指南](docs/05-usage/macOS.md) · [模型何时占用内存](docs/05-usage/agents.md#模型什么时候占用内存)

从源码打包时，在仓库根目录运行以下命令。

```bash
tools/dev package
open "build/releases/v3.4.2/ASR 文件转写.app"
```

## Benchmark

### 文件转写速度与准确率

在 Apple M2 Pro（16 GB）上，Qwen3-ASR 1.7B 8-bit 转写了 23 份单声道录音。录音总长 46 分 27 秒，转写用时 **4 分 31 秒**，约为实时速度的 **10.3 倍**。

| 场景 | 数据集 | 份数 | 音频时长 | 转写耗时 | 识别错误率 | 单份最高错误率 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 中文演讲 | SpeechIO | 6 | 1,413.35 秒 | 114.63 秒 | **CER 2.29%** | 3.92% |
| 中英混说 | ASCEND | 11 | 1,163.08 秒 | 119.63 秒 | **CER 10.82%** | 18.22% |
| 英文朗读 | CoVoST | 6 | 210.48 秒 | 36.33 秒 | **WER 4.50%** | 7.55% |

中文和中英混说按字错率（CER）计分，英文按词错率（WER）计分，数值越低越好。混说样本来自 3 名说话人。单独看其中的 839 个英文参考词，WER 为 24.31%。

这批录音用于模型选型。[测试版本 RC3.3](docs/07-research/experiments/01-delivery.md#rc33-单声道交付复现2026-12-21) 每份录音跑一次，按 60 秒独立切分，温度为 0。中文和混说用 `zh`，英文用 `auto`。测试关闭了纠错、说话人分析和额外复核，计时不含字幕导出。

### 模型对比

![Qwen 与 Cohere 的原稿字错率。中文演讲 2.29% 和 3.46%，普通话朗读 7.36% 和 6.31%，中英混说 10.82% 和 11.77%。](docs/04-testing/benchmark/mono-cer.svg)

我们在 Mac 上默认选用 Qwen3-ASR 1.7B，主要考虑中文演讲和中英混说的表现。在这两组录音里，Qwen 分别比 Cohere 少错 59 个字和 61 个字。普通话朗读则是 Cohere 表现更好，少错 155 个字。统一整数写法后，这一差距缩小到 42 个字，图中保留原始分数。

两个模型都用 MLX 8-bit 推理。Qwen 每 60 秒切分一次，Cohere 用中文逐字模式，按静音切分，每段最长 35 秒。切分方式也会影响结果。[演讲与朗读实验](docs/07-research/experiments/25-scenario-ablation.md) · [中英混说四模型对比](docs/07-research/model-selection.md#离线中英混说)

### 解码速度与内存占用

![Qwen 1.7B 换成 0.6B 后，混说 CER 从 10.82% 升至 12.06%，一条短录音的热解码从 3.099 秒缩至 1.463 秒，MLX 分配峰值从 3.806 降至 2.358 GiB。](docs/04-testing/benchmark/mlx-cost.svg)

在 11 份中英混说录音里，Qwen 0.6B 比 1.7B 多错 79 个字符，其中多了 48 次漏字。

速度与内存只测了其中一段 58.46 秒的录音。每个模型只加载一次，首次解码后再测两次，取耗时中位数。0.6B 的解码时间缩短了 53%，MLX 分配的峰值内存减少了 1.45 GiB。[模型加载和解码耗时](docs/07-research/experiments/25-scenario-ablation.md#小模型能节省多少资源)

### 多人会议

在 [6 段 AliMeeting 单路远场录音](docs/04-testing/results.md#多人会议)上，原稿字错率为 14.65%。我们保留原文和时间戳，只重新核对了整场会议的发言人编号。

| 指标 | 复核前 | 复核后 |
| --- | ---: | ---: |
| 说话人分离错误率（DER） | 42.85% | 30.01% |
| 按发言人分别统计的字错率（cpCER） | 62.51% | 35.26% |

6 段里有 2 段改善，另外 4 段没有变化。最差一段的 DER 仍有 62.16%。

### 复现实验

先按[评测指南](docs/04-testing/benchmark/quickstart.md)准备数据和模型。第一条命令比较四个模型的识别错误率，第二条测量模型加载后重复转写同一段录音的耗时。加 `--dry-run` 可预览运行计划。

```bash
tools/dev bench compare --suite mixed --quality-only \
  --models qwen-1.7b-q8,cohere-2b-q8,qwen-0.6b-q8,whisper-turbo
tools/dev bench compare --suite mixed --case ascend-spk12-ses1-mixed-dev \
  --models qwen-1.7b-q8,qwen-0.6b-q8,cohere-2b-q8 --warm-runs 2
```

[长音频转写性能](docs/04-testing/results.md) · [评测方法](docs/04-testing/04-benchmark.md) · [验收标准](docs/01-requirements/02-product-goals.md)

## 项目对比

我们用 whisper.cpp 运行 Whisper，用 sherpa-onnx 做流式识别和说话人分析。asr-tool 在此基础上提供任务管理和按段回听。做会议记录时，Agent 可以只取出某段发言对应的音频，方便核对人名和数字。

| 项目 | 主要用途 | 典型功能 |
| --- | --- | --- |
| asr-tool | 本地转写和 Agent 集成 | 保存任务、检索会议原话、按段回听 |
| [Handy](https://github.com/cjpais/Handy) | 跨平台听写 | 按键录音，将文字粘贴到当前应用 |
| [Buzz](https://github.com/chidiwilliams/buzz) | 音视频转写 | 监控文件夹、转写 YouTube 视频、导出字幕 |
| [FireRedASR](https://github.com/FireRedTeam/FireRedASR) | 中文、方言和英语识别模型 | 提供 AED 和 LLM 两种识别方案 |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) | 在原生应用中运行 Whisper | 支持多种硬件后端和量化权重 |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | 跨平台语音处理 | 流式识别、语音活动检测和说话人分析 |

## 文档与贡献

[Skill 与 MCP](docs/05-usage/agents.md) · [命令行](docs/05-usage/cli.md) · [HTTP API](docs/05-usage/http.md) · [macOS 操作](docs/05-usage/macOS.md) · [全部文档](docs/Index.md)

准备参与开发时，先看[项目导览](docs/02-architecture/project.md)和[贡献指南](docs/09-contributing/CONTRIBUTING.md)。命令行参数在 [main.cpp](src/apps/cli/main.cpp) 里解析。修改模型或推理引擎时，请附上用同一批录音测得的错误率、耗时和内存占用。

## 参考项目与论文

- [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) 提供文件识别和时间对齐模型。[Transformers](https://github.com/huggingface/transformers) 和 [PyTorch](https://github.com/pytorch/pytorch) 支持 CPU 与 NVIDIA 显卡推理。[MLX](https://github.com/ml-explore/mlx) 与 [mlx-audio](https://github.com/Blaizzy/mlx-audio) 支持本机推理。
- [Whisper](https://arxiv.org/abs/2212.04356) 和 [whisper.cpp](https://github.com/ggml-org/whisper.cpp) 用于原生转写和交叉核对。[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 支持流式识别和说话人分析。
- [CB-Whisper](https://aclanthology.org/2024.lrec-main.262/) 和 [CTC 关键词检测](https://arxiv.org/abs/2406.07096) 是术语识别研究的参考。更多论文和实验结论见[研究笔记](docs/07-research/literature.md)。

## Acknowledgements

感谢上述项目以及 [FFmpeg](https://ffmpeg.org/)、[Silero VAD](https://github.com/snakers4/silero-vad)、[3D-Speaker](https://github.com/modelscope/3D-Speaker) 的维护者。感谢 ASCEND、SpeechIO、CoVoST、FLEURS 和 AliMeeting 的贡献者提供公开录音和标注。

## License

项目源码采用 [MIT 许可证](LICENSE)。模型、数据和第三方组件按各自的条款使用，详见[组件清单](docs/06-licensing/components.md)和[第三方声明](docs/06-licensing/THIRD_PARTY_NOTICES.txt)。
