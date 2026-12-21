# 命令行、模型与 Agent

## 依赖

- 必需：`ffmpeg`、已准备的本地模型
- 模型准备需要 `curl` 和 `tar`。构建 Core ML 对照版本时，准备编码器另需 `unzip`。
- `ffmpeg` 安装：macOS `brew install ffmpeg`，Linux `sudo apt install ffmpeg`，Windows `choco install ffmpeg`

可通过 MCP 把指定稿件和段落引用交给 Agent。macOS 上还可提交经授权的录音，并用同一任务 ID 在 MCP 和 CLI 查询、取消、重试或读取稿件及字幕。MCP 需要 `uv`。同名或改名的原音可在 [文件版 MCP](macOS.md#同名录音匹配) 调用 `list_recordings(include_sha256=true)`，按稿件的 `source.sha256` 匹配。 [读取稿件](../03-design/01-runtime-contracts.md#mcp-读取稿件) · [文件任务](../03-design/01-runtime-contracts.md#mcp-文件任务) · [导出段落原音](../03-design/01-runtime-contracts.md#按段落截取原音)

在新版 Mac 源码构建中，选中单段正文按 ⇧⌘C 复制段落定位码。在同一份 JSON 的窗口按 ⇧⌘G，粘贴 Agent 返回的定位码，点击选中段落的时间戳即可核听。[桌面与 Agent 定位同一段](../03-design/01-runtime-contracts.md#桌面与-agent-定位同一段)

查找发言时，可给 `read_transcript` 或 `read_file_task` 传入 `query`，例如 `"项目预算"`。返回命中段落及原音位置。[3.0.0 MCP](macOS.md#混说短语检索) 也能用“被 ASML 认可”查到“被ASML认可”。遇到[跨段命中](../03-design/01-runtime-contracts.md#按关键词核听)时，请分别核对两段的发言人和原音。

---

## 可选的中英混说离线原稿

Apple Silicon 源码版可以选择 Qwen3-ASR 转写文件。文件和听写的默认引擎保持原样。Mac 听写支持[低音量增强](macOS.md#低音量听写增强)和[本地短段复核试用入口](macOS.md#中文与混说听写复核)。准备 Python 3.11 以上的独立虚拟环境，安装 `mlx-audio==0.6.12` 和 `mlx==0.32.5`，准备本地 [1.7B 8-bit](https://modelscope.cn/models/mlx-community/Qwen3-ASR-1.7B-8bit) 或 [0.6B 8-bit](https://modelscope.cn/models/mlx-community/Qwen3-ASR-0.6B-8bit) 模型目录。前者在三段手机对话中漏字较少，后者更快、占用更低。运行环境和权重未打入发布包。

从仓库根目录执行，替换路径。最后一个参数可省略，省略时按识别窗口回听。

```bash
bash tools/setup/setup-qwen.sh /path/to/venv /path/to/1.7b-8bit /path/to/forced-aligner-8bit
asr-tool task run recording.m4a --qwen -l zh --progress
asr-tool task result TASK_ID > draft.json
asr-tool task result TASK_ID -f srt > draft.srt
```

配置脚本断网校验已有文件，复制适配器并链接虚拟环境和权重。请保留原目录。默认位置为 `~/Library/Application Support/asr-tool/qwen`，已有目录不会被覆盖。试用新版时可为配置脚本与所有调用入口指定同一个尚未创建的绝对目录 `ASR_QWEN_HOME`。配置后重启桌面应用，选“中文与混说原稿（不分说话人）…”。该模式跳过术语、说话人和文字纠错。时间为估计值，重要内容请回听。[Agent 使用方法](../03-design/01-runtime-contracts.md#mcp-文件任务)

**英文长段中夹有普通话。** 可在“英文为主原稿…”的文件选择框勾选“复核英文段中可能漏掉的中文”，或用 `asr-tool task run recording.m4a --qwen -l zh-en`。需本版脚本配置的 1.7B 8-bit 和本机双语 Zipformer（可用 `asr-tool --prepare-models` 预先准备）。这会增加耗时。系统在两种模型都识别出相符中文时改用同一段的中英混说结果，初稿保留在 JSON 的 `primary_text`。复核失败或证据不足的段落沿用自动原稿。纯英文可直接用 `-l auto`，中文为主仍建议 `-l zh`。[开发对照与局限](../07-research/experiments/19-dictation.md#bilingual-file-review-2026-12-19)

**长文件与重试。** 本地 Qwen 固定分窗按需读取 16 kHz、16 位单声道 PCM WAV，识别和时间对齐共用同一采样时间轴。单音轨 AAC 或 ALAC 的 M4A、MP4 经 FFmpeg 解码到本机匿名临时文件，每小时约需 110 MiB 临时空间，关闭即释放。其他格式沿用原解码方式。遇到解码不完整提示，请检查原录音是否传输完毕及磁盘空间。仅部分缺尾文件能被自动发现。取消或失败后可用 `asr-tool task retry TASK_ID --progress` 核验原音并从头重试。每次尝试生成新任务 ID。桌面菜单中的“从头重试原稿（不纠错）”只做识别和已选的复核，跳过文字纠错。

**已保存两份稿，如何找出不同的数字或否定？** 配置本版 Qwen 文件适配器后，从会议稿窗口点“对照另一稿…”，选择同一录音的另一份 JSON。只比较已有文字，不重新识别。结果窗内点“查看分歧”和“核对原音”，需要保留时另存。也可直接运行下列命令，使用 Python 3.11 或更新版本即可，不加载模型。

```bash
python3 adapters/recognition/qwen/compare_drafts.py meeting.asr.json meeting.asr-2.json -o review.json
```

两份稿件必须包含相同的录音指纹。结果保留第一份的正文、说话人、时间和已有提示。重复提示不再追加。第二份可能也有误，未提示也不保证正确。可通过 [MCP 只读回听](../03-design/01-runtime-contracts.md#已保存稿件的只读回听)复核。

**核对数字、否定词和中英混说。** 用本版脚本配置后，在 Qwen 文件选择框勾选“用 Whisper 核对数字、否定词和中英混说”，或运行 `asr-tool task run recording.m4a --qwen -l zh --check-facts --progress`。也可与下方会议模式合用。需要本地 Whisper Turbo 模型，默认关闭。会额外识别一次整份录音。数字提示也覆盖部分[英文月份、星期和相对日期分歧](../07-research/experiments/23-enhancement.md#calendar-comparison-and-cross-cut-playback)。若同一处一份识别为中文，另一份为英文短语，也会提示回听。姓名音译可能触发提示。在桌面点“查看分歧”再点“核对原音”。两种识别都可能出错，提示只供回听，正文和字幕不采纳另一份识别。未提示也可能存在错误。[实测与局限](../07-research/experiments/20-omission.md#local-disagreement-review-2026-12-20)

核对也会比较常见币种、星期、月日及上午和下午等时间表达。带上对齐模型配置新版适配器后，“核对原音”可直接听分歧附近的原始录音。点段首时间戳仍可听整段。Agent 可按[段落内分歧序号](../03-design/01-runtime-contracts.md#mcp-文件任务)取回相同的音频。两种识别都可能有误。[短段复听实验](../07-research/experiments/22-meetings.md#fact-disagreements-and-local-audio-2026-12-20)

**单声道中文会议试用。** 用本版配置脚本带上第三个对齐模型参数，另需本机已准备的说话人模型（首次联网准备可运行 `asr-tool --prepare-models`）。旧配置请保留，在新目录配置后启动新版应用。选择“中文会议原稿（区分说话人，试用）…”或使用下列命令。

```bash
asr-tool task run meeting.m4a --qwen-meeting -l zh --progress
asr-tool task result TASK_ID > meeting.json
```

此入口在原稿上估计匿名说话人，会增加耗时。重叠或证据不足时可能不显示编号，分析失败时保留无归属原稿。不能保证分开同时发言的人。重要决定和发言人请核对原音。[三场手机录音对照](../07-research/experiments/19-dictation.md#speaker-attribution-for-mono-qwen-drafts-2026-12-19)

使用本地 ERes2Net 时，如果整段只识别出一人，但相邻窗口都检测到同一处抢话或换人，程序会自动再分析一次说话人。只有两人都有多段清晰的单独发言，且结果与局部发言一致时才保留第二个编号。原稿文字不变，仍可能漏掉短促插话。[单声道对照和局限](../07-research/experiments/22-meetings.md#recovering-a-second-voice-in-mono-drafts-2026-12-20)

如果已有多个编号，但有的编号很少单独发言，新版会用较短的语音窗口[复核全场归属](../07-research/experiments/22-meetings.md#whole-recording-speaker-review-2026-12-20)。复核会增加处理时间，也可能误合并发言较少的人。首轮重叠提示保留，重叠处不猜人名。使用同一套本地模型，旧用户需用新版配置脚本在新目录准备适配器。超过 4,096 个语音窗口时沿用首轮结果。

**核听插话。** 桌面点“查看重叠”逐段定位，按住 Option 点击时间戳可多听前后各 1.5 秒。Agent 可通过 [MCP 段落索引和原音](../03-design/01-runtime-contracts.md) 使用相同范围。提示可能漏报或误报，前后内容可能属于其他人。若需要分开核听声音，可另配[中文会议分路复听](macOS.md#中文会议分路复听)，只处理点选的短片段。

**多人短会议的另一种原稿。** Apple Silicon 上可以单独试用 [MOSS-Transcribe-Diarize 0.9B](https://huggingface.co/OpenMOSS-Team/MOSS-Transcribe-Diarize/tree/10304d926740cf5a5cee05a268086e3265197910)。它同时识别正文、时间和匿名发言人，能保留部分插话，也可能多写或错归。仅建议用于五分钟以内的短会议。混说和视频请先用原有入口。[同录音对照及局限](../07-research/experiments/22-meetings.md#joint-mono-meeting-drafts-2026-12-20)

使用前述独立 MLX 环境及本机 FFmpeg、ffprobe。预先下载链接版本根目录中的 JSON、TXT、Jinja 和 safetensors 文件，约 1.83 GB，无需下载或执行模型仓库的 Python 代码。准备好后在项目根目录运行下列命令。

```bash
/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  /path/to/venv/bin/python -E -s -B adapters/recognition/qwen/moss_meeting.py meeting.m4a \
  -m /path/to/moss_transcribe_diarize -o meeting-moss.json
```

只接受从零开始的一条单声道或立体声音轨。打开桌面“打开会议稿…”，选择生成的 JSON 和原录音即可核听。重叠标记表示段内有其他编号同时发言，时间为估计值。原始模型输出保存在 `raw_output`。模型生成达到上限、时间无效或输出文件已存在时会报错，已有稿件保持不变。这是独立脚本，未接入共享任务或实时听写。

**可选的重叠发言提示。** 已准备上述 OpenMOSS 模型时，可以让中文会议任务只复听有连续发言线索的重叠段。用新的运行目录配置，保留原有环境。以下命令只影响当前终端及由它启动的程序。

```bash
export ASR_QWEN_HOME="$HOME/Library/Application Support/asr-tool/qwen-hints"
bash tools/setup/setup-qwen.sh --overlap-hints /path/to/moss_transcribe_diarize \
  /path/to/venv /path/to/1.7b-8bit /path/to/forced-aligner-8bit
asr-tool task run meeting.m4a --qwen-meeting -l zh --progress
asr-tool task result TASK_ID > meeting-review.json
```

用新版桌面打开生成的 JSON 和原录音。若同一位说话人的发言被插话打断，且局部复听也支持前后连成一句，回听界面会显示“重叠发言 · 可能为说话人 2”等提示。按住 Option 点击时间戳听上下文。候选编号可能出错，不能据此确认谁作了决定。原稿、正式编号、字幕和导出的纯文本保持不变。每处最多复听 12 秒，增加处理时间。取消设置 `ASR_QWEN_HOME` 可回到默认目录。[同录音对照](../07-research/experiments/24-final.md#speaker-hints-for-mono-interruptions-2026-12-20)

也可直接在上述环境中运行 Qwen 独立脚本。

```bash
python adapters/recognition/qwen/qwen_mlx.py recording.wav -m /path/to/local-model -f txt -o draft.txt
```

另可在同一入口试用本地 [1.7B 8-bit 模型](https://modelscope.cn/models/mlx-community/Qwen3-ASR-1.7B-8bit)。中英交替时建议先试 `--language Chinese`，并回听英文和专名。1.7B 在自动检测下曾将整段混说译成英文。语言提示不能保证逐字保留，纯英语录音不要照用中文提示。

```bash
python adapters/recognition/qwen/qwen_mlx.py recording.wav -m /path/to/1.7b-8bit --language Chinese -f json -o mixed.json
```

八路同步麦克风的中文会议可参阅[八通道独立试稿](../04-testing/benchmark/02-meetings.md#八通道独立试稿)。这项实验仍有误插和漏识，尚未接入默认转写。

英文长会请用桌面“英文为主原稿（不分说话人）…”或 `asr-tool task run recording.m4a --qwen -l auto`。中文提示可能把整段英文翻成中文。

如果怀疑中英文被互译，可以用本地 1.7B 单模型生成带对照的 JSON，再从桌面“打开会议稿…”打开。自动识别为英文且没有汉字的窗口会以中文提示重听，长时间纯英文会增加等待。两次结果存在明显语言分歧时，点击“核对原音”试听。候选本身也可能是翻译。单模型复核保留原始 `text`，对照文字单列在 `paragraphs[].language_alternative`，`checks` 记录复核区间、候选或失败原因。

```bash
python adapters/recognition/qwen/mixed_qwen.py recording.wav --primary /path/to/1.7b-8bit -o compare.json
```

如果本地同时有两个 8-bit 模型，也可显式指定 `--backup` 沿用双模型复核。1.7B 自动识别后，仅当某个窗口缺少中文或拉丁字母时，才用 0.6B 重听这个窗口。小模型须同时给出至少 12 个汉字和 3 段拉丁字母才会替换。长时间只说一种语言时可能误换，部分翻译也可能漏检。JSON 的 `checks` 保留两份候选、时间范围及替换原因，`text` 是合并后的原稿。

```bash
python adapters/recognition/qwen/mixed_qwen.py recording.wav \
  --primary /path/to/1.7b-8bit --backup /path/to/0.6b-8bit -o reviewed.json
```

默认按 60 秒窗口离线识别。单模型入口加 `--window-seconds 20` 可使用较短窗口。若长窗经常出现 `retry`，可试用 `--max-tokens 640`。达到上限后会丢弃该次输出，缩短音频重试。语速很快或术语密集时可能改变断句和识别结果，默认上限不变。

`-f json` 默认包含原文和粗略的窗口范围。单模型入口可另加 `--align-model`，给已识别的中文字和英文词估算回听位置。使用本地 [Qwen3-ForcedAligner 0.6B 8-bit](https://modelscope.cn/models/mlx-community/Qwen3-ForcedAligner-0.6B-8bit) 独立目录，文件要求见[对齐复现步骤](../04-testing/benchmark/04-attribution.md#离线强制对齐与插话顺序)。

```bash
python adapters/recognition/qwen/qwen_mlx.py recording.wav -m /path/to/1.7b-8bit --language Chinese \
  --align-model /path/to/forced-aligner-8bit -o indexed.json
```

原文和识别窗口保持不变。`playback.windows` 按从 0 开始的 `window` 对应原窗口。`tokens` 中的 `start`、`end` 均为相对于原文件开头的秒数，分辨率 80 毫秒。两者可能相等，适合作为跳转提示，不能据此裁掉原音。`window_only` 表示该窗口只能按原范围回听，`empty` 表示没有可对齐的文字。对齐模型不可用时仍保存原稿，`playback.status` 为 `unavailable`。

独立脚本拒绝覆盖已有文件，仅接受已验证的 4-bit 或 8-bit 权重。共享文件任务使用 8-bit。需要说话人或实时输入时继续使用原生工具。[分场景对照](../04-testing/03-acceptance-records.md)

## 公开安装脚本的行为

本机 3.0.0 无需安装脚本。以下仅供核对公开发行版的安装流程。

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

## 模型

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

默认实时链路先用轻量本地模型出 provisional 文本，再用本地 Turbo 模型复核并输出
revision/final 事件。没有云端服务；实时模型和复核模型都必须提前通过
`asr-tool --prepare-models` 准备。公开混合语音评测的文字错误率、延迟和资源占用
见 [EVALUATION.md](../07-research/experiments.md)。

纯英文实时转写可加 `-l en`，英文实时模型就绪时自动使用该模型。模型缺失或不完整时，程序提示并使用双语模型。自动语言和中英混说继续使用双语模型。JSONL 的 `run_start.stream_model` 标明实际模型。

普通话里经常夹杂英文时，macOS 源码版可以用[桌面同款 X-ASR](macOS.md#中英混说原稿听写)。已有桌面模型可直接复用。首次准备时在仓库根目录运行 `bash tools/setup/setup-x-asr.sh`，自定义目录须给安装脚本和命令传相同的绝对路径 `ASR_X_ASR_HOME`。

```bash
asr-tool --live --x-asr -o mixed-live.jsonl
```

该模式自动识别中英文，保留标点，直接输出原稿，跳过 Whisper 复核。首段可能较慢。与 `-p`、`-m` 和指定非自动语言的 `-l` 互斥。读取 JSONL 时按段落编号取 `final`，相邻两段都有正文且后段带 `join_previous: true` 时直接连接，避免切开英文单词。详见[回放对照](../04-testing/records/04-2026-12-20.md#2026-12-20-命令行中英混说原稿)。

文件转写的默认结果保存在输入文件旁，扩展名为 `.txt`。遇到同名文件时依次使用 `-2`、`-3`。程序在本机自动选定结果，同一说话人的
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
- 证据不足的说话人为 `null`；短促插话、远场噪声和同声发言仍可能识别错误，不做声源分离。公开会议评测与复现命令见 [EVALUATION.md](../07-research/experiments.md)。
- 默认分析说话人。只需普通转写时用 `--no-speakers`；说话人模型缺失会告警并继续输出文本，VAD/ASR 模型缺失则报错。

文件转写依次检测增强和原始 PCM。macOS 在数据对齐时使用只读内存映射，其他情况使用可复用的内存缓冲。解码和复核按窗口从增强 WAV 读取。两份临时 WAV 同时存在时，每小时录音约需 440 MiB 临时空间。模型及推理还需额外内存。 [本机对照](../07-research/experiments/11-file.md#mapped-pcm-in-the-macos-file-pipeline-2026-12-17)

## 源码构建与测试

项目维护入口见 [文档索引](../Index.md)，包含当前进度、架构、验收标准和实测记录。

```bash
cmake -B .cache/build/native -DCMAKE_BUILD_TYPE=Release
cmake --build .cache/build/native --parallel 4
ctest --test-dir .cache/build/native --output-on-failure
.cache/build/native/asr-tool --prepare-models
```

使用 `tools/build/build-macos-app.sh` 组装候选时，设置 `ASR_RUN_TESTS=1` 会在签名
前自动构建并运行 CTest 和 Swift 测试。已有本地依赖时可同时设置
`ASR_OFFLINE_BUILD=1`，避免构建阶段联网获取依赖。

构建时下载固定版本依赖，模型不进入 Git。第三方许可见 [THIRD_PARTY.md](../06-licensing/components.md)，本地会议测试结果与限制见 [VALIDATION.md](../04-testing/meeting-validation.md)。

### 实验性实时翻译

仓库提供本地翻译管道，用于评估实时字幕。先准备对应方向的 Marian 模型目录，并准备
Python 3.12、PyTorch 2.6.0、Transformers 4.49.0 和 SentencePiece 0.2.0。
下例使用英译中模型目录，`zh-en` 使用中译英模型目录。

```bash
asr-tool --live | python adapters/translation/live_translation.py \
  --direction en-zh --model-dir /path/to/opus-mt-en-zh
```

同一场会议轮流说普通话和英语时，可以试用双向模式。将两个已准备好的模型分别放在同一目录下的 `en-zh/` 和 `zh-en/`。两个本地进程同时加载，内存需求较高。

```bash
asr-tool --live --x-asr | python adapters/translation/live_translation.py \
  --direction both --model-dir /path/to/opus-models
```

默认每个翻译方向使用 4 个 PyTorch 计算线程。Mac 还要同时运行其他应用时，可以在 Python 命令末尾加 `--cpu-threads 2`。单向和双向都支持，仅影响翻译进程。在 M2 Pro 的[同稿对照](../07-research/experiments/01-delivery.md#opus-cpu-threads-2026-12-21)中，双线程减少了累计 CPU 时间，但密集输入时少交付了 6 句。优先保证积压时的交付量请保留默认值。

双向模式按每次发言的识别文字选择方向。只有汉字和只有拉丁字母的发言分别送往中译英和英译中模型，数字、标点不参与选择。句内混说或只有数字时，默认保留原文并提示 `translation_direction_uncertain`。若确认混说以中文为主，可加 `--mixed-source zh`，以英语为主则用 `--mixed-source en`。这个选项只作用于同时含有汉字和拉丁字母的句子。它无法纠正识别阶段已经发生的误译，仍可能漏掉外文、改坏术语或数字。[本机对照和限制](../04-testing/records/03-2026-12-20.md#2026-12-20-可选双向翻译与连续交付)

管道转发原文事件，并输出带 `utterance_id`、`source_revision` 和音频区间的
`translation`。原文尚未定稿时译文的 `status` 为 `candidate`，对应最终原文的译文为
`final`。原文版本更新时，消费方需要撤销旧版本的候选。`final` 表示该会话内译文版本
已确定，翻译准确性仍需核对。同一句的重复或更旧版本及其 final 后的更新会被忽略。
模型不可用、超时、
输入过长、译文重复或队列满时输出 `translation_error`，包含受影响的原文版本和区间。翻译截止时间为管道收到原文后 2.5 秒，包含模型启动、排队及推理，超时保留原文并报告受影响区间。`latency_seconds` 是管道收到该原文版本后到输出结果的时间。
当一方含有“二〇二五年”或“2025 年”这类明确的四位年份，另一方未找到相同四位数字时，译文事件附带 `year_review`，列出需要核对的年份。该提示不会替换文字。英文拼写的年份、日期和金额等还需人工核对。提示缺失不能证明译文准确。

中译英遇到混说时，若原文连续两个或更多英文词在译文中都找不到，`translation` 事件可附带 `english_review`，例如 `["group meeting", "project port"]`。Agent 可以按同一条事件的发言编号、版本和起止秒数核对原文与原音。请随旧候选一起撤销过期提示。意译、词形变化和原文识别错误都可能触发提示，单个术语和中文漏译也可能漏报。请勿自动补写。[对照与局限](../07-research/experiments/01-delivery.md#mixed-speech-translation-coverage-2026-12-21)

积压时优先翻译定稿。根据同方向上一次推理用时，先处理预计还能按时返回的最早一句。若都来不及，先尝试最新一句。跳过的句子仍在队列中等待，过期后明确报错。同一方向的译文也可能乱序返回，请按发言编号和版本匹配。单句过期后丢弃迟到译文，模型从派发起持续 2.5 秒无响应才触发推理超时重启。
队列满且有候选译文等待时，新到的定稿任务可替换最早等待的候选。管道对该候选版本报告 `translation_queue_full`，保留原文，之后仍可处理这句的定稿版本。
最终原文为空、复核文本非空且复核结果被拒绝时，管道输出 `translation_source_unavailable`，便于定位可能遗漏的语音区间。
模型仅从本地加载。脚本位于仓库内，尚未包含在普通二进制安装中。译文质量及延迟尚未通过实时翻译验收。
管道中的 `Ctrl-C` 由上游实时识别处理，翻译进程继续读取剩余原文和结束事件，完成收尾后退出。
上游提前关闭时，管道先交付仍能完成的译文，再输出失败的 `run_end`，错误码为 `source_interrupted`。上游明确报告失败时，管道保留该结束事件。两种情况退出码均为 1。

如果某句已有非空预览或修订，却一直没有收到对应的原文 `final`，管道会在 `run_end.unfinished_utterances` 列出发言编号 `utterance_id`、最后接收的有效版本 `source_revision` 和音频起止秒数 `start`、`end`。上游声称完成时，管道改报 `failed / source_incomplete` 并退出 1。上游已经失败时保留原错误码。请按这些区间核听，候选译文仍是临时结果。

当前源码的 `asr-tool --live` 还会在 `run_end.utterance_count` 报告本轮发言总数，包含空定稿。管道按从 1 开始的编号核对原文定稿。缺失编号以闭区间列入 `missing_final_ranges`，例如 `[[2,3],[5,5]]` 表示第 2、3、5 段缺定稿。收到超出总数的编号时列出 `highest_observed_id`。两种异常都会阻止成功退出，并保留已交付的译文及上游错误。整段缺失时没有可用时间戳，请对照相邻发言核听。旧引擎缺少总数时无法发现整段传输丢失。引擎本身漏识别的语音仍需核听。[缺段对照](../04-testing/records/01-2026-12-21.md#2026-12-21-实时翻译原文缺段)

**Agent 需要完整的双语稿时**，在翻译命令末尾加 `--require-final-translations`。任一应翻译的原文定稿缺少同版本最终译文时，管道在排空队列后报告 `failed / translation_incomplete` 并退出 1。已有上游错误或 `source_incomplete` 优先。默认保留原文管道的退出行为，`completed` 仍可能有缺译。

两种模式均在有缺译时附带 `run_end.untranslated_finals`，按原文定稿顺序列出发言编号、版本、起止秒数、失败原因和已知方向。没有收到结果或错误的项标为 `translation_missing`。普通空白定稿不计入，只有被拒绝的复核文本时会列出。预览失败后定稿成功也不会计入。请传入原始 ASR 事件，带有 `translation`、`translation_error` 或上述管道生成的结束诊断字段的二次输入会报 `source_invalid_event`。检查只覆盖逐句交付，句内漏译、币种和译意仍需核听。[本机对照](../04-testing/records/01-2026-12-21.md#2026-12-21-实时翻译定稿完整性)
