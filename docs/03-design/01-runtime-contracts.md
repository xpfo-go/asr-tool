# 入口与数据契约

以下描述当前接口。适用范围和待定行为见 [用户场景与产品边界](../01-requirements/01-product-scope.md)。

## CLI 与转写 Skill

`models path` 的 `resources` 指向实际加载的 modelctl 所在目录，`view` 指向共享模型视图。评测通过前者确认运行时资源身份。转写结果中 `requested_backend` 表示请求，`selected_backend` 表示执行选择。Transformers 另记录模型设备、精度、版本和实际生成次数。缓存复用或静音窗口没有生成调用时，不据此推断 GPU 执行过解码。

| 入口 | 调用与结果 | 兼容边界 |
| --- | --- | --- |
| `asr-tool <文件>` | 文件路径是必填输入。支持 `-o`、`-f`、`-p`、`-l`、`-m` 和 `--no-speakers`。默认在原文件旁输出文本，重名时追加序号 | 显式 `-f` 优先于输出扩展名。原文件路径与指向原文件的路径返回 1，其他已占用的 `-o` 路径返回 4。退出码 `0/1/2/3/4` 对应成功、参数或输入、FFmpeg、模型、转写或输出错误 |
| macOS 文件取消 | 文件任务可用 `Ctrl-C` 或向 CLI 发送 `SIGTERM` 取消。取消返回 130，可对同一原音重试 | FFmpeg 转码被取消时回收子进程并清理暂存。ASR 支持协作中止，VAD 和说话人分析在阶段返回时检查取消。最终成稿发布前再次检查取消 |
| 文件 JSON | Qwen 使用 `paragraphs` 的 `start_ms` 和 `end_ms`。Whisper 的 `segments` 提供 `start`、`end`、`text` 和说话人等字段，时间单位为秒。根字段 `duration` 给出输入总时长，`speakers_available` 表示有无可用的说话人分析 | `speaker: null` 与 `overlap` 保留未知和重叠证据。`confidence` 为数值或 `null`，缺失置信度的段落标记 `needs_review` 并带 `confidence_unavailable` 原因。可能有近似时间、纠错前后文本与诊断 |
| 文件 JSON 的 `decoding_reviews` | 记录窗口候选及是否采纳 | `original_score` 和 `candidate_score` 为数值或 `null`。比较分数增益时双方评分均须存在。解码器返回无效 UTF-8 时，对应的诊断文本字段为空字符串 |
| 文件 JSON 的 `paragraphs` | 每段包含稿件内的 `id`、`start_ms`、`end_ms`、`speaker`、`overlap`、`timing` 和 `text`。同一份结果的 CLI 文本与桌面使用这些段落 | ID 从 0 开始，作用域为本次稿件。区间对应输入音轨的毫秒轴，结束点排除在外。`estimated` 表示解码定位，`approximate` 表示段内至少一处依赖补齐或插值 |
| 文件 JSON 的 `source.sha256` | macOS CLI 对输入文件字节计算 SHA-256，转写结束时复核后写入。桌面读取同一字段并在回听前再次核对 | 素材由调用方提供。JSON 仅包含小写十六进制指纹。转写中发现素材变化时返回 4，无稿件发布。旧 JSON 和其他平台的该字段可能缺失 |
| 桌面 `.asr.json` | 保留最终 `paragraphs`、`duration`、`speakers_available`、`source.sha256`，另有 `source.file_name` 和 `correction_fallback` | 文件名只存 basename，用于在稿件旁寻找原音。桌面和 Agent 均可按相同段落区间回听。内部诊断使用 CLI JSON |
| `asr-tool --live` | macOS 默认麦克风，`Ctrl-C` 停止，JSONL 可通过 `-o` 逐行写入新文件，路径已占用时返回 4。运行状态有 `run_start` 和 `run_end`。`run_end.utterance_count` 为本轮发言最大编号，从 1 连续递增，包含空定稿，无发言为 0 | 同一 utterance 的 provisional、revision、final 使用同一 `utterance_id`，`revision` 递增。消费者以 final 为最终版本。停止采音后复核预算为 1 秒，到期的段落以原稿和 `review_deadline` 定稿，并请求正在运行的解码取消。`run_end.status` 为 `completed` 或 `failed`，失败时 `error` 为 `capture_failed`、`transcription_failed` 或 `review_failed`，多个失败报告首先发生的类型。麦克风启动失败也报告 `capture_failed`。结束事件之后仍需等待复核线程释放资源，输出写入或关闭失败还需检查进程退出码 |
| `asr-tool --live --x-asr` | macOS 可选连续中英原稿，`run_start.stream_model` 为 `x-asr-480ms-zh-en-punct-int8-2026-06-05`。正常定稿为 `streaming_final`，`reviewed: false`。保留 `join_previous` 和逐段时间 | 仅自动语言，不接受术语提示和 Whisper 模型目录。与桌面共用 [X-ASR 权重校验](../../src/domains/models/x_asr_model.hpp)，缺失或不匹配时退出 3，不采音、不创建输出。原有默认模式不变 |
| 实时翻译管道 | 有总数时，按去重后的有效定稿编号核对覆盖范围。`missing_final_ranges` 为缺失定稿编号的闭区间列表，`highest_observed_id` 仅在收到的编号超过总数时给出。已有非空预览但缺少定稿的发言另列 `unfinished_utterances` | 原文不完整时退出 1，上游失败优先，其次为 `source_incomplete`，最后才是严格模式的 `translation_incomplete`。总数可省略，提供时须为无符号 64 位整数。缺少总数只能检查收到的预览。[回归](../04-testing/records/01-2026-12-21.md#2026-12-21-实时翻译原文缺段) |
| 转写 Skill | 将用户提供的本地路径、语言和格式映射到 CLI，长文以文件交付 | 沿用 CLI 行为。麦克风实时采集通过 `--live` 进入 |

[CLI 实现](../../src/apps/cli/main.cpp) · [输出编码](../../src/domains/transcripts/output.cpp) · [CLI 需求](../01-requirements/03-cli.md) · [转写 Skill](../../SKILL.md)

### macOS 文件任务

```bash
asr-tool task run meeting.wav
asr-tool task run recording.m4a --qwen -l zh --progress
asr-tool task run recording.m4a --qwen -l zh-en --progress
asr-tool task run recording.m4a --qwen -l zh --check-facts --progress
asr-tool task run meeting.m4a --qwen-meeting -l zh --progress
asr-tool task status TASK_ID
asr-tool task cancel TASK_ID
asr-tool task result TASK_ID > meeting.json
asr-tool task result TASK_ID -f srt > meeting.srt
asr-tool task retry TASK_ID --progress
```

调用方须检查进程退出码。标准输出写入失败时，命令返回非零，重定向文件可能只有开头。首条排队快照写入失败时取消该次任务。任务已完成后，`task result` 写出失败不会改变已保存的结果，修复输出位置后可用相同 ID 再取。请在输出成功后才发布文件，避免直接用 shell 重定向覆盖已有稿件。桌面从管道读取完整 JSON，并在子进程成功退出且解析通过后才显示与保存。

识别进程成功退出但临时稿无法写入，或任务库无法提交完整稿件时，控制器发布 `failed` 终态并使用 `error_code=result_storage_failed`。这表示原音可能已经识别完成，但任务库没有可取的稿件。桌面必须提示“稿件未保存”，保留任务 ID，并引导用户检查空间和写入权限后执行 `task retry ID`。该重试生成新 ID，Qwen 首轮识别可从已保存的窗口恢复。若任务已经是 `succeeded`，只有 `task result` 的输出位置失败，调用方使用原 ID 再取，不执行重试。失败状态本身也可能因存储完全不可用而无法写入，此时只能在恢复存储后查询并按实际状态处理。

`run` 和 `retry` 在前台等待，stdout 第一行是带 `id` 的任务快照，结束时再输出最终状态。可在另一终端或进程用 ID 查询、取消和取稿。`run` 和 `retry` 均可附加 `--progress`，在首尾快照之间输出采样到的运行进度。重试不接受新的识别选项，沿用原任务的识别参数。`task resume` 是 `retry` 的别名。Qwen 在私有任务目录按重试链保存已完成窗口。恢复时校验录音、模型、解码器、选项、连续采样区间和 PCM 指纹。校验失败时重新识别，原文件变更时拒绝重试。成功提交后清理进度。关闭任务后可用 `task discard-progress ID` 单独清除进度。所有重试快照都带 `previous_id`。不传 `--progress` 时仍只输出首尾状态。

运行中的状态可附带 `progress`。`phase` 为 `preparing` 时，正在转换音频、检测语音或初始化模型，`completed` 和 `total` 固定为 0 和 1，桌面只显示阶段名称。说话人分析适配器提供块计数时，`phase` 为 `analyzing_speakers`，两字段分别是已处理块数和分析总块数。原生识别在 `transcribing` 或 `reviewing` 阶段按窗口计数。准备阶段和各阶段的计数按实际观察更新。终态只用 `state` 表示结果。

Windows 和 Linux 按[可用内存和显存](../05-usage/platforms.md#模型和硬件加速)选择 Qwen，资源不足时默认使用 Whisper。显式传 `--qwen` 时，缺少可用的模型或运行环境会返回 `qwen_unavailable`。任务保存所选引擎，重试时重新检查设备和模型，配置变化时重新识别。Transformers 的段落时间以识别窗口为单位。

Apple Silicon 下，直接导出和新建任务共用[模型选择](../../src/domains/transcription/file_options.hpp)。MCP 和 HTTP 未指定模式时将选择交给任务入口。普通文件默认用 Qwen 中文原稿，非空术语、其他语种或自定义 Whisper 模型目录走原生识别。`--whisper` 显式选择原生识别，`--no-speakers` 可关闭其说话人分析。直接导出使用内存任务库，JSON 保留模型输出，TXT 和字幕按段落导出。普通 Whisper 任务默认自动识别。Qwen 文件任务省略语言时默认 `zh`，英文为主或未知语言应显式传 `-l auto`。已知录音语言时也可用 `-l en` 或 `-l zh`。转写诊断写入 stderr。已取消任务退出 130。成功任务可重复取稿，重试会校验原音指纹、沿用选项并产生新 ID。控制器退出后遗留的 `queued` 任务也可显式重试，取得执行锁且原音指纹匹配后，旧任务转为 `cancelled` 并创建关联的新尝试。创建失败时旧任务仍可重试。

Apple Silicon 的 `--qwen` 使用[共享缓存](../05-usage/cli.md#模型)，首次使用按需准备模型。支持 `auto`、`zh`、`en`，关闭说话人，不接受非空提示。重试保留引擎和语言，使用运行时的本地配置。工作进程由 macOS 拒绝网络访问。缺少主模型或必要运行时时返回 `qwen_unavailable`，不自动换引擎。对齐不可用时仍按识别窗口交付原稿，`warnings` 含 `alignment_unavailable`。此模式下 `transcribing` 按已完成及总采样点数计，`reviewing` 按定位窗口数计。原稿 `text`、`windows`、`model`、`settings` 与可选 `playback` 一起保存到任务结果和桌面 JSON。无纠错时可省略 `correction_fallback`。字幕按 `paragraphs` 的近似区间输出。未知归属为 `null`，`overlap: false` 不能证明没有重叠。

文件回听索引的 `playback.windows[].status` 可为 `partial`。此时 `tokens` 只含可定位的前缀，最后一个越过窗口边界的词另存于 `untimed_suffix`，没有时间戳。正文和最后一段仍保留该词。分句只用有效词首，会议模式下该窗口的说话人归属保留未知。调用方按当前任务的 `paragraphs` 定位和回听，重新转写后段落编号可能变化。

试用的 `--qwen-meeting` 与 `--qwen`、`--no-speakers` 互斥，语言和提示限制同上。重试保留会议模式。缺少声学分析资源时交付原稿并标记 `speaker_analysis_unavailable`。只有重叠复核资源不可用时保留声学标签，标记 `overlap_review_unavailable`。中文会议可附加 `--check-speakers`，只在整场核听完成后发布 `speaker_check_model` 和段内 `speaker_checks`，失败时标记 `speaker_check_unavailable`。`--meeting --review` 同时请求说话人和事实核听。在对齐后增加 `analyzing_speakers` 阶段，复用禁网环境，将同一份 16 kHz 单声道 PCM 通过管道交给本机分析进程。任务 JSON 保留 `text` 和 `windows`，成功时增加 `speaker_model`、`speaker_turns`（秒），按 `paragraphs`（毫秒）导出和回听。按词估计归属，证据不足的词和未对齐的窗口不猜编号。运行中无法取得任何可靠归属时保留原稿，`speakers_available=false`，`warnings` 含 `speaker_analysis_unavailable`。取消仍终止任务，不发布半成品。

3.0.0 文件版中，固定分窗可按位置读取的 PCM 文件与解码后的单轨 AAC、ALAC 在识别时已可进行 CPU 首轮分析和全场声纹复核。两个读取方共用一份 PCM，单次定位与读取在同一把锁内完成。后台只处理 NumPy 采样，MLX 留在主线程。其余输入及无法创建后台线程时沿用顺序执行。`analyzing_speakers` 仍在词时间对齐之后对外发布，已完成的计算可能导致进度跳跃。重叠核听提示仍需等待段落生成。普通文件、双语复核和实时路径不启动说话人后台任务。

本机 ERes2Net 首轮只得到一个声纹分组时，在同一阶段抽查最多 12 对相邻的 10 秒窗口。两个窗口都支持同一处重叠或换人，才按两组重算一次全场归属。必须在该处复现局部证据，并为双方各找到至少两段有足够声纹支持的独立发言。证据不足或复核失败时沿用原分组。此检查不重新识别文字，不改变返回字段。WeSpeaker 回退、普通文件和实时路径不执行此检查。

若原生分析最终得到多个编号，其中至少一个编号不足两次各 1.5 秒的独立发言，新版会议适配器再做一次全场复核。仅处理 40 至 4,096 个短窗，超出范围、复核仅得一人、模型不可用或复核失败时沿用原结果。`analyzing_speakers` 按 0 到 100 报告，50 后可能进入短窗复核。声纹向量只经过本机管道和进程内存。

采纳复核时，CLI 任务 JSON 的 `speaker_review` 为 `spectral_1500ms`，`speaker_turns` 存复核后的单路发言区间，`initial_speaker_turns` 存首轮可重叠区间。两轮编号分别生成，不能直接对号。Agent 引用请使用最终 `paragraphs` 的编号、文字、时间和 `overlap`，重叠证据沿用首轮。不要根据单路区间推断不存在重叠。未采纳时不增加这两个诊断字段。

安装版使用当前 macOS 用户的私有任务库。项目内的开发程序使用 `build/user-data/tasks/`。测试可用 `ASR_TASK_DIRECTORY` 指定已有私有目录或一个尚未创建的绝对路径。当前一次执行一个文件任务，同时启动的第二个任务会提示忙碌。桌面、CLI 和 MCP 使用同一任务库。HTTP 服务持续监听，文件推理进程随任务结束而退出。[实现](../../src/apps/cli/file_task_command.cpp)

Qwen 文件任务预检 MP4 容器族的单条 AAC 或 ALAC 音轨。FFmpeg 以 `-xerror` 写出单声道 16 kHz PCM16，目标是创建后即解除目录关联的本机临时文件。固定窗识别、对齐与复核按采样位置重读。仅这一临时文件约需 110 MiB/小时，其他阶段另计。解码失败、样本不完整或与已声明音轨长度不符时返回 `incomplete_audio`，不发布稿件。AAC 允许一个 1024 采样尾帧，长度比较另留 1 毫秒舍入余量。保留原音指纹校验。

Qwen 文件任务在加载模型前，对 Python `wave` 能解析的 WAV 检查数据块声明的最后一个完整采样帧。即使稍后会重采样或合并声道，也先检查原声道的末帧。数据为空、越过 RIFF 边界或末帧读不全时返回 `incomplete_audio`，不发布稿件。未写完长度的流式 WAV 请先完整导出。若文件头已改写为缩短后的长度，或使用了无法由 `wave` 解析的编码，这项检查不能判断缺尾。

Qwen 文件任务按探测到的容器判断完整性。对 Apple CAF，在模型加载前逐块跳过元数据，验证 `data` 块中四字节编辑计数之后仍有音频，声明的末尾不能超过文件末尾。块长度为 -1 时仅检查有无数据。对原生 FLAC，若探测到音轨声明时长，在转写前对照 16 kHz 解码采样数，容许一个输出采样和探测器微秒级舍入误差。检查失败返回 `incomplete_audio`，不发布稿件。没有声明长度、头部已改写或等长内容损坏时不能靠这些检查判定完整性。

Qwen 对首包跳过采样可核实的 MP3 另查缺尾。已解码时长若比声明时长短，差值超过首部跳过量、12 位尾部填充字段的最大值和 1 毫秒之和，返回 `incomplete_audio`。缺少这些元数据时，无法以此推断完整性。原生 Whisper 的 FFmpeg 解码也开启 `-xerror`，未加 MP3 时长比对。正常退出且未报告错误的截断仍可能漏检。

原生文件任务的中间 WAV 与待发布稿件归入同一个私有暂存目录。控制器收到取消后等待工作进程退出，并在超时后结束其进程组并清理暂存目录。控制器异常退出时，下一次 `run` 或 `retry` 在取得执行锁后清理已登记的暂存目录。

`task result` 默认输出原始 JSON，可用 `-f srt` 或 `-f vtt` 输出字幕。字幕沿用已发布稿件的识别片段、时间与归属。仅有段落的旧稿使用段落时段。读取已完成任务无需加载模型或访问原录音。旧任务的 JSON 含无效 UTF-8 时，JSON 读取会报错并提示重试任务。字幕导出仍可读取有效的片段。

### 远程转写

配置 `--server` 或 `ASR_SERVER` 后，[CLI](../../src/apps/mcp/remote_cli.py)和 [stdio MCP](../../src/apps/mcp/remote_proxy.py)共用[上传客户端](../../src/adapters/remote/client.py)。MCP 先核对本机授权，回听时校验本机录音的 SHA-256。桌面文件任务只在用户确认后向子进程传递远程参数。

[服务入口](../../src/apps/mcp/hosting.py)默认使用独立的共享目录。启用鉴权后按令牌隔离文件和任务，不能读取共享目录里的任务。每份录音对应一个原生任务库，外部任务 ID 映射到库内 ID。新任务排队等待同一个推理位置，重试沿用原生任务的参数和可恢复进度。模型准备失败时，任务保留原有 `error_code`，另用 `reason` 和 `hint` 返回[原因和排查建议](../05-usage/cli.md#排查下载失败)。服务端不把推理日志转发给客户端。文件上传与实时流的参数、限额、过期清理见 [HTTP 契约](../05-usage/http.md)。

### MCP 读取稿件

macOS CLI 用 `asr-tool mcp` 启动 stdio，用 `asr-tool serve` 启动 [HTTP 和 MCP](../05-usage/http.md)。[授权参数](../05-usage/agents.md#只读查稿和多文件授权)决定可见的录音、稿件和任务。下文展示直接运行 Python 入口时的配置。

以下示例将 MCP 客户端的工作目录设为仓库根目录，`command` 设为 `uv`，`args` 使用下面的数组。若客户端无法指定工作目录，请将相对路径展开为当前仓库内的完整路径。

```json
["run", "--script", "src/agent.py", "build/user-data/meeting.asr.json"]
```

启动参数可传一个或多个授权稿件，支持含 `paragraphs` 的 CLI JSON 与桌面 `.asr.json`。服务在启动时载入这些稿件的只读快照，更新文件后重启服务。首次运行由 `uv` 准备 Python 3.11 或更高版本和 MCP SDK，依赖缓存后可在参数开头加入 `--offline`。

1. 调用 `list_transcripts`，从返回的文件名、时长和段落数选取 `document_id`。该 ID 是稿件文件字节的 SHA-256。
2. 调用 `read_transcript`，传入 `document_id`。每次最多读取 20 段，继续时把 `next_paragraph` 作为 `start`。也可用已知段落 ID 直接开始读取。
3. 引用带上稿件 ID、段落 ID、毫秒范围和原音 SHA-256。调用方有权读取原音时，按下节校验并截取。原音指纹缺失或区间长度为零时，引用只定位文字。

未配置文件任务时，stdio 服务的授权范围是启动时列出的稿件快照。 [实现](../../src/agent.py)

### 末词未定位

源码版 `read_file_task` 和 `read_transcript` 在有匹配时返回全稿的 `partial_timing_paragraph_ids`，翻页和关键词查询不改变列表。若返回 `[7]`，可传 `start=7` 查看原文，用对应取音工具传 `paragraph_id=7`、`include_context=true` 和获授权的录音编号，收听该段及前后各最多 1.5 秒。在桌面点“末词未定位 · 听上下文”效果相同。上下文用于核听，邻段声音不能据此归给当前发言人。

只在回听索引可用、窗口数量一致、`partial` 条目的编号吻合、窗口终点与段落终点在稿件毫秒轴上相同、正文末尾与 `untimed_suffix` 的字母或数字吻合时提示。沿用稿件和视频原有时间轴，未给末词补造时间戳。没有提示也可能是索引缺失或格式不适用，不能证明每个词都有可靠定位。该提示不表示文字出错，不写入原稿或字幕。

### 桌面与 Agent 定位同一段

向用户引用时，同时给出可复制的定位码 `<document_id>#<paragraph.id>`。取 `read_transcript` 或 `read_file_task` 返回的完整 64 位小写十六进制稿件 ID，加一个 `#` 及从 0 开始的十进制段落 ID，不加尖括号或前导零。两段连读时给出两个定位码。时间范围、原音指纹和说话人不确定性仍随引用说明。定位码本身不含路径，也不授权打开稿件或音频。

用户在已打开的稿件窗口按 ⇧⌘G 定位正文，再点时间戳核听。反向操作时，选中单段内的正文按 ⇧⌘C 复制定位码。Agent 应先核对获准的 `document_id`，再用段落编号作为 `start`，核对第一条返回的 `id` 后按需取音。缺少原音指纹或区间为零时只定位文字。

稿件 ID 对应打开或成功导出时的 JSON 字节。任务结果与桌面保存稿可能因校对、重命名或重新编码产生不同 ID。出现分歧时请使用双方获准的同一份 JSON 重新引用。禁止仅凭同名、原音相同、段落编号或相同秒数推定两份稿件可互换。

### 已保存稿件的只读回听

```json
["run", "--offline", "--script", "src/agent.py", "build/user-data/review.json", "--audio", "datasets/meeting.wav"]
```

只读模式无需 `--asr`。指定 `--audio` 后，通过 `list_recordings` 取 `recording_id`，通过 `list_transcripts` 和 `read_transcript` 取稿件与段落 ID。调用 `read_transcript_audio(document_id, recording_id, paragraph_id)` 听整段。可选 `fact_index` 从 0 起，只用于该段有 `clip` 的提示。或用 `include_context=true` 前后各扩至多 1.5 秒，两项不能合用。工具使用本次启动时的稿件快照，按明确授权的录音 ID 校验文件指纹，不根据稿件文件名推断访问权限。提取依赖本机 FFmpeg 和 FFprobe。只有稿件且未授权音频时，服务仍只提供两个读稿工具。

**同名或改名录音。** [3.0.0 MCP](../05-usage/macOS.md#同名录音匹配) 的 `list_recordings` 可传 `{"include_sha256":true}`。默认只列 `recording_id` 和 `name`。开启后按授权顺序遍历原文件，每次重新计算 `sha256`，文件不可读或授权路径已失效时该项标 `fingerprint_unavailable: true`。单项失败不影响其他录音，不显示目录路径。

把 `read_transcript` 或 `read_file_task` 返回的 `source.sha256` 与录音的 `sha256` 完整比对。匹配后传该项的 `recording_id` 取音。复制件可能有相同指纹，转码后的文件通常不匹配。没有匹配项时保留文字引用，重新授权原文件后再取音。不要用稿件的 `document_id` 代替录音指纹。列表仅反映读取时的内容，回听仍独立校验。未授权的移动目标不会被自动查找。

任务和已保存稿件的回听共享本次 stdio 会话的一段内存。首次请求会在段落或事实片段前后各多解码至多 15 秒，总共最多保留 60 秒的 16 kHz 单声道 PCM16（1,920,000 字节）。超过 60 秒的请求单独处理，不缓存结果。缓存不落盘，结束进程即释放。跨范围或跨文件时重新解码。每次仍验证授权录音、段落区间、片段参数及取音前后的原文件 SHA-256。返回值只含本次请求的精确区间，不会附带预读部分。首次回听长压缩录音尾部仍需从头解码。[回归与耗时](../04-testing/records/03-2026-12-20.md#2026-12-20-agent-连续回听相邻段落)

两份已保存稿件的本地对照保留第一份原文、原有提示及顺序。新增提示的 `compared_document_id` 是第二份 JSON 字节的 SHA-256。该 ID 本身不授予读稿权限。`fact_review.count` 是全部提示数，`added` 为本次新增数，`compared_document_id` 是本次对照稿 ID。已有的 `model` 仍表示先前的核对来源，首次只比较两份已保存稿件时记为 `saved_transcript`。新提示来自另一个稿件，不能推断为独立模型的一致判断。

### 按关键词核听

源码版 `read_file_task` 每次取页或检索仍检查任务授权并从任务库读取结果。仅当本次 JSON 的 SHA-256 与上次成功解析的稿件相同，才复用已解析的段落和提示。会话内只保留一份这样的任务索引，不另存到磁盘。授权、取稿或解析失败时返回错误。分页时应核对每页的 `document_id`，发生变化时按新稿重新定位。已保存稿件的 `read_transcript` 仍使用启动时的快照。

在已授权稿件上调用 `read_transcript(document_id, query="项目预算")`，或对已完成的任务调用 `read_file_task(task_id, query="needn't")`。省略 `query` 时仍按原顺序读稿。检索只看各段的 `text`。前者读取所保存的正文，可能经过校对，后者读取任务原稿。分歧候选、说话人提示和其他元数据不参与匹配。

- 按子串匹配，统一 Unicode NFKC、大小写、连续空白及英文右单引号。保留标点，不执行正则表达式。空白查询报错，查无结果返回空段落列表。识别错误或切段可能导致漏检。
- 3.0.0 将非数字汉字和英文字母（折叠后的 a 至 z）之间的空白视为可选。`被 ASML 认可` 可命中 `被ASML认可`，返回的正文和定位码保持原样。英文词之间、数字或符号旁的空格仍有意义，例如 `NewYork` 不匹配 `New York`，`三B` 不匹配 `三 B`。只做子串检索，不能据此确认是完整术语。
- `paragraphs` 每页最多 20 个命中起始段，每段只列一次。`start` 是从哪里开始找的原始段落 ID。保持相同查询，将 `next_paragraph` 作为下一次的 `start`，为空即结束。事实和重叠编号仍覆盖全稿。
- 时间首尾相接、两段都有时长且已知说话人没有冲突时，检索也检查相邻两段字母或汉字组成的短语。两个英文字母之间按空格连接，边界有数字时不拼接。若命中跨段，`continuations` 另列后段，后段 ID 减一即起始段 ID。两段的原文、说话人和时间分别保留。任何提示或跨段命中都不能证明同一人说了整句话。
- 对已授权原音的任务，使用返回的每个段落 ID 调用 `read_file_task_audio`。需要更多上下文时可去掉 `query`，传入起始段 ID 读后续原稿。

### MCP 文件任务

**选择识别语言。** 已知为普通话或中文为主的混说，Qwen 任务使用 `language="zh"`。英文为主或无法确定语言时使用 `auto`。英文长段中夹有中文且需要额外复核时，不区分说话人的原稿模式可用 `zh-en`。不要从提问语言推断录音语言。桌面文件试用版的“中文与混说”对应 `zh`。源码 CLI 和 MCP 的 Qwen 文件任务省略语言时也默认 `zh`，需要自动识别时显式传 `auto`。该默认来自 2026-12-21 的语言提示消融，旧稿件仍按自身 `decoding_settings` 解释。

源码 MCP 在 `read_file_task` 和 `read_transcript` 的每页结果中可返回 `qwen_language_mode`。只对已知 MLX Qwen3-ASR 稿件将 `decoding_settings.language` 中的 `Chinese`、`English`、`auto`、`zh-en` 分别映射到 `zh`、`en`、`auto`、`zh-en`。该字段仅描述解码设置，不能用来认定实际发言语言、复核是否执行或转写是否准确。旧服务和无法识别设置的稿件可省略此字段。没有该字段时不得假设为 `auto`。页内引用仍以原始 JSON 指纹为准。

配置了[可选重叠提示](../05-usage/cli.md#可选的中英混说离线原稿)的中文会议任务可能在 `overlap: true` 且 `speaker: null` 的段落给出 `speaker_hint`。该字段只供定位核听。引用时保留未归属，禁止把候选编号当作正式发言人。对已授权的文件任务，用 `read_file_task_audio` 回听。需要上下文时传入 `include_context: true`。原生任务 JSON 的 `overlap_review` 记录模型、候选数、提示数及解析失败数。复核整体不可用时保留原稿，并在 `warnings` 中添加 `overlap_review_unavailable`。

可选的 `--check-facts` 对应 `submit_file_task` 的 `check_facts: true`，仅支持 Qwen 文件任务，重试保留开关。可与中英复核或会议编号分别合用。旧配置缺少核对适配器时返回 `qwen_unavailable`。在 `checking_facts` 阶段用本地 Whisper 再识别一次，校验源文件指纹和时长。二次识别不可用时保留原稿并在 `warnings` 中返回 `fact_review_unavailable`，源文件被替换则任务失败。

核对完成后 `fact_review` 含第二个模型的 `model` 和分歧条数 `count`。每个相关段落的 `fact_checks` 含类别列表 `kinds`（`number`、`negation`、`language`）及截短并归一化的 `primary`、`alternate` 片段。原稿和字幕保持不变。分页结果中的 `fact_paragraph_ids` 列出全稿有提示的段落 ID，一段可含多条。`language` 表示同一位置出现中文与英文短语的分歧，可能是音译、语言切换或误识别。它仅提示回听，与 `zh-en` 的整窗语言复核分开记录。可用 `read_file_task(task_id, start=段落ID)` 直接定位，再用 `read_file_task_audio` 核听。候选未经确认，引用请使用正文和原音。未核对、核对失败和零分歧须区分，三者都不能证明内容准确。

试用的中英复核仅支持 `--qwen -l zh-en`，需要本版 1.7B 8-bit 适配器。MCP 使用 `{"recording_id":"1","qwen":true,"speakers":false,"language":"zh-en"}`。任务在禁网环境中向本机 Zipformer 管道发送同一段单声道浮点样本，至多 60 秒。只在有独立中文证据时用同一 Qwen 模型重新识别。复核及可选定位各计一轮窗口数。JSON 的 `primary_text` 保存自动原文，`language_checks` 记录起止秒数、复核依据与 `replaced`，替换时另存完整原窗 `original`。未替换的原窗仍在 `windows`。交付的 `text`、段落、定位和字幕均使用所选原始识别结果。复核失败的窗口保留自动结果，任务和 MCP 分页的 `warnings` 包含 `language_check_unavailable`。此选项不适用于会议编号模式。

桌面在已替换区间旁显示“复核前原文”。MCP 的 `read_file_task` 和 `read_transcript` 在本页返回段落或跨段搜索的后续段落与替换区间有交集时，附带 `language_replacements`。每项的 `start_ms`、`end_ms` 为整窗范围，`paragraph_ids` 为全稿中与这段时间重叠的段落编号，`previous_text` 是该窗自动识别的旧稿。相邻页面可能显示同一窗口。缺少该字段只说明本页没有替换记录。旧稿可能误译，不按句或说话人分配，不参与正文检索。引用和取音沿用交付段落 ID 与时间范围。

已配置本地模型时，`submit_file_task` 可传 `{"recording_id":"1","qwen":true,"speakers":false,"language":"zh"}`。会议试用传 `{"recording_id":"1","qwen_meeting":true,"language":"zh"}`，使用默认 `speakers=true` 和 `qwen=false`。读取时检查 `speakers_available`、每段 `speaker` 和 `overlap`，编号不可跨文件当作身份。只接受已授权的录音 ID。模型目录由服务所在的 Mac 配置。后续查询、取消、重试、读取段落和原音沿用下述接口。

先按[构建步骤](../04-testing/development.md)生成 macOS 文件版并准备模型。沿用上面的工作目录和 `uv`，替换 `args`。

```json
["run", "--script", "src/agent.py", "--asr", "build/releases/v3.10.0/asr-file", "--audio", "datasets/meeting.wav"]
```

1. 用 `list_recordings` 获取录音 ID，调用 `submit_file_task` 并保存返回的任务 ID。需要提示术语时可传 `prompt`，例如 `{"recording_id":"1","prompt":"赛轮 SAP"}`。Qwen 任务省略 `language` 时默认 `zh`，英文为主或未知语言显式传 `"language":"auto"`，其他引擎省略语言时仍自动识别。无需说话人归属时可传 `"speakers":false`。
2. 用 `file_task_status` 查询状态和窗口进度，成功后用 `read_file_task` 读取段落和原音引用。也可用同一个 ID 在 CLI 查询或取稿。`read_file_task` 与只读稿件接口 `read_transcript` 每页的 `overlap_paragraph_ids` 都列出全稿 `overlap=true` 的段落编号。传 `start=段落编号` 即可定位。只表示可能有同时发言，空列表不保证发言完整。
3. 用 `cancel_file_task` 取消任务。终态或控制器退出后遗留的排队任务可用 `retry_file_task` 重新执行，沿用原任务的语言、术语提示及说话人选项，返回一个关联原任务的新 ID。
4. 用 `read_file_task_subtitles` 从已完成任务读取字幕。提供 `task_id` 和可选的 `format`。默认返回 SRT，传 `"vtt"` 返回 WebVTT。响应的 `content` 可直接保存为字幕文件。
5. 用 `read_file_task_audio` 读取某个段落的原音。传入 `task_id`、`read_file_task` 返回的段落 ID `paragraph_id`，以及 `list_recordings` 返回的 `recording_id`。会话需通过 `--audio` 授权对应的原录音。工具核对指纹后返回 MCP 音频内容，类型为 `audio/wav`。默认只取该段。显式传 `include_context: true` 可多听前后各至多 1.5 秒，限制在稿件时长内。脚本 `src/domains/transcripts/extract-paragraph.py` 的 `--include-context` 等效。原始引用区间和归属不变，前后声音不能直接归给本段说话人。
6. 仅核听一处分歧时，先看该段的 `fact_checks`。若第一个元素有 `clip`，在同一音频请求中传 `fact_index: 0`，或给脚本加 `--fact-index 0`。序号按段从零开始。`clip.start_ms` 和 `clip.end_ms` 是从录音开头起算的绝对毫秒，估计区间已包含上下文，可跨段，最长 20 秒。不能同时指定 `include_context: true`。缺少区间、序号非法或越界会报错，省略序号可听整段。`number` 也涵盖数字对应的常见币种、日期和时间分歧。
7. 需要本机纠错时，在 MCP 启动参数中加入 `--correction-helper` 和 **ASR Dictation.app** 内 `Contents/MacOS/ASRDictation` 的绝对路径。文件试用版内的同名程序只打开图形界面，源码服务会提前拒绝该配置。调用 `correct_file_task` 并传入 `task_id`，即可取得独立的校对稿。`read_file_task` 始终可读取原稿。默认使用本机 Ollama 和已保存的模型名，可用 `ASR_LOCAL_CORRECTION_ENGINE` 指定[本机纠错服务](../05-usage/macOS.md#文字纠错)。文件校对要求服务能按指定结构返回段落。桌面 JSON 对已整理段落另存 `original_text`，正文使用 `text`。服务故障的批次和未通过保护检查的段落保留原文并设置 `correction_fallback`。

**核对校对稿。** 源码版 `correct_file_task` 要求原音指纹，核对段落编号、时间、说话人、重叠和核听提示。校对程序改变这些字段时，工具报错，请用 `read_file_task` 取原稿。成功返回的 `original_document_id` 是原始任务 JSON 的 SHA-256，和 `read_file_task.document_id` 相同。将其与 `#段落编号` 拼接可在同一份原稿中定位。`changed_paragraph_ids` 列出正文实际变化的段落，含标点变化。部分回退时仍列出已采纳的改动，未改变的段落可能无需修改，也可能发生回退。引用前按编号取原稿和原音复核。[源码启动示例](../05-usage/macOS.md#agent-校对与原稿核听)

`--audio` 可重复指定授权录音。`--task TASK_ID` 可授权一个已有任务的查询、取消、读稿和重试，新尝试在当前会话中自动授权。关闭 stdio 会话时，服务取消由本会话启动而仍在执行的任务。控制器异常退出且工作进程已释放任务锁后，状态查询报告 `failed` 和 `interrupted`。查询本身不修改任务库，取消或重试时写入恢复状态。已发布的稿件留在本机任务库。 [适配器](../../src/apps/mcp/file_tasks.py)

### 按段落截取原音

用稿件、获准读取的原录音和段落 ID 导出 WAV。命令依赖 Python 3、FFmpeg 和 FFprobe。请保留同目录下的 `paragraph_audio.py`，CLI 和 MCP 共用这份区间校验和解码逻辑。单次命令不缓存。输入须为一条音轨，支持普通零起点及下述可验证的片头偏移。

```bash
python3 src/domains/transcripts/extract-paragraph.py meeting.json meeting.wav 0 excerpt.wav
```

工具核对原音 SHA-256 和段落区间，输出 16 kHz 单声道 PCM WAV。目标文件须为新路径。指纹不符、区间无效或原音不足时返回错误。 [实现](../../src/domains/transcripts/extract-paragraph.py)

裸 MP3 的首包时间戳为零且解码器明确标记了要跳过的采样时，若容器和音轨起点都与该编码延迟相差不足半个采样，按解码后的零点计算。不能仅凭扩展名或偏移很小就忽略时间差。多音轨不允许取音。

新 Qwen 文件任务对多音轨返回 `multiple_audio_tracks`。对从零开始的 MP4 容器，单条 AAC 音轨允许有片头，须首包时间与音轨起点一致、无首包跳过采样、音轨不超出容器，且解码时长与声明时长之差在尾帧容许范围内。无法核实时返回 `unsupported_audio_timeline`。普通立体声仍是一条音轨。

Qwen 文件任务读取 MP4 容器（含 M4A）的 AAC 时，先验证完整解码长度。若音轨声明了时长，送入识别、对齐和说话人分析的采样数取实际解码数与声明时长折算的 16 kHz 采样数中的较小值。末尾编码填充不能单独形成识别窗口，不对较短的解码补音。未声明时长时不猜测尾部长度。

有片头时 `source.audio_start_ms` 是音轨在画面上的起点。段落、事实片段、字幕、语言核对、对齐词及说话人区间均按画面时间发布。此时 `duration` 是可回听音轨的结束时刻，不含画面尾部静音或多余的 AAC 填充。`decoded_duration` 和各窗 `samples` 记录实际用于识别的音频长度。提取 PCM 时扣除偏移，上下文止于可用音轨边界。旧稿缺少偏移时按零起点验证。缓存还需匹配偏移与时长，不能绕过原音指纹验证。桌面仅接受一段连续、未变速且位置匹配的非空媒体片段。

16 kHz 单声道 PCM16 小端音频可直接跳转。其他格式先从头解码并转换至目标采样格式，再按采样编号截取，不落盘整份解码结果。长压缩文件越靠后的片段通常越慢。[实测与适用范围](../04-testing/records/04-2026-12-20.md#2026-12-20-内部候选与压缩音频回听)

## Swift 与桌面引擎

听写引擎启动时先按所选模式准备共享模型。文件版按提交任务所需功能准备。模型管理入口可提前下载，设置页的“联网准备模型…”仍可预热基础原生模型。离线约束和缓存位置见[模型](../05-usage/cli.md#模型)。

| 方向 | 当前实现 |
| --- | --- |
| App → 引擎 stdin | 每行一条 `START`、`STOP` 或 `QUIT`。辅助进程在空闲时等待开始指令，完成一轮后准备下一轮。关闭 stdin 也能结束 |
| 引擎 stdout → App | 每行一个 UTF-8 JSON 对象。`ready`、`run_start`、`capture_stopped`、`run_end`、`error` 表示进程或会话进展。转写事件复用 CLI 的 utterance 字段。候选已跑通严格 JSONL 回放。 [实测](../04-testing/03-acceptance-records.md) |
| 桌面听写启动 | 引擎就绪后发送 `START`。10 秒内未收到 `run_start`，App 报告启动超时并退出本次引擎。计时不含模型下载、加载和等待系统授权。收到确认或切换引擎时撤销本次超时，已开始的长录音不受影响 |
| 桌面运行时 | `ready` 和 `run_start` 报告 `profile`、`selection_reason`、`sentence_endpoints`、`stream_engine`、`stream_backend`、`review_engine` 和 `review_backend`。同一轮内不换模型。无复核时使用 `none`，未报告实际设备的旧 Qwen 工作进程标为 `unknown` |
| 桌面听写结束检查 | 桌面引擎在 `run_end.utterance_count` 发布本轮发言最大编号，编号从 1 连续递增，包含空定稿，无发言时为 0。App 接受乱序完成，旧版本号不得解除较新预览的待定状态，每个编号只计一次。仍有未定稿、编号不全、明确失败或结束前意外收到下一轮就绪信号时，保留已收到的文字供核对，停止自动交付。旧版引擎未给出总数时仅核对收到的发言。CLI 与桌面引擎使用相同的计数规则。[回归](../04-testing/records/01-2026-12-21.md#2026-12-21-桌面听写定稿完整性) |
| 桌面与 CLI 的 X-ASR 连续听写 | `provisional` 与对应的原稿 `final` 可带 `join_previous: true`，缺省为 false。标点或模型标明的英文续写片段可以省去前面的换行。仅在两段编号相邻、均有文字且两段均未被纠错改写时应用。保留原有事件顺序、分段 ID、原文、音频范围和独立纠错任务。旧版客户端可忽略该字段 |
| 桌面 Qwen 分句复核（试用） | 仅采纳部分分句时，`revision` 和 `final` 沿用 `reason: local_audio_review`，另带 `partial_review: true`。缺省视为 false。`original_text` 为流式原文，`review_text` 为完整复听候选，`text` 为引擎合并稿。回放诊断中的 `engine_partial_reviews` 属于 `final_local_audio_review`，只计引擎终稿。Swift 仍可按整句退回，最终交付以桌面输出为准 |
| 采集中断 | 采集出错时停止入队。只要识别线程仍可工作，就按顺序处理已经入队的音频。CLI 以 `run_end.status=failed`、`error=capture_failed` 和非零退出码结束。桌面引擎发现采集故障时发送 `capture_stopped` 并带 `reason=capture_failed`，处理剩余转写后发 `error`，不发成功的 `run_end`。Swift 自收到中断信号起停止写入和纠错，后续稿件仅供手动核对。若识别回调本身已失败则直接报错，不能保证恢复末句。 |
| 桌面停录后的音频复核 | 正常停录时关闭输入并取出重采样器尾部，随即发 `capture_stopped` 并开始计算 1 秒复核预算。已入队的音频仍可产生临时稿和定稿，收到 `run_end` 才算成功结束。识别线程随后失败时发 `error`。复核到期时未完成的段落以流式原稿发出一次 `final`，原因为 `review_deadline`。引擎交付 `run_end` 后等待仍在执行的推理释放，再发下一轮 `ready` |
| 引擎 stderr → App | 当前持续排空并丢弃。异常以事件、进程退出或前台超时向 App 报告，排障时应保留可复核且不含转写正文的错误类型 |
| App → bundled CLI | 桌面用 `task run --progress` 传文件和术语，读取同一任务的进度和终态。进程成功退出且终态为 `succeeded` 后，按任务 ID 读取原稿。失败终态的 `error_code` 用于提示故障原因和恢复操作。Swift 检查段落 ID 和源区间。可选纠错只修改导出稿正文，任务库保留 ASR 原稿 |

录音目录无法保存 JSON 时，桌面仍打开稿件和原音时间戳。在稿件窗口点「保存稿件…」可选择其他文件夹，直接导出当前稿件，无需重新识别。JSON 和纯文本都以排他方式选用文件名。导出到不同目录后，如再次打开稿件时原音不在同一目录，可通过「选择原录音…」按 SHA-256 核对。

设计提到版本化 JSONL。当前桌面命令、状态与文本事件没有显式协议版本，事件也未携带跨运行的会话 ID。Swift 用进程 generation 屏蔽旧进程事件，用 session ID 与 utterance generation 屏蔽旧纠错。现阶段将 helper 与 App 作为同一构建产物验证。需要演进事件字段时，先补一轮进程契约测试，再决定是否增加版本或会话标识。 [进程实现](../../src/apps/engine/desktop_service.cpp) · [Swift 解码](../../src/apps/macos/Sources/ASRDictation/Dictation/EngineService.swift)

## 文字保护与输出副作用

- 写入目标以当前焦点、PID、可写文本区及选区作为依据。修改范围仅限本次听写在原始选区内写入的文本。键入、鼠标改动、移动光标或切换应用使本次自动写入失效。等待选区更新时只接受请求前或请求后的选区。修订前文后，仅在光标仍位于本次替换片段的末尾时才主动将其移到听写末尾。若写入验证超时且正文已改变，按用户接管处理。输入成功时剪贴板保持原值，悬浮模式有非空结果时在完成后复制一次。 [输入写入](../../src/apps/macos/Sources/ASRDictation/Dictation/TextInsertion.swift) · [会话完成](../../src/apps/macos/Sources/ASRDictation/AppController.swift)
- 网页输入将换行、制表符转为空格，按完整字符拆成短键盘事件。一次只投递一对按下和释放事件。仍有后续文字时，必须确认同一会话、同一输入框、插入后的完整正文和 UTF-16 光标位置才继续。切换焦点、移动光标或正文确认超时会中止余下的投递。系统已接收的单次键盘事件无法撤销。 [键盘事件](../../src/apps/macos/Sources/ASRDictation/Dictation/DictationKeyboard.swift) · [网页回归](../../tests/acceptance/macos_web_input.py)
- 本地识别和远程校对分别完成。实时服务只接收当前段、受限上下文和术语，会议服务只接收段落 ID、文字和术语。时间、说话人与重叠标记留在本地。候选失效或服务失败时，应保留本地结果。数字与否定保护的当前差距见验收记录。 [纠错传输](../../src/apps/macos/Sources/CorrectionAdapters/CorrectionClient.swift) · [失败记录](../04-testing/03-acceptance-records.md)

## 实时翻译事件

[启动命令与翻译方向](../05-usage/cli.md#实验性实时翻译) · [翻译实现](../../src/live_translation.py)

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
模型仅从本地加载。脚本保留在仓库内，CLI 包中的入口为 `asr-resources/live_translation.py`。
管道中的 `Ctrl-C` 由上游实时识别处理，翻译进程继续读取剩余原文和结束事件，完成收尾后退出。
上游提前关闭时，管道先交付仍能完成的译文，再输出失败的 `run_end`，错误码为 `source_interrupted`。上游明确报告失败时，管道保留该结束事件。两种情况退出码均为 1。

如果某句已有非空预览或修订，却一直没有收到对应的原文 `final`，管道会在 `run_end.unfinished_utterances` 列出发言编号 `utterance_id`、最后接收的有效版本 `source_revision` 和音频起止秒数 `start`、`end`。上游声称完成时，管道改报 `failed / source_incomplete` 并退出 1。上游已经失败时保留原错误码。请按这些区间核听，候选译文仍是临时结果。

当前源码的 `asr-tool --live` 还会在 `run_end.utterance_count` 报告本轮发言总数，包含空定稿。管道按从 1 开始的编号核对原文定稿。缺失编号以闭区间列入 `missing_final_ranges`，例如 `[[2,3],[5,5]]` 表示第 2、3、5 段缺定稿。收到超出总数的编号时列出 `highest_observed_id`。两种异常都会阻止成功退出，并保留已交付的译文及上游错误。整段缺失时没有可用时间戳，请对照相邻发言核听。旧引擎缺少总数时无法发现整段传输丢失。引擎本身漏识别的语音仍需核听。[缺段对照](../04-testing/records/01-2026-12-21.md#2026-12-21-实时翻译原文缺段)

**Agent 需要完整的双语稿时**，在翻译命令末尾加 `--require-final-translations`。任一应翻译的原文定稿缺少同版本最终译文时，管道在排空队列后报告 `failed / translation_incomplete` 并退出 1。已有上游错误或 `source_incomplete` 优先。默认保留原文管道的退出行为，`completed` 仍可能有缺译。

两种模式均在有缺译时附带 `run_end.untranslated_finals`，按原文定稿顺序列出发言编号、版本、起止秒数、失败原因和已知方向。没有收到结果或错误的项标为 `translation_missing`。普通空白定稿不计入，只有被拒绝的复核文本时会列出。预览失败后定稿成功也不会计入。请传入原始 ASR 事件，带有 `translation`、`translation_error` 或上述管道生成的结束诊断字段的二次输入会报 `source_invalid_event`。检查只覆盖逐句交付，句内漏译、币种和译意仍需核听。[本机对照](../04-testing/records/01-2026-12-21.md#2026-12-21-实时翻译定稿完整性)
