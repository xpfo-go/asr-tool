<h1 align="center">
  <img src="docs/05-usage/assets/asr-tool.svg" alt="asr-tool · 面向人和 Agent 的本地语音识别" width="100%">
</h1>

<p align="center"><strong>本地语音识别，让人和 Agent 从文字回到原音。</strong></p>

<p align="center">
  <a href="#about">About</a> ·
  <a href="#平台与硬件">平台与硬件</a> ·
  <a href="#benchmark">Benchmark</a> ·
  <a href="#项目对比">项目对比</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#文档与贡献">文档与贡献</a> ·
  <a href="docs/05-usage/README_en.md">English</a>
</p>

## About

asr-tool 把录音和视频转成可检索、可回听的稿件。你可以在电脑上直接转写，也可以把授权的录音交给 Codex 或 Claude Code 处理。

会议里说的是“预算增加到三十万”，还是“预算增加了三十万”？让 Agent 找到相关段落，把它返回的 `稿件ID#段落编号` 粘贴到 macOS 文件版（⇧⌘G），点时间戳就能听到那句话。

> 找出这次会议里讨论预算上限的原话。逐条给出段落定位码、时间和原文，金额有分歧的地方单独列出。

- **在 macOS 上听写。** 按住右 Option 说话，文字写入当前输入框。松开后定稿。
- **从长录音找到原话。** 导入单声道或立体声录音、视频，导出文字、JSON 或字幕。会议模式可标注发言人和重叠发言，复核模式会标出两套识别结果中有分歧的数字、否定词和英文。
- **人与 Agent 共用一份稿件。** 在命令行提交任务，由 MCP 查询进度、搜索段落、截取获授权的原音。中断后可按任务编号恢复，查稿无需重新识别。

语音识别在运行引擎的设备上完成。各入口共用[模型缓存](docs/05-usage/cli.md#模型)。来自 Hugging Face 的权重直接复用 Hub 缓存，首次使用时按需下载缺件。使用 Agent 时，客户端会收到所请求的文字或音频。[授权范围和模型生命周期](docs/05-usage/agents.md)

**快速开始**　[Skill](#1-安装-skill) · [MCP](#2-让-agent-通过-mcp-调用) · [CLI](#3-本机-cli) · [HTTP](#4-http-服务) · [macOS App](#5-macos-app)

## 平台与硬件

三个平台共用文件转写命令。下表依据当前[命令行入口](src/apps/cli/main.cpp)、[构建配置](CMakeLists.txt)和[设备检测](src/adapters/platform/platform.cpp)整理。

| 平台 | 当前入口 | 文件识别与加速 |
| --- | --- | --- |
| macOS · Apple Silicon | CLI、Skill、MCP、HTTP、文件转写与听写 App | 默认 Qwen3-ASR + MLX，Whisper 可用 Metal |
| Windows · x86-64 | 文件 CLI、Skill、[托盘听写原型](docs/05-usage/platforms.md#windows-听写预览) | Whisper 使用 CPU，[从源码构建](docs/05-usage/platforms.md)可启用 CUDA |
| Linux · x86-64、ARM64 | CLI、Skill、[MCP 和 HTTP 服务](docs/05-usage/platforms.md#linux-服务) | Whisper 使用 CPU，[从源码构建](docs/05-usage/platforms.md)可启用 CUDA |

已在 Ubuntu 24.04 ARM64 容器中用 CPU 验证任务提交、取消、重试和跨入口查稿。Windows 托盘原型可从源码独立构建。运行 `asr-tool hardware` 查看本机可初始化的 Whisper 后端。

同一批录音可以通过 [Benchmark 适配器](docs/04-testing/benchmark/quickstart.md#对比推理引擎)比较模型、推理引擎和设备。macOS 听写提供可选的[自动选择模式](docs/05-usage/macOS.md#中英混说原稿听写)，目前仅在[已测的 M2 Pro 10 核、16 GB 配置](docs/07-research/experiments/30-hardware.md)上按可用内存、声学热词和回放结果选择流式方案。

## Benchmark

### 文件转写速度与准确率

**46 分 27 秒录音，合计 4 分 31 秒出稿，约 10.3 倍实时速度。** 这是 [RC3.3 文件版](docs/07-research/experiments/01-delivery.md#rc33-单声道交付复现2026-12-21)在 M2 Pro、16 GB 上逐份处理 23 份单声道开发回放的结果，每份运行一次，耗时不含字幕导出。

| 场景 | 数据集 | 份数 | 音频时长 | 出稿耗时 | 原稿错误率 | 最差单份 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 中文演讲 | SpeechIO | 6 | 1,413.35 秒 | 114.63 秒 | **CER 2.29%** | 3.92% |
| 中英混说 | ASCEND | 11 | 1,163.08 秒 | 119.63 秒 | **CER 10.82%** | 18.22% |
| 英文朗读 | CoVoST | 6 | 210.48 秒 | 36.33 秒 | **WER 4.50%** | 7.55% |

文件版使用 Qwen3-ASR 1.7B 8-bit、60 秒独立窗口、温度 0，中文和混说用 `zh`，英文用 `auto`。关闭文字纠错、说话人分析和额外复核。388 段正文按序合并并去掉空白后，与识别原稿一致。

字错率（CER）和词错率（WER）按组累计删除、插入和替换次数，再除以原始参考稿的总字数或词数，越低越好。混说只覆盖 3 名说话人，单看其中的英文，839 个参考词的 WER 为 **24.31%**。这些公开片段用于模型选型。

### 模型对比

![Qwen 与 Cohere 的原稿字错率。中文演讲 2.29% 和 3.46%，普通话朗读 7.36% 和 6.31%，中英混说 10.82% 和 11.77%。](docs/04-testing/benchmark/mono-cer.svg)

**为什么文件版默认用 Qwen3-ASR 1.7B？** 在同一批演讲和混说录音上，它比 Cohere 分别少错 59 和 61 个字符。Cohere 在朗读上少错 155 个字符，单独统一整数写法后，差距缩小到 42 个。图中保留原始评分。

两套方案均用 MLX 8-bit。Qwen 固定 60 秒分窗，Cohere 用中文逐字模式，按静音切分，最长 35 秒。图中包含分窗策略带来的差异。[演讲与朗读实验](docs/07-research/experiments/25-scenario-ablation.md) · [混说四模型对照，含 Whisper](docs/07-research/model-selection.md#离线中英混说)

### 解码速度与内存占用

![Qwen 1.7B 换成 0.6B 后，混说 CER 从 10.82% 升至 12.06%，一条短录音的热解码从 3.099 秒缩至 1.463 秒，MLX 分配峰值从 3.806 降至 2.358 GiB。](docs/04-testing/benchmark/mlx-cost.svg)

在 11 份混说录音中，Qwen 0.6B 比 1.7B 多错 **79 个字符**，其中多了 48 次删除。右侧两列只测了其中一条 58.46 秒的录音。每个模型加载一次，首次解码后再跑两次，取耗时中位数。小模型热解码耗时减少 **53%**，MLX 分配峰值降低 **1.45 GiB**。整机内存需求和实时听写延迟需另测。[加载、首次解码与热解码明细](docs/07-research/experiments/25-scenario-ablation.md#小模型能节省多少资源)

### 多人会议的发言人归属

[6 段 AliMeeting 单路远场录音](docs/04-testing/results.md#多人会议)的原稿 CER 为 **14.65%**。固定文字和时间戳，只复核全场发言人编号，分离错误率（DER）从 42.85% 降到 **30.01%**，按人拼接后的字错率（cpCER）从 62.51% 降到 **35.26%**。其中 2 段改善，4 段不变，最差一段 DER 仍有 62.16%。引用多人抢话时的结论前，请回听原音。

### 复现实验

按[评测快速开始](docs/04-testing/benchmark/quickstart.md)准备数据和模型。第一条命令比较混说原稿，第二条在同一条短录音上测热解码。加 `--dry-run` 可先查看运行计划。

```bash
tools/dev bench compare --suite mixed --quality-only \
  --models qwen-1.7b-q8,cohere-2b-q8,qwen-0.6b-q8,whisper-turbo
tools/dev bench compare --suite mixed --case ascend-spk12-ses1-mixed-dev \
  --models qwen-1.7b-q8,qwen-0.6b-q8,cohere-2b-q8 --warm-runs 2
```

[文件出稿与长录音计时](docs/04-testing/results.md) · [评测方法](docs/04-testing/04-benchmark.md) · [产品验收标准](docs/01-requirements/02-product-goals.md)

## 项目对比

| 你的主要需求 | 可以先看 | 典型用法 |
| --- | --- | --- |
| 用本地录音生成会议稿，再和 Agent 核对出处 | **asr-tool** | 按段落定位码回听原音，用 CLI、MCP 或 HTTP 复用同一任务 |
| 跨平台按键听写 | [Handy](https://github.com/cjpais/Handy) | 按键录音，识别后粘贴到正在使用的应用 |
| 管理本地音视频和 YouTube 转写 | [Buzz](https://github.com/chidiwilliams/buzz) | 监控文件夹、搜索回放、导出字幕 |
| 研究中文、方言和英语识别模型 | [FireRedASR](https://github.com/FireRedTeam/FireRedASR) | 比较 AED 与 LLM 两种识别方案 |
| 在原生程序里嵌入 Whisper | [whisper.cpp](https://github.com/ggml-org/whisper.cpp) | 选择硬件后端和量化权重 |
| 组合跨平台语音处理能力 | [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | 集成流式识别、语音活动检测和说话人分析 |

## 快速开始

以下示例使用 3.2.1。macOS 和 [Linux](docs/05-usage/platforms.md#linux-服务) 支持任务管理、MCP 和 HTTP。Windows 用户可在 Git Bash 中安装 Skill 和 CLI，用第 3 节的前两条命令转写文件。

| 我想做什么 | 选择 | 模型什么时候加载 |
| --- | --- | --- |
| 给 Codex 或 Claude Code 一段录音，让它转成文字 | Skill | Agent 调用 CLI 时 |
| 让 Agent 查稿、回听、提交任务 | 本机 MCP | 提交转写时，查稿无需加载 |
| 在终端生成文字、JSON 或字幕 | CLI | 每次转写时 |
| 让脚本或另一台电脑提交转写任务 | HTTP 服务 | 服务保持运行，转写按需加载 |
| 手动核对会议稿或随时口述 | macOS App | 文件版按需加载，听写版后台待命 |

### 1. 安装 Skill

**使用 GitHub 公开版**，在终端运行安装脚本，选择 Codex 或 Claude Code。脚本同时安装共享 CLI。安装后重开终端和 Agent 会话。运行 `asr-tool --version` 核对版本。

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh | bash
```

**从源码构建 [3.2.1](docs/releases/v3.2.1.md)**，在 Apple Silicon Mac 上准备 Xcode 命令行工具、Git 和 Python 3，从仓库根目录运行。Linux 和 Windows 用户请看[各平台构建说明](docs/05-usage/platforms.md)。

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

两条命令分别生成 TXT 和字幕。Windows 和 Linux 使用 Whisper，Apple Silicon 默认使用 Qwen3-ASR 1.7B 8-bit。

在 macOS 上，生成匿名说话人编号时加 `--meeting`，要用 Whisper 时加 `--whisper`。需要保存任务、重试或反复取稿时，用下面的命令，将 `TASK_ID` 换成返回的任务编号。

```bash
asr-tool task run "datasets/会议.m4a" --progress
asr-tool task result TASK_ID > datasets/meeting.json
```

中断后用 `asr-tool task list` 找到任务，再用 `asr-tool task resume TASK_ID --progress` 恢复。中文会议需要核对说话人归属或数字分歧时，在录音路径后加 `--meeting --review`。首次准备前用 `asr-tool models plan transcription` 预估空间，运行 `asr-tool doctor` 检查环境。

中文夹英文用 `-l zh`，英文为主用 `-l auto`。macOS 实时麦克风转写用 `asr-tool --live`，按 Ctrl-C 停止。[CLI 参数和模型准备](docs/05-usage/cli.md)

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
  -d '{"recording_id":"1"}' "$base/v1/tasks"
```

第二条请求会提交一份转写任务，返回任务编号。完成后执行 `kill "$asr_pid"` 停止服务。完整的[提交、查进度、取稿和远程连接示例](docs/05-usage/http.md)也适用于长期运行的 Mac 和 Linux 服务器。

### 5. macOS App

在 Apple Silicon Mac 上使用 macOS 15 或更新版本。下载并解压[桌面版](https://github.com/xpfo-go/asr-tool/releases/download/v3.2.1/asr-desktop-macos-arm64.zip)，或在仓库根目录从源码打包。

```bash
tools/dev package
open "build/releases/v3.2.1/ASR 文件转写.app"
```

选择录音后，点击段落时间戳回听。想边说边写，打开同目录的 `ASR Dictation.app`，授权麦克风和辅助功能，按住右 Option 说话，松开定稿。

听写默认用 Zipformer 实时出字，句末由 Whisper 复核。常规听写可连接 Ollama、llama.cpp 或 MLX LM。X-ASR 默认只做内置整理，详见[同一批原稿的五档纠错对照](docs/07-research/experiments/29-runtime.md)。[macOS 操作指南](docs/05-usage/macOS.md) · [各入口的模型生命周期](docs/05-usage/agents.md#模型什么时候占用内存)

## 文档与贡献

[Skill 与 MCP](docs/05-usage/agents.md) · [命令行](docs/05-usage/cli.md) · [HTTP API](docs/05-usage/http.md) · [macOS 操作](docs/05-usage/macOS.md) · [项目导览](docs/02-architecture/project.md) · [贡献指南](docs/09-contributing/CONTRIBUTING.md) · [全部文档](docs/Index.md)

## 参考项目与论文

- [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) 提供文件识别和时间对齐模型。[MLX](https://github.com/ml-explore/mlx) 与 [mlx-audio](https://github.com/Blaizzy/mlx-audio) 支持本机推理。
- [Whisper](https://arxiv.org/abs/2212.04356) 和 [whisper.cpp](https://github.com/ggml-org/whisper.cpp) 用于原生转写和交叉核对。[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 支持流式识别和说话人分析。
- [CB-Whisper](https://aclanthology.org/2024.lrec-main.262/) 和 [CTC 关键词检测](https://arxiv.org/abs/2406.07096) 是术语识别研究的参考。更多论文和实验结论见[研究笔记](docs/07-research/literature.md)。

## Acknowledgements

感谢上述项目以及 [FFmpeg](https://ffmpeg.org/)、[Silero VAD](https://github.com/snakers4/silero-vad)、[3D-Speaker](https://github.com/modelscope/3D-Speaker) 的维护者。感谢 ASCEND、SpeechIO、CoVoST、FLEURS 和 AliMeeting 的贡献者提供公开录音和标注。

项目源码采用 [MIT 许可证](LICENSE)。模型、数据和第三方组件按各自的条款使用，详见[组件清单](docs/06-licensing/components.md)和[第三方声明](docs/06-licensing/THIRD_PARTY_NOTICES.txt)。
