# 命令行、模型与 Agent

[macOS 操作](macOS.md) · [模型](#模型) · [Agent](#agent-访问) · [实时转写](#实时转写) · [实时翻译](#实验性实时翻译)

## 首次准备

从 3.5.0 起，运行 `asr-tool setup --dry-run` 可预览设备、待下载的模型和剩余空间。`asr-tool setup` 准备文件转写，会议用 `asr-tool setup meeting`，听写用 `asr-tool setup dictation`。离线检查可用 `asr-tool setup --offline`。权重沿用 Hugging Face 共享缓存。

`asr-tool doctor --human` 显示诊断和修复建议。脚本用 `--json`，未就绪时返回 3。终端语言跟随系统，可用 `ASR_UI_LANGUAGE=zh` 或 `en` 指定，录音语种由 `-l` 控制。

## 选模型和测速

从 3.7.0 起可以先看设备和选型，再用自己的录音计时。请在本机终端执行，远程服务由服务器选择模型。

```bash
asr-tool plan
asr-tool setup --quality fast
asr-tool plan --quality fast --benchmark meeting.wav
asr-tool models inventory
asr-tool batch recordings --quality fast --keep-alive 10m --formats txt,srt
```

| 策略 | Apple Silicon 上的 MLX | Windows 和 Linux 上的 Transformers |
| --- | --- | --- |
| `auto` | 默认 1.7B，系统内存压力达到 critical 时选 0.6B | 优先单张可用显存最多的 NVIDIA 卡。按当前显存和内存选择模型，必要时使用 CPU |
| `fast` | 0.6B，跳过额外的逐字对齐 | 0.6B，优先使用 GPU |
| `accurate` | 1.7B，准备对齐模型 | 优先 1.7B，显卡只能运行小模型时也检查 CPU 预算。资源不足时允许小模型 |

这三档用于普通文件转写。需要会议复核或 `-l zh-en` 时用 `auto` 或 `accurate`。指定 Whisper、提示词或其他语言时仍沿用原有的引擎规则。便携版 Qwen 的[内存预算和手动选项](platforms.md#模型和硬件加速)也适用于服务器。

`plan` 只看当前配置。加 `--benchmark` 后用已缓存的模型识别一次，返回音频时长、整次调用耗时、速度倍数和实际模型。临时稿件随命令结束删除。要比较精度，请用[有参考稿的录音](../04-testing/benchmark/quickstart.md)。

`models inventory` 列出模型来源、用途、总字节数、缺少的字节数和最近使用时间。可在末尾加用途，如 `fast`。时间按 UTC 记录在识别任务准备好权重时，单纯下载不会刷新。没有记录时返回 `null`。

## 在服务器上转写

远程转写需要 uv。[启动服务器](http.md)后，在客户端运行以下命令。`--server` 只影响一次调用，设置 `ASR_SERVER` 后，当前环境里的文件、任务、实时转写和 stdio MCP 都会使用该服务器。`unset ASR_SERVER` 恢复本机处理。

```bash
asr-tool meeting.mp4 --server https://asr.example.com -o meeting.srt
export ASR_SERVER=https://asr.example.com
asr-tool task run meeting.mp4 --progress
asr-tool task list
asr-tool task result TASK_ID -f json -o meeting.json
unset ASR_SERVER
```

远程直转也会创建任务。断线后按原任务 ID 查询，避免重复提交。文件上传中断可重跑原命令续传。远程输入还支持带音视频扩展名的 HTTPS 对象地址，客户端先下载到临时目录，再上传给转写服务，结束后删除临时副本。签名链接放在命令参数里可能出现在进程列表中。

## 第一份稿件

三端都支持保存任务。以下命令在仓库根目录执行，Windows 见 [PowerShell 示例](platforms.md#windows-听写预览)。以下示例使用[源码构建](../04-testing/development.md)的 `asr-tool`。如果已打包 macOS 应用，也可以用 `build/releases/v3.10.0/asr-file` 执行相同的 `models` 和 `task` 子命令。把示例录音名换成自己的文件。

```bash
tools/dev build
export PATH="$(tools/dev path):$PATH"
mkdir -p build/user-data
asr-tool task run datasets/meeting.m4a --progress
```

记下返回的任务 ID，替换下面的 `TASK_ID`。JSON 保留段落和回听位置，SRT 用于视频字幕。重定向前请选用新的文件名。

```bash
asr-tool task result TASK_ID > build/user-data/meeting.asr.json
asr-tool task result TASK_ID -f txt > build/user-data/meeting.txt
asr-tool task result TASK_ID -f srt > build/user-data/meeting.srt
```

已经出稿但导出失败时，换到可写位置重新取稿。要取消运行中的任务，用 `asr-tool task cancel TASK_ID`。忘记 ID 时用 `asr-tool task list` 查看最近 20 次任务，最新的排在前面。

取消、异常退出或失败后运行 `asr-tool task resume TASK_ID --progress`（与 `retry` 相同）。程序核对原音，返回新的任务 ID。Qwen 文件任务复用同一任务已保存且校验通过的首轮识别窗口，JSON 的 `settings.resumed_windows` 记录复用数量。原音变更时拒绝重试，进度损坏或解码配置变化时从头识别。时间对齐、说话人分析及复核会重跑。Whisper 仍从头识别。

进度包含部分原稿，保存在本机私有任务目录。成功交付后自动移除。放弃恢复时可在没有任务执行时运行 `asr-tool task discard-progress TASK_ID`，清除这组重试共享的进度，保留原音和已交付的稿件。直接导出不保存进度。

### 任务失败后怎么做

| `error_code` | 处理方式 |
| --- | --- |
| `qwen_unavailable`、`model_unavailable` | MLX 用 `doctor transcription`，Transformers 用 `models plan portable`，Whisper 用 `doctor native`。补齐后恢复 |
| `ffmpeg_unavailable` | 检查启动进程是否能找到 `ffmpeg` 和 `ffprobe` |
| `result_storage_failed` | 检查任务目录权限和剩余空间。恢复后用新 ID 取稿 |
| `multiple_audio_tracks`、`unsupported_audio_timeline` | 另存需要的单条音轨为 WAV，提交新任务 |
| `incomplete_audio`、`invalid_result_or_source_changed` | 核实录音完整且没有被替换，文件有变化就新建任务 |

## 可选的中英混说离线原稿

直接传文件和 `task run` 共用模型选择。Windows 和 Linux 优先使用 Transformers，按窗口回听。Apple Silicon 省略模型和语言时，使用 Qwen3-ASR 1.7B 8-bit、60 秒分窗、中文提示和时间对齐，默认不分析说话人。

| 录音 | 选项 | 何时使用 |
| --- | --- | --- |
| 普通话、中文夹英语 | 省略，或 `--qwen -l zh` | 主要用中文交流，夹杂英文缩写或人名 |
| 英文为主 | `--qwen -l auto` | 大段英文或语言未知 |
| 英文长段中夹中文 | `--qwen -l zh-en` | 增加双语复核，原稿保留在 `primary_text` |
| Apple Silicon 中文多人会议 | `--qwen-meeting -l zh` | 需要匿名发言人和重叠提示 |

在 `task run` 中核对数字、金额、日期、单位、数量上下限、否定词和英文表达，追加 `--check-facts`。程序会用 Whisper 再听一遍，保留原稿，在分歧处提供回听提示。例如两份稿件分别写了“至少三十台”和“至多三十台”，核听时看 `number` 提示。若已有同一录音的两份 JSON，可直接[比较稿件](macOS.md#离线核听分歧)。

```bash
asr-tool task run datasets/meeting.m4a --qwen-meeting -l zh --check-facts --progress
```

会议编号只在本场有效。多人同时说话时，结合[桌面回听](macOS.md#文件转写版)核对说话人。其他识别方案见[短会议与独立分窗实验](../07-research/local-scripts.md)。

### 核对短句是谁说的

在 Apple Silicon 上可直接生成带核听提示的中文会议稿。加 `--review` 会额外运行 OpenMOSS 核对说话人、Whisper 核对事实，耗时随录音长度增加。只核对其中一项时，改用 `--check-speakers` 或 `--check-facts`。直接导出核听稿请使用 JSON。

```bash
asr-tool datasets/meeting.m4a --meeting --review -o build/user-data/review.json
asr-tool task run datasets/meeting.m4a --meeting --review --progress
```

两条命令任选一条。需要恢复进度时选第二条。读取结果时先检查 `warnings`。说话人分析、说话人核听或事实核听未完成时，分别报告 `speaker_analysis_unavailable`、`speaker_check_unavailable` 或 `fact_review_unavailable`，仍然保留原稿。核听成功时可查看 `speaker_check_model`、`fact_review` 及段内提示。候选人仅供回听。

对齐模型缺失或执行失败时，`alignment_unavailable` 表示按识别窗口回听，不能精确定位词语。重叠复核缺失时，`overlap_review_unavailable` 表示只使用已完成的声学分析。可用 `asr-tool doctor meeting native` 查缺件，补齐后重新运行。

有了中文 `--qwen-meeting` 生成的 JSON 和原录音，可以让 OpenMOSS 再听一遍。适合需要核对插话、问答的会议。它会单独写一份带提示的稿件，原稿、段号、时间和发言人都保留。按五分钟一窗处理，长会议需要额外推理时间。

```bash
asr-tool models download meeting
view="$(asr-tool models path | python3 -c 'import json,sys; print(json.load(sys.stdin)["view"])')"
"$view/qwen/venv/bin/python" "$view/qwen/asr/speaker_checks.py" \
  datasets/meeting.m4a build/user-data/meeting.asr.json -o build/user-data/checked.json
asr-tool mcp --read-only build/user-data/checked.json --audio datasets/meeting.m4a
```

MCP 的 `read_transcript` 和 [HTTP](http.md) 的 `GET /v1/transcripts/{document_id}` 返回 `speaker_check_paragraph_ids`。按段号查 `speaker_checks` 中的毫秒区间和候选人，短句建议用 `read_transcript_audio` 加 `include_context=true` 听前后文。引用时保留原稿的 `speaker`，有分歧的内容标为待核听。重叠段和缺少词时间的部分不猜人名。没有提示也可能有错归。

## 模型

用 [3.10.0 安装脚本](install.md#使用-3100-安装脚本)加 `--download-models` 可以提前下载模型和验证离线转写，也可以运行 `asr-tool setup --ask` 查看下载量后再决定。转写时先查本机缓存，缺文件就自动下载。桌面版、CLI、MCP 按同一份[登记表](../../src/domains/models/registry/models.json)校验文件大小和 SHA-256。离线前先下载所需功能，再检查模型和 Python 依赖。

```bash
asr-tool doctor
asr-tool doctor meeting native
asr-tool models download --dry-run meeting native
asr-tool models path
asr-tool models list
asr-tool models status
asr-tool models download transcription
asr-tool models verify transcription
ASR_OFFLINE=1 asr-tool models ensure transcription --offline
```

运行 `asr-tool doctor --json` 检查本机默认的文件转写配置。`ready` 表示选定权重、所需 MLX 运行时和 FFmpeg 工具就绪。缺件时退出码为 3，按 `actions` 排查。此命令不会执行推理。会议加事实核对请检查 `meeting native`。

`models plan meeting` 与 `models download --dry-run meeting` 只读检查共享缓存。查看 `missing`、`invalid` 和按磁盘汇总的 `missing_bytes`。缺失字节按最终权重计算，下载压缩包、临时文件和 Python 环境还需额外空间。`models repair meeting` 会复用校验通过的文件，补齐缺件并更新当前版本的链接。修复前可加 `--dry-run` 预览。

| 功能 | 传给 `models download` 的名称 |
| --- | --- |
| 文件原稿、中文会议 | `transcription`、`meeting` |
| Whisper 事实核对、英文段中文复核 | `native`、`stream` |
| 原生 Whisper、原生带说话人 | `native`、`native-meeting` |
| 默认听写、双语复核、纯英文复核、混说直出 | `dictation`、`bilingual`、`english`、`x-asr` |
| 原生 CLI 英文听写 | `native-english` |
| 英译中、中译英、双向字幕 | `opus-en-zh`、`opus-zh-en`、`translation` |

`models path` 列出缓存和程序资源的位置。`hub` 是 Hugging Face 缓存，优先级依次为 `HF_HUB_CACHE`、`HUGGINGFACE_HUB_CACHE`、`HF_HOME` 下的 hub 和默认缓存。`models` 存放其他来源的共享权重。`view` 是当前版本的运行脚本和模型链接。不同版本可以指向同一份权重。Finder 启动的应用通常读不到终端临时设置的环境变量。

### 排查下载失败

3.8.0 的文件任务会把模型准备失败的具体原因写进任务状态。运行 `asr-tool task status TASK_ID`，查看 `reason` 和 `hint`。直接转写时看终端错误输出。远程转写请在服务器上检查。

| `reason` | 怎么处理 |
| --- | --- |
| `offline_cache_miss` | 当前禁止下载。用 `asr-tool setup --offline` 检查本机缺什么，联网前先确认允许下载 |
| `model_download_failed` | 检查模型来源是否能访问。网络恢复后重试，已通过校验的文件会复用 |
| `insufficient_space` | 运行 `asr-tool doctor --json`，对照 `volumes` 中的剩余空间和缺失文件大小 |
| `model_cache_access_denied` | 运行 `asr-tool models path`，检查当前账号能否读写对应目录 |
| `model_verification_failed` | 用 `asr-tool models verify` 检查所选模型，按需运行 `models repair` |
| `model_runtime_unavailable` | 检查 uv 和 Python 环境，再运行 `asr-tool setup` |

解决后运行 `asr-tool task retry TASK_ID`。如果上次直接转写没有保存任务，重新执行原命令即可。

### 迁移旧版权重

新下载的 Hugging Face 权重直接写入 `hub`。旧版已经下载的文件也可以继续用。需要让其他 Hugging Face 客户端复用这些文件时，先预览，再执行迁移。

```bash
asr-tool models migrate --dry-run
asr-tool models migrate
```

默认扫描 `models` 中已登记的 Hugging Face 文件。也可以加上功能名，例如 `asr-tool models migrate transcription`。输出的 `files` 是快照文件数，`unique_bytes` 是按内容去重后的字节数，不能当作释放的磁盘空间。

迁移不联网。工具校验 SHA-256，在同一文件系统用硬链接建立固定版本的快照，并把原路径改为指向快照的符号链接。Windows 没有符号链接权限时保留硬链接。其他程序用登记表中的仓库名和 `revision` 即可离线读取。工具不会修改 Hub 的默认分支、其他来源的模型或 Whisper 自己的缓存。

跨盘、文件损坏或目标冲突时保留原文件，在 `errors` 中报告原因并返回退出码 3。解决后可重新执行。迁移后清理 Hub 快照也会影响依赖它的旧版本。

`ASR_OFFLINE=1` 或 `HF_HUB_OFFLINE=1` 会禁止模型下载，缺少文件时给出错误。离线使用前请提前准备 MCP 依赖。听写只用内置规则时，将[外部模型纠错](macOS.md#文字纠错)设为 `off`。`asr-tool models clean --dry-run` 可以查看项目管理的共享文件。

## Agent 访问

[Codex 和 Claude Code 注册步骤](agents.md) · [HTTP API](http.md) · [内存与后台进程](agents.md#模型什么时候占用内存)

把下面命令配置成 MCP 客户端的 stdio 服务。第一种只读已保存的稿件和原音。第二种还允许提交所列录音的转写任务。

```bash
asr-tool mcp --read-only build/user-data/meeting.asr.json --audio datasets/meeting.m4a
```

```bash
asr-tool mcp --audio datasets/meeting.m4a
```

可以让 Agent「查找提到项目预算的段落，列出时间、发言人和原话」。`read_transcript` 和 `read_file_task` 接受 `query`。在桌面打开同一份 JSON，按 ⇧⌘G 粘贴定位码即可回听。参见[授权和原音匹配](macOS.md#共用本机文件版)及 [MCP 参数](../03-design/01-runtime-contracts.md#mcp-读取稿件)。

## 原生文件转写

直接传文件会在原音旁生成同名 TXT，重名时追加序号，不保存任务。指定 `-o` 时按扩展名选择格式，目标已存在会报错。Qwen 的 JSON 用 `paragraphs` 保存毫秒区间。在 Apple Silicon 上需要原生 `segments` 或默认说话人分析时，使用 `--whisper`。

传入非空术语 `-p`、自定义模型目录 `-m`（仅直接转写）或其他 Whisper 支持的语言如 `-l ja` 时自动选择 Whisper。显式 Qwen 与这些选项冲突时会报错。Whisper 默认自动识别语言并分析说话人，`--no-speakers` 可关闭分析。Windows 和 Linux 的 Qwen 模型由[可用内存和显存](platforms.md#模型和硬件加速)决定。

```bash
mkdir -p build/user-data
asr-tool datasets/meeting.m4a -p "毛利率、EBITDA" -o build/user-data/native.json
asr-tool datasets/video.mp4 --whisper-device auto --no-speakers -o build/user-data/video.vtt
```

### 查看设备和固定推理后端

```bash
asr-tool hardware
asr-tool hardware --host-only
asr-tool datasets/meeting.m4a --whisper-device cpu --no-speakers -o build/user-data/cpu.json
```

`hardware --host-only` 只查逻辑 CPU 数量、内存和内存压力，跳过推理设备初始化，`devices` 为空。Qwen 选型用这个方式读取主机资源，CUDA 显存另行查询。

`hardware` 返回 JSON，列出 whisper.cpp 能初始化的 CPU、Metal 和 CUDA 设备及内存快照。它会短暂初始化后端，无需音频、权重或网络。设备的 `ready` 只表示后端初始化成功。macOS 的 `available_bytes` 按空闲页和非活跃页估算，Metal 的 `free_bytes` 是当前进程的建议工作集余量，与主存共享。Linux 读取主机的 MemAvailable，容器内还会按 cgroup v2 根目录的剩余内存和 CPU 配额限制预算。Windows 读取可用物理内存。无法测量的值为 `null`，不支持的压力等级为 `unknown`。

`mixed_dictation_calibrated` 表示本机是否匹配[桌面混说听写的实测配置](../07-research/experiments/30-hardware.md)。这个字段不影响文件转写的设备选择。

`--whisper-device` 只用于直接转写文件。指定该选项会使用 Whisper，原有的 Qwen 默认选择不变。

| 参数 | 行为 |
| --- | --- |
| `auto` | 自动选择可用加速器，已知设备余量小于权重文件时跳过。同类 GPU 优先选余量较大的设备。没有合适的 GPU 或加速器返回加载失败时尝试 CPU |
| `cpu` | 禁用 Whisper 的 GPU 解码 |
| `metal`、`cuda` | 指定加速后端。探测失败或模型加载失败时返回错误，程序不主动改用 CPU |

单独启用 Core ML 的实验构建只接受 `auto`。JSON 的 `decoding_settings` 给出引擎、初始后端、最终选择和选择原因，GPU 另有 `gpu_index`。这些字段记录调度决定。需要核实底层初始化时，可用[设备对照实验](../04-testing/benchmark/quickstart.md#同一模型对比设备)检查运行日志。

## 实时转写

使用默认麦克风，按 Ctrl-C 结束。下面两条命令任选一条。原生模式先输出预览，再用 Whisper 复核。Mac 上的 X-ASR 直接输出中英混说原稿。

```bash
asr-tool --live -p "项目名、型号" -o build/user-data/live.jsonl
asr-tool --live --x-asr -o build/user-data/mixed.jsonl
```

给 `--live --x-asr` 加 `--sentence-endpoints` 可试用句末标点断句。`run_start.sentence_endpoints` 记录开关状态。连续说话时部分句子能更早定稿，也会增加分行。[原速对照](../07-research/experiments/29-runtime.md)

纯英文可以在原生模式加 `-l en`。`run_start.stream_model` 记录实际模型。X-ASR 与 `-p`、`-m` 和指定语言互斥。读取 JSONL 时按段落编号取 `final`，遇到 `join_previous: true` 时与上一段直接连接。[实时事件格式](../03-design/01-runtime-contracts.md)

## 实验性实时翻译

仓库提供本地翻译管道，用于评估实时字幕。默认从共享缓存准备所需方向的 OPUS 模型。请准备
Python 3.12、PyTorch 2.6.0、Transformers 4.49.0 和 SentencePiece 0.2.0。
建议先执行 `asr-tool models download translation`，避免在正在采音时等待下载。可传 `--model-dir` 指定自备的本地 Marian 目录。

```bash
asr-tool --live | python src/live_translation.py \
  --direction en-zh
```

同一场会议轮流说普通话和英语时，可以试用双向模式。显式指定目录时，将两个已准备好的模型分别放在同一目录下的 `en-zh/` 和 `zh-en/`。两个本地进程同时加载，内存需求较高。

```bash
asr-tool --live --x-asr | python src/live_translation.py \
  --direction both
```

默认每个翻译方向使用 4 个 PyTorch 计算线程。Mac 还要同时运行其他应用时，可以在 Python 命令末尾加 `--cpu-threads 2`。单向和双向都支持，仅影响翻译进程。在 M2 Pro 的[同稿对照](../07-research/experiments/01-delivery.md#opus-cpu-threads-2026-12-21)中，双线程减少了累计 CPU 时间，但密集输入时少交付了 6 句。优先保证积压时的交付量请保留默认值。

双向模式按每次发言的识别文字选择方向。只有汉字和只有拉丁字母的发言分别送往中译英和英译中模型，数字、标点不参与选择。句内混说或只有数字时，默认保留原文并提示 `translation_direction_uncertain`。若确认混说以中文为主，可加 `--mixed-source zh`，以英语为主则用 `--mixed-source en`。这个选项只作用于同时含有汉字和拉丁字母的句子。它无法纠正识别阶段已经发生的误译，仍可能漏掉外文、改坏术语或数字。[本机对照和限制](../04-testing/records/03-2026-12-20.md#2026-12-20-可选双向翻译与连续交付)

按 Ctrl-C 停止采音，等待剩余译文输出。Agent 需要完整双语稿时，在翻译命令末尾加 `--require-final-translations`。出现缺译时检查 `run_end.untranslated_finals`，用其中的时间回听对应原文。[翻译事件与错误处理](../03-design/01-runtime-contracts.md#实时翻译事件)
