<h1 align="center">
  <img src="docs/05-usage/assets/asr-tool.svg" alt="asr-tool" width="100%">
</h1>

<p align="center"><strong>把会议录音转成文字，给视频配字幕，让 Agent 找到原话。</strong></p>

<p align="center">
  <a href="https://github.com/xpfo-go/asr-tool/releases/latest"><img alt="GitHub release" src="https://img.shields.io/github/v/release/xpfo-go/asr-tool?color=147b68"></a>
  <a href="LICENSE"><img alt="MIT" src="https://img.shields.io/badge/license-MIT-14648c"></a>
  <a href="#benchmark"><img alt="MLX, CUDA and CPU" src="https://img.shields.io/badge/MLX%20%C2%B7%20CUDA%20%C2%B7%20CPU-202f45"></a>
</p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#平台与硬件">平台与硬件</a> ·
  <a href="#benchmark">Benchmark</a> ·
  <a href="#项目对比">项目对比</a> ·
  <a href="https://github.com/xpfo-go/asr-tool/releases/latest">下载</a> ·
  <a href="docs/Index.md">文档</a> ·
  <a href="README.en.md">English</a>
</p>

## About

asr-tool 支持 macOS、Windows 和 Linux。用笔记本就能离线转写多语言录音，也可以把 Qwen3-ASR 或 Whisper 部署在有消费级显卡的电脑上，供团队通过 HTTP 和 MCP 调用。

[**M2 Pro** 处理 46 分 27 秒录音，用时 **4 分 31 秒** · **RTX 3060** 处理 308 秒普通话录音，用时 **10.66 秒**](#benchmark)

> **问 Agent**　“项目评审改到了几点？把原话也给我。”
>
> **周五下午 3 点** · `00:00.000–00:02.720`<br>
> “The project review has moved to Friday at 3 p.m.”

<details>
<summary>看同一段录音的字幕，或试试 Mac 听写</summary>

下面是用合成语音在本机转写得到的两条字幕。

```bash
asr-tool meeting.wav -l auto -o meeting.srt
```

```srt
1
00:00:00,000 --> 00:00:02,720
The project review has moved to Friday at 3 p.m.

2
00:00:02,720 --> 00:00:04,865
Please send the slides to David by noon.
```

在 Mac 上打开 ASR 听写，点进邮件正文，按住右 Option 说“请在中午前把幻灯片发给 David”，松键后在光标处核对文字。

</details>

## 功能

- 通过 Skill 或 MCP 接入 Codex、Claude Code 等 AI 助手，也可直接用命令行转写。
- [自建转写服务](#4-在另一台电脑上转写)，支持 HTTP API、远程 MCP 和 Docker 部署。
- 自动检测硬件，按可用资源选择推理配置，支持 MLX、Metal、CUDA 和 CPU。
- 离线转写音视频，支持语种自动识别和中英混说，可导出 TXT、JSON、SRT 或 VTT。
- 长录音自动分段、跳过静音，远程上传支持断点续传。
- 多人会议标注发言人和时间戳。macOS 会议模式可标记重叠发言，复核数字、否定词和英文术语。
- Agent 可[检索已授权的稿件](docs/05-usage/agents.md)，按段提取原音，核对会议原话。
- 通过 [WebSocket](docs/05-usage/http.md#实时转写) 实时转写音频流，逐句返回定稿。
- macOS 和 Windows 桌面应用支持麦克风听写，识别结果直接写入当前输入框。

## 快速开始

[Skill](#1-安装-skill) · [MCP](#2-让-agent-通过-mcp-调用) · [CLI](#3-本机-cli) · [HTTP](#4-在另一台电脑上转写) · [macOS App](#5-macos-app)

[安装与升级](docs/05-usage/install.md) · [批量转写和查稿](docs/05-usage/library.md) · [选模型和测速](docs/05-usage/cli.md#选模型和测速) · [Python 客户端](docs/05-usage/http.md#模型预热和-python-客户端)

### 1. 安装 Skill

安装 Python 3.11 及以上版本和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。Windows 使用 Git Bash，Linux ARM64 请[从源码构建或用 Docker 部署](docs/05-usage/platforms.md#linux-服务)。

下面两条命令任选一条。如果用远程服务转写，选常规安装，提示下载模型时直接回车。

<details>
<summary>想把模型放到 D 盘或其他目录？安装前可以先改这里</summary>

Windows 打开 PowerShell，下面的命令把 Hugging Face 和其他缓存放到 D 盘的 AI 文件夹。设置后重开 Git Bash 和 Agent。

```powershell
$root = Join-Path (Get-PSDrive D).Root 'AI'
setx HF_HOME "$root\huggingface"
setx XDG_CACHE_HOME "$root\cache"
```

macOS 和 Linux 在想存放模型的目录里运行下面两行。它们只对当前终端和从这里启动的程序生效。

```bash
export HF_HOME="$PWD/huggingface"
export XDG_CACHE_HOME="$PWD/cache"
```

这些设置也会影响使用它们的其他程序。已有 `HF_HUB_CACHE` 或 `HUGGINGFACE_HUB_CACHE` 时，Hugging Face 优先用它指定的位置。装好后运行 `asr-tool models path`，看 `hub` 指向哪里。

</details>

**常规安装**

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh | bash
```

**安装并立即下载模型**

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh | bash -s -- --download-models
```

首次使用常规安装时，脚本会列出缺少的模型和下载量。输入 `y` 立即下载，直接回车就等到第一次在本机转写时自动下载。Qwen3-ASR 等模型会复用 Hugging Face 缓存。

勾选 Codex、Claude Code 或 Hermes，多个客户端共用一份 CLI。单独安装 CLI 可下载 [install.sh](https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh)，运行 `bash install.sh --cli-only`。

也可以直接指定下载方式。以下示例使用 [Bash 脚本](https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh)或 [PowerShell 脚本](https://github.com/xpfo-go/asr-tool/releases/latest/download/install.ps1)安装 CLI 和两个 Skill。

| 何时下载模型 | Bash | Windows PowerShell |
| --- | --- | --- |
| 安装时下载 | `bash install.sh --both --download-models` | `.\install.ps1 -Client Both -DownloadModels` |
| 首次转写时下载 | `bash install.sh --both --skip-models` | `.\install.ps1 -Client Both -SkipModels` |

重开终端，运行 `asr-tool --version` 查看版本。[Windows 安装与升级](docs/05-usage/platforms.md#windows-安装和升级)

新开一个会话，把示例中的路径换成自己的录音。

- Codex　`$asr-tool 请把 datasets/会议.m4a 转成中文稿，保留英文术语。`
- Claude Code　`/asr-tool 把 datasets/会议.m4a 转成 SRT 字幕。`

<details>
<summary>在 Apple Silicon Mac 上从源码构建</summary>

装好 Xcode 命令行工具、Git 和 Python 3 后，在仓库根目录运行以下命令。

```bash
brew install cmake ffmpeg uv
tools/dev build
export PATH="$(tools/dev path):$PATH"
tools/dev skill codex claude
```

最后一行按需安装项目级 Skill，也可单独运行 `tools/dev skill codex` 或 `tools/dev skill claude`。新终端需重新执行 `export PATH`。

</details>

### 2. 让 Agent 通过 MCP 调用

运行 `asr-tool mcp install codex --audio meeting.m4a` 即可共享单个文件。Claude Code 用户将 `codex` 换为 `claude`。[注册和移除 MCP](docs/05-usage/agents.md#一条命令注册-mcp)

<details>
<summary>手动接入</summary>

MCP 需要 CLI、uv 和 FFmpeg，Skill 可选。首次运行 `asr-tool mcp --help` 时，uv 会安装依赖。[Windows PowerShell 示例](docs/05-usage/platforms.md#powershell-接入-agent)

```bash
mkdir -p datasets/inbox
asr-tool mcp --help
```

将录音放入 `datasets/inbox/`。使用 `--inbox` 会授权客户端访问目录中现有和后续添加的录音。单个文件可改用 `--audio "$PWD/datasets/会议.m4a"`。

Codex

```bash
codex mcp add asr -- "$(command -v asr-tool)" mcp --inbox "$PWD/datasets/inbox"
```

Claude Code

```bash
claude mcp add --scope local --transport stdio asr -- "$(command -v asr-tool)" mcp --inbox "$PWD/datasets/inbox"
```

客户端自动启动和关闭本机 MCP 服务，查稿时接收所请求的文字或音频片段。[只读查稿、取消授权和工具参数](docs/05-usage/agents.md)

</details>

### 3. 本机 CLI

将 `datasets/会议.m4a` 换成音视频文件路径。默认在原文件旁生成 TXT，也可指定 SRT 字幕文件名。

```bash
asr-tool "datasets/会议.m4a"
asr-tool "datasets/会议.m4a" -o "datasets/会议.srt"
```

用 `-l auto` 自动识别语种，也可以直接指定语言，如中文 `-l zh`、日语 `-l ja`。中英混说可用 `--qwen -l zh-en` 开启双语复核。

加 `--whisper` 可标注发言人。Mac 也支持 `--meeting`（`--qwen-meeting`）会议模式。

用任务编号替换 `TASK_ID`，转写完成后导出 JSON。

```bash
asr-tool task run "datasets/会议.m4a" --progress
asr-tool task result TASK_ID > datasets/meeting.json
```

转写中断后，用 `asr-tool task list` 找到任务编号，再运行 `asr-tool task resume TASK_ID --progress`。

在 Mac 上转写中文会议时，加 `--meeting --review` 可以复核发言人和关键数字。要实时转写麦克风输入，运行 `asr-tool --live`，按 Ctrl-C 停止。[CLI 参数和模型准备](docs/05-usage/cli.md)

<details>
<summary>检查运行环境和迁移旧模型</summary>

运行 `asr-tool doctor` 检查环境。在 Mac 上，用 `asr-tool models plan transcription` 估算还要下载多少数据。

模型下载失败后，Agent 能从任务状态里看到[失败原因和处理建议](docs/05-usage/agents.md#模型下载失败时)。

从旧版升级时，先用 `asr-tool models migrate --dry-run` 预览[离线迁移](docs/05-usage/cli.md#迁移旧版权重)结果。迁移后，其他 Hugging Face 客户端也能使用这些权重。

</details>

### 4. 在另一台电脑上转写

在工作站上安装 asr-tool、uv 和 FFmpeg，然后启动服务。

```bash
asr-tool serve
```

在笔记本上建立 [SSH 隧道](docs/05-usage/http.md#从另一台电脑访问)，另开终端上传录音。

```bash
curl --fail-with-body -F file=@meeting.mp4 -F model=auto -F language=auto \
  http://127.0.0.1:8765/v1/audio/transcriptions
```

[注册远程转写 MCP](docs/05-usage/agents.md#录音在客户端模型在服务器) · [部署、续传与删除](docs/05-usage/http.md) · [Docker](docs/05-usage/platforms.md#docker-部署)

### 5. macOS App

[下载桌面版](https://github.com/xpfo-go/asr-tool/releases/download/v3.9.0/asr-desktop-macos-arm64.dmg)（Apple Silicon，macOS 15 及以上）

- `ASR 文件转写.app` 导入录音或视频后，点击时间戳回听。按 ⇧⌘G 粘贴 Agent 返回的 `稿件ID#段落编号`，可跳到指定段落。
- `ASR Dictation.app` 启动后常驻菜单栏。授权麦克风和辅助功能，按住右 Option 说话，松开后定稿。退出应用即释放模型。

[macOS 操作指南](docs/05-usage/macOS.md) · [纠错效果对比](docs/07-research/experiments/29-runtime.md) · [模型内存占用](docs/05-usage/agents.md#模型什么时候占用内存)

<details>
<summary>从源码打包 macOS 应用</summary>

```bash
tools/dev package
open "build/releases/v3.9.0/ASR 文件转写.app"
```

</details>

## 平台与硬件

[3.9.0 下载](https://github.com/xpfo-go/asr-tool/releases/tag/v3.9.0) · [版本说明](docs/releases/v3.9.0.md) · [Windows 和 Linux 安装指南](docs/05-usage/platforms.md)

| 平台 | 文件转写 | 桌面应用 |
| --- | --- | --- |
| macOS · Apple Silicon | Qwen3-ASR 1.7B 8-bit（MLX）、Whisper（Metal） | [文件转写和听写](#5-macos-app) |
| Windows · x86-64 | Qwen3-ASR（Transformers）、Whisper | [托盘听写预览](docs/05-usage/platforms.md#windows-听写预览) |
| Linux · x86-64、ARM64（[Docker 部署](docs/05-usage/platforms.md#docker-部署)） | Qwen3-ASR（Transformers）、Whisper | - |

Apple Silicon 上，文件转写默认用 MLX 运行 Qwen3-ASR 1.7B。听写时，[M2 Pro（10 核、16 GB）](docs/07-research/experiments/30-hardware.md) 可用 `--adaptive` 开启[中英混说自动选模](docs/05-usage/macOS.md#中英混说原稿听写)，根据可用内存和热词设置选择 X-ASR 或 Zipformer + Whisper。

Windows 和 Linux 根据可用内存和单卡剩余显存自动选择 Qwen3-ASR 的模型大小，优先使用 NVIDIA 显卡。运行 `asr-tool models plan portable` 查看选择结果。

<details>
<summary>Qwen3-ASR 自动选模顺序与内存要求</summary>

| 推理设备 | Qwen3-ASR | 最低可用内存 | 最低可用显存 |
| --- | --- | ---: | ---: |
| NVIDIA CUDA | 1.7B | 5 GiB | 6 GiB |
| NVIDIA CUDA | 0.6B | 3 GiB | 3 GiB |
| CPU | 1.7B | 12 GiB | - |
| CPU | 0.6B | 6 GiB | - |

程序从上到下选择第一个满足条件的配置。可用资源不足时，默认改用 Whisper。

</details>

Whisper 会自动选择可用的 GPU 或 CPU。运行 `asr-tool hardware` 查看设备。Windows 正式包通过 PyTorch 为 Qwen 提供 CUDA 加速，Whisper 默认用 CPU，也可[构建 CUDA 版](docs/05-usage/platforms.md#windows-上的-whisper-cuda-构建)。

[选型与构建](docs/05-usage/platforms.md) · [推理引擎对比](docs/04-testing/benchmark/quickstart.md#对比推理引擎)

## Benchmark

[Windows · RTX 3060](#windows-上的-cpu-与-cuda) · [Mac · M2 Pro](#文件转写速度与准确率) · [多人会议](#多人会议) · [复现实验](#复现实验)

### Windows 上的 CPU 与 CUDA

用 RTX 3060 转写 308.2 秒的 FLEURS 普通话录音，Whisper turbo 只用 **10.66 秒**，速度是 CPU 的 **45.8 倍**。

| 模型 | CPU 耗时 | CUDA 耗时 | 加速比 | CPU 字错率 | CUDA 字错率 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Whisper turbo | 487.64 秒 | **10.66 秒** | 45.8× | 4.88% | **4.75%** |
| Qwen3-ASR 0.6B | 127.61 秒 | 29.11 秒 | 4.4× | 5.26% | 5.26% |
| Qwen3-ASR 1.7B | - | 35.25 秒 | - | - | 5.52% |

Windows 11 · i7-13700F · 16 GB 内存 · RTX 3060 12 GB · [中英混说测试](docs/07-research/experiments/windows-nvidia.md#合并前回归) · [批量与长录音测试](docs/07-research/experiments/windows-nvidia.md#批量与长录音)

### 文件转写速度与准确率

在 M2 Pro（16 GB）上，Qwen3-ASR 1.7B 8-bit 转写 23 份单声道录音（共 46 分 27 秒）用时 **4 分 31 秒**，约为实时速度的 **10.3 倍**。

| 场景 | 数据集 | 份数 | 音频时长 | 转写耗时 | 字错率（CER） | 词错率（WER） |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 中文演讲 | SpeechIO | 6 | 1,413.35 秒 | 114.63 秒 | **2.29%** | - |
| 中英混说 | ASCEND | 11 | 1,163.08 秒 | 119.63 秒 | **10.82%** | 24.31%（英文） |
| 英文朗读 | CoVoST | 6 | 210.48 秒 | 36.33 秒 | - | **4.50%** |

[测试配置与原始结果](docs/07-research/experiments/01-delivery.md#rc33-单声道交付复现2026-12-21)

### 模型对比

在 11 份 ASCEND 中英混说录音上，Mac 默认的 Qwen3-ASR 1.7B 8-bit 比 Whisper large-v3-turbo Q8 少了 **54.9%** 的字符错误。两者的字错率分别为 **10.82%** 和 23.96%。

![Qwen 与 Cohere 的原稿字错率。中文演讲 2.29% 和 3.46%，普通话朗读 7.36% 和 6.31%，中英混说 10.82% 和 11.77%。](docs/04-testing/benchmark/mono-cer.svg)

[演讲与朗读实验](docs/07-research/experiments/25-scenario-ablation.md) · [中英混说四模型对比](docs/07-research/model-selection.md#离线中英混说)

### 解码速度与内存占用

在同一段 58.46 秒的录音上，从 Qwen3-ASR 1.7B 换到 0.6B，解码时间缩短了 **53%**，MLX 峰值内存用量减少了 **1.45 GiB**。

![中英混说字错率、解码耗时与 MLX 峰值内存对比](docs/04-testing/benchmark/mlx-cost.svg)

[模型加载和解码耗时](docs/07-research/experiments/25-scenario-ablation.md#小模型能节省多少资源)

### 多人会议

[6 段 AliMeeting 单路远场录音](docs/04-testing/results.md#多人会议)的原稿字错率为 **14.65%**。对照整场录音复核发言人后，按发言人统计的字错率下降了 **27.25 个百分点**。

| 指标 | 复核前 | 复核后 |
| --- | ---: | ---: |
| 说话人分离错误率（DER） | 42.85% | **30.01%** |
| 按发言人分别统计的字错率（cpCER） | 62.51% | **35.26%** |

### 复现实验

[评测指南](docs/04-testing/benchmark/quickstart.md) · [长音频转写性能](docs/04-testing/results.md) · [评测方法](docs/04-testing/04-benchmark.md) · [验收标准](docs/01-requirements/02-product-goals.md)

<details>
<summary>查看 Windows 和 Apple Silicon 的评测命令</summary>

在仓库根目录运行以下命令，加 `--dry-run` 可预览实验计划。

Windows 上对比 Qwen3-ASR 的 CPU 和 CUDA 性能。复测 Whisper 时，[指定支持 CUDA 的可执行文件](docs/07-research/experiments/windows-nvidia.md#复现)。

```powershell
python tools/dev bench run --suite fleurs --case fleurs-cmn-00-replay-dev --model qwen-0.6b --devices cpu,cuda
```

在 Apple Silicon 上比较四个模型的错误率，再测量模型加载后的解码耗时。

```bash
tools/dev bench compare --suite mixed --quality-only \
  --models qwen-1.7b-q8,cohere-2b-q8,qwen-0.6b-q8,whisper-turbo
tools/dev bench compare --suite mixed --case ascend-spk12-ses1-mixed-dev \
  --models qwen-1.7b-q8,qwen-0.6b-q8,cohere-2b-q8 --warm-runs 2
```

</details>

## 项目对比

一场会议只需转写一次。用 asr-tool 在命令行生成会议稿后，可以直接让 Codex 查找原话、截取对应的录音，或导出整场会议的字幕。

| 使用场景 | 同类项目 | asr-tool 的优势 |
| --- | --- | --- |
| 桌面听写 | [Handy](https://github.com/cjpais/Handy) | Mac 上可为人名和专业术语设置热词，松开快捷键后由本机模型复核。 |
| 录音与字幕 | [Buzz](https://github.com/chidiwilliams/buzz) | CLI、MCP 和 HTTP 共用转写记录。会议稿带发言人和时间戳，可从任意一段回听原音。 |
| 模型部署 | [FireRedASR](https://github.com/FireRedTeam/FireRedASR) · [whisper.cpp](https://github.com/ggml-org/whisper.cpp) · [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | 一条命令启动转写服务，客户端用同一套 API 调用 Qwen3-ASR 和 Whisper。 |

选模型时，可以用自己的录音对比识别错误率、耗时和内存占用。换模型或推理引擎后，通过[评测适配器](docs/04-testing/benchmark/quickstart.md#接入研究模型)复用同一套测试。

## 文档与贡献

[Skill 与 MCP](docs/05-usage/agents.md) · [命令行](docs/05-usage/cli.md) · [HTTP API](docs/05-usage/http.md) · [macOS 操作](docs/05-usage/macOS.md) · [全部文档](docs/Index.md)

[项目导览](docs/02-architecture/project.md) · [贡献指南](docs/09-contributing/CONTRIBUTING.md) · [CLI 入口](src/apps/cli/main.cpp)

提交模型或推理引擎改动时，请附上同一批录音的错误率、耗时和内存占用对比。

## 参考项目与论文

[Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) · [whisper.cpp](https://github.com/ggml-org/whisper.cpp) · [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) · [Transformers](https://github.com/huggingface/transformers) · [PyTorch](https://github.com/pytorch/pytorch) · [MLX](https://github.com/ml-explore/mlx) · [mlx-audio](https://github.com/Blaizzy/mlx-audio)

[Whisper](https://arxiv.org/abs/2212.04356) · [CB-Whisper](https://aclanthology.org/2024.lrec-main.262/) · [CTC 关键词检测](https://arxiv.org/abs/2406.07096) · [研究笔记](docs/07-research/literature.md)

## Acknowledgements

感谢以上开源项目和 [FFmpeg](https://ffmpeg.org/)、[Silero VAD](https://github.com/snakers4/silero-vad)、[3D-Speaker](https://github.com/modelscope/3D-Speaker) 的维护者。评测用的公开录音和标注来自 ASCEND、SpeechIO、CoVoST、FLEURS 和 AliMeeting，感谢各数据集的贡献者。

## License

源码采用 [MIT 许可证](LICENSE)。模型、数据和第三方组件各有使用条款，详见[组件清单](docs/06-licensing/components.md)和[第三方声明](docs/06-licensing/THIRD_PARTY_NOTICES.txt)。
