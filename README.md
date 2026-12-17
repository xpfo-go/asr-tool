# asr-tool

简体中文 | [English](docs/README_en.md)

当前开发版本为 **v2.0.0-rc**，属于预发布版，提供本地会议转写和实时复核。
[方向审查](docs/PRODUCT_DIRECTIONS.md)说明本轮取舍。

本地语音转文字工具，支持单设备录制的多人会议、中英文混合转写、说话人区分和保守纠错。命令行的录音、转写和声纹只在本机处理。

macOS 听写应用可从源码构建。按住右 Option 说话，松手结束。有可写输入框时直接出字，使用浮窗时自动复制结果。文件转写保存到原文件旁，遇到同名稿自动另存。纠错默认关闭，可在设置启用本机 Ollama 或联网 Codex。 [桌面安装与使用](macos/README.md)

文件转写会自动调整录音音量，帮助识别较轻的说话声；说话人分析保留原始音频。无需额外设置。

基于 whisper.cpp、Silero VAD 和 sherpa-onnx。默认模型为 `ggml-large-v3-turbo-q8_0.bin`。macOS 默认使用 Metal，Linux/Windows 使用 CUDA 并支持回退到 CPU。说话人分析使用 CPU。

---

## 依赖

- 必需：`ffmpeg`、已准备的本地模型
- 模型准备需要 `curl` 和 `tar`。构建 Core ML 对照版本时，准备编码器另需 `unzip`。
- `ffmpeg` 安装：macOS `brew install ffmpeg`，Linux `sudo apt install ffmpeg`，Windows `choco install ffmpeg`

可通过 MCP 把指定稿件和段落引用交给 Agent。macOS 上还可提交经授权的录音，并用同一任务 ID 在 MCP 和 CLI 查询、取消、重试或读取稿件及字幕。MCP 需要 `uv`。 [读取稿件](docs/03-design/01-runtime-contracts.md#mcp-读取稿件) · [文件任务](docs/03-design/01-runtime-contracts.md#mcp-文件任务) · [导出段落原音](docs/03-design/01-runtime-contracts.md#按段落截取原音)

---

## 1. 一键安装 / 更新

推荐直接使用 latest release 的一键安装脚本；再次执行同一条命令时，会自动更新到最新 release：

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh | bash
```

试用本次候选版（发布完成后可用，稳定版 `latest` 不受影响）：

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/download/v2.0.0-rc.2/install.sh | ASR_TOOL_RELEASE_TAG=v2.0.0-rc.2 bash
```

脚本会自动完成这些事情：

- 自动探测 `~/.claude/skills`、`~/.codex/skills`、`~/.agents/skills`、`~/.gemini/skills`、`~/.openclaw/skills`、`~/.hermes/skills`
- 交互式多选安装目标；默认全选全部已检测到的 Skill 目录
- 选择界面支持 `Up/Down` 移动、`Space` 勾选/取消、`a` 全选或全不选、`Enter` 确认
- Skill 目录统一安装或更新到 GitHub `latest release`
- 全局共享二进制安装到 `~/.local/bin/asr-tool`
- 全局共享模型目录使用 `~/.cache/whisper/`
- 安装期间准备 ASR、VAD 和说话人模型；之后转写无需网络
- 自动尝试安装 `ffmpeg`；若包管理器不可用则提示手动安装
- 若 `~/.local/bin` 不在 `PATH`，自动写入 shell 配置

说明：

- macOS / Linux：直接在终端运行上面的命令
- Windows：请在 Git Bash 中运行上面的命令；安装完成后 PowerShell 和 `cmd` 里也可以直接执行 `asr-tool`
- 若某个已存在的 Skill 目录有未提交改动，安装脚本会直接报错，不会覆盖你的本地修改

---

## 2. 模型

安装脚本会准备模型。源码构建后或模型缺失时，先执行一次：

```bash
asr-tool --prepare-models
```

只有模型准备命令联网下载文件。正常转写不自动下载，不调用云端服务；离线机器可以从另一台机器复制整个模型目录。

- 默认模型：`ggml-large-v3-turbo-q8_0.bin`（约 800MB）
- 实时模型：`streaming-zipformer-bilingual-zh-en-2023-02-20`（约 200MB），由 `--prepare-models` 一并准备
- 英文实时模型：`streaming-zipformer-en-2023-06-26`（约 70MB），准备失败时可稍后重试，双语模型仍可使用
- 默认目录：macOS/Linux `~/.cache/whisper/`，Windows `%USERPROFILE%\\.cache\\whisper\\`
- 发现策略：优先 `ggml-large-v3-turbo-q8_0.bin`，否则自动查找同目录 `ggml-large-v3*.bin`
- VAD：`ggml-silero-v6.2.0.bin`；分段：`segmentation.onnx`；默认声纹：`3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx`。旧版 `wespeaker_en_voxceleb_resnet34_LM.onnx` 仍可兼容使用。
- 自定义目录：准备和转写均传入 `-m /path/to/models`

手动下载（macOS/Linux）：
```bash
mkdir -p ~/.cache/whisper && curl -fL -o ~/.cache/whisper/ggml-large-v3-turbo-q8_0.bin "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q8_0.bin"
```

开发者可传入 `-DASR_ENABLE_COREML=ON` 构建 Core ML 对照版本，然后运行 `asr-tool --prepare-models` 准备编码器。将曾显式开启 Core ML 的构建目录切回 Metal 时，重新配置并传入 `-DASR_ENABLE_COREML=OFF`。

手动下载（Windows PowerShell）：
```powershell
$dir = "$env:USERPROFILE\.cache\whisper"; New-Item -ItemType Directory -Force -Path $dir | Out-Null; curl.exe -fL -o "$dir\ggml-large-v3-turbo-q8_0.bin" "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q8_0.bin"
```

---

## 使用

### 1) 在 Claude Code / Codex 中使用

可直接给一句提示词，例如：

```text
请把 /path/video_path.mp4 提取文字。
```

### 2) 使用 asr-tool 二进制

```bash
asr-tool recording.mp3
```

```bash
asr-tool meeting.m4a -o transcript.txt
```

```bash
asr-tool audio.mp3 -l zh -p "药物名称、检查项目"
```

```bash
asr-tool audio.mp3 -m /data/models/whisper
```

```bash
asr-tool video.mov -f srt -o subtitles.srt
```

本机实时转写使用默认麦克风，按 `Ctrl-C` 结束；输出为 JSONL，默认写到标准输出：

```bash
asr-tool --live -p "项目名、型号、专业术语" -o meeting-live.jsonl
```

实时链路先用轻量本地模型出 provisional 文本，再用本地 Turbo 模型复核并输出
revision/final 事件。没有云端服务；实时模型和复核模型都必须提前通过
`asr-tool --prepare-models` 准备。公开混合语音评测的文字错误率、延迟和资源占用
见 [EVALUATION.md](docs/EVALUATION.md)。

纯英文实时转写可加 `-l en`，英文实时模型就绪时自动使用该模型。模型缺失或不完整时，程序提示并使用双语模型。自动语言和中英混说继续使用双语模型。JSONL 的 `run_start.stream_model` 标明实际模型。

默认结果保存在输入文件旁，扩展名为 `.txt`。遇到同名文件时依次使用 `-2`、`-3`。程序在本机自动选定结果，同一说话人的
连续片段合并为段落，保留时间位置与说话人，不增加人工校正步骤。
使用 `-o meeting.json`、`-o meeting.srt` 或 `-o meeting.vtt`
即可选择格式，显式 `-f` 优先。显式指定的输出路径已被占用时，命令失败并保留已有文件。

## 多人会议

```bash
asr-tool meeting.mp4 -p "MAP、rolling hours、cycle、graph" -o meeting.json
```

- 自动分析整场录音，输出 `speaker_1`、`speaker_2` 等匿名标签；同一文件内统一编号，不识别真实姓名。
- `-p` 直接提供用户的行业术语，无需另建词表。建议短且贴近录音内容；最多使用末尾 160 tokens。
- 用语音活动检测跳过静音，优先在停顿处分块，并延续少量已接受文本作为上下文；整段低分、局部连续低分或明显重复时会本地重解码。自动语言检测仅在当前证据较弱、仍支持前文语言时沿用前文，明确的语言切换保留原语言。
- 纠错候选改动数字或否定词、大幅改写或增加重复时不自动采用。JSON 的 `corrections` 保留原文、采用的候选和原因；`confidence` 是模型 token 分数，不是正确率。
- 会议声纹默认使用本地 ERes2Net；已安装的旧 WeSpeaker 缓存仍可离线使用，运行 `asr-tool --prepare-models` 可更新。用户无需填写人数或聚类阈值。
- 默认按声学时间对齐文字与说话人；对齐失效时整句保留，只有全句证据一致时才标注说话人，换人或证据不足则留空。`--no-speakers` 跳过说话人分析及额外对齐。
- 检测到的重叠发言标为 `overlap`；`review_reasons` 区分文字低分、重复、纠错被拒、时间近似和说话人不确定。JSON 的 `speaker_turns` 保留独立声音时间轴，`speaker_model` 记录实际模型。
- 自动用同场会议中的清晰声纹复核部分低分片段，连续音频窗口一致支持时才调整归属；JSON 的 `original_speaker` 保留调整前的标签，`attribution_method` 记录复核方式。证据不足或复核失败时保留原结果，无需额外设置。
- 证据不足的说话人为 `null`；短促插话、远场噪声和同声发言仍可能识别错误，不做声源分离。公开会议评测与复现命令见 [EVALUATION.md](docs/EVALUATION.md)。
- 默认分析说话人。只需普通转写时用 `--no-speakers`；说话人模型缺失会告警并继续输出文本，VAD/ASR 模型缺失则报错。

文件转写依次检测增强和原始 PCM。macOS 在数据对齐时使用只读内存映射，其他情况使用可复用的内存缓冲。解码和复核按窗口从增强 WAV 读取。两份临时 WAV 同时存在时，每小时录音约需 440 MiB 临时空间。模型及推理还需额外内存。 [本机对照](docs/EVALUATION.md#mapped-pcm-in-the-macos-file-pipeline-2026-12-17)

## 源码构建与测试

项目维护入口见 [文档索引](docs/INDEX.md)，包含当前进度、架构、验收标准和实测记录。

```bash
cmake -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel 4
ctest --test-dir build --output-on-failure
build/asr-tool --prepare-models
```

构建时下载固定版本依赖，模型不进入 Git。第三方许可见 [THIRD_PARTY.md](docs/THIRD_PARTY.md)，本地会议测试结果与限制见 [VALIDATION.md](docs/VALIDATION.md)。

### 实验性实时翻译

仓库提供本地翻译管道，用于评估实时字幕。先准备对应方向的 Marian 模型目录，并准备
Python 3.12、PyTorch 2.6.0、Transformers 4.49.0 和 SentencePiece 0.2.0。
下例使用英译中模型目录，`zh-en` 使用中译英模型目录。

```bash
asr-tool --live | python adapters/translation/live_translation.py \
  --direction en-zh --model-dir /path/to/opus-mt-en-zh
```

管道转发原文事件，并输出带 `utterance_id`、`source_revision` 和音频区间的
`translation`。原文尚未定稿时译文的 `status` 为 `candidate`，对应最终原文的译文为
`final`。原文版本更新时，消费方需要撤销旧版本的候选。`final` 表示该会话内译文版本
已确定，翻译准确性仍需核对。同一句的重复或更旧版本及其 final 后的更新会被忽略。
模型不可用、超时、
输入过长、译文重复或队列满时输出 `translation_error`，包含受影响的原文版本和区间。翻译截止时间为管道收到原文后 2.5 秒，包含模型启动、排队及推理，超时保留原文并报告受影响区间。`latency_seconds` 是管道收到该原文版本后到输出结果的时间。
队列满且有候选译文等待时，新到的定稿任务可替换最早等待的候选。管道对该候选版本报告 `translation_queue_full`，保留原文，之后仍可处理这句的定稿版本。
最终原文为空、复核文本非空且复核结果被拒绝时，管道输出 `translation_source_unavailable`，便于定位可能遗漏的语音区间。
模型仅从本地加载。脚本位于仓库内，尚未包含在普通二进制安装中。当前一次会话指定一个翻译方向，译文质量及延迟尚未达到实时翻译验收标准。
管道中的 `Ctrl-C` 由上游实时识别处理，翻译进程继续读取剩余原文和结束事件，完成收尾后退出。
上游提前关闭时，管道先交付仍能完成的译文，再输出失败的 `run_end`，错误码为 `source_interrupted`。上游明确报告失败时，管道保留该结束事件。两种情况退出码均为 1。
