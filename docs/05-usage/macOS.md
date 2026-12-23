# macOS 文件转写与听写

[文件转写](#文件转写版) · [听写](#使用) · [导出字幕](#导出字幕) · [文字纠错](#文字纠错) · [接入 Agent](#共用本机文件版) · [构建](#构建)

桌面版需要 Apple Silicon 和 macOS 15 或更新版本。[从源码打包](../04-testing/development.md)后，在 `build/releases/v3.10.0/` 里选择一个应用。

| 想做什么 | 打开哪个应用 | 第一步 |
| --- | --- | --- |
| 转写已有录音、视频或重开稿件 | ASR 文件转写.app | 按 ⌘O 选择文件，或从菜单打开已保存的 JSON |
| 对着麦克风说话 | ASR Dictation.app | 授权麦克风和辅助功能，按住右 Option |

## 用服务器处理文件

选择“转写录音…”，勾选“上传到服务器转写…”。选好文件后，填写[服务器地址](http.md)，需要令牌时再填写令牌。确认后上传完整文件。服务器须支持所选模式。客户端需安装 uv，令牌只用于本次任务和重试。稿件保存到本机，点击时间戳仍然回听本机原音。菜单栏听写继续在本机运行。

## 文件转写版

打开应用会直接显示文件选择框。处理已有文件无需麦克风或辅助功能权限。取消后点击 Dock 图标或按 ⌘O 可以重新选择。

- WAV、FLAC 或 Apple CAF 传输中断时，播放器仍可能正常播放前半段。若提示音轨未能完整解码，请确认录音已结束并完整导出，再从原设备重新复制。只把残缺文件转成其他格式无法找回末尾内容。
- M4A 或 MP4 的 AAC、ALAC 音轨在转写时每小时约需 110 MiB 临时空间，另需模型、任务和稿件空间。提示解码不完整时，确认文件已传输完毕，再检查磁盘空间。若原文件已变更，请重新选择录音。
- 视频请使用单条音轨，单声道和立体声均可。新版能对齐带片头且起点可核验的 AAC 音轨 MP4。多条音轨时请单独导出目标音轨再转写。
- 默认“中文与混说”适合普通话和中文为主的中英混说。长段纯英文可能被译成中文。
- 英文会议选“英文为主（自动识别语言）”。长段英文里夹杂中文时，可以选择较慢的复核模式。查看替换前的原稿和对应录音，再决定如何使用结果。
- “中文会议”提供试验性的说话人编号。多人同时发言容易漏字和错归。重要决定请回听。数字、否定和英文核对选项会额外运行 Whisper，分歧提示仅供参考。
- 安装版将稿件保存在原音旁。项目内试跑保存在 `build/user-data/transcripts/`。已有同名文件会自动避让。录音文件名很长时，稿件文件名会缩短，JSON 内仍保留原录音名和指纹。目录不可写时请在稿件窗口另存。异地重开稿件后，选择原录音即可恢复回听。
- **连续阅读。** 从应用菜单“打开会议稿…”选择已保存的 JSON。有说话人标记的多段稿默认“逐段核对”。切到“连续阅读”可收起说话人和核听提示，点击时间戳回听一组原段。组内可能有多位发言人。单段选区可随视图切换，跨原段时请切回逐段核对后选取。定位引用、查看重叠或分歧会自动切回。保存与字幕始终沿用原段落。
- **按发言人核对。** 在“按发言人”菜单选择匿名编号，或选择有、无重叠提示的未归属组。选中首段后，用菜单旁的上下箭头在组内循环，按 ⇧⌘R 回听，按 ⇧⌘C 复制原段定位码。每次跳转回到逐段核对，保留完整上下文。已经编号但带重叠提示的段落仍在原编号下，只有“可能为说话人”提示的段落仍在未归属组。若 JSON 与录音分放，请点“选择原录音…”指定原文件。匿名编号可能有误，重要发言请回听。
- **回听选中正文。** 在同一段正文里选中数字、否定词或一句话，按 ⇧⌘R（编辑 → 回听选中正文）。使用稿件内估计的词时间，向两侧各多听最多 1.5 秒，限于本段。重叠发言、文字改过、词时间不可靠或选中整段时播放整段。跨段选区、时间标签和未采纳的候选不适用。点时间戳可听整段。如果金额、姓名或“不”字恰好在句首，按住 Option 点击时间戳，前后各多听最多 1.5 秒，核对有没有漏听开头。相邻段可能换了说话人。
- **末词未定位。** 从当前源码构建的桌面应用在部分段落旁显示“末词未定位 · 听上下文”。表示最后一个词没有单独的时间戳，正文仍保留。点击可听整段及前后各最多 1.5 秒，邻段可能换了说话人。长稿中可搜索“末词未定位”。按住 Option 点时间戳也可听相同范围。[与 Agent 核对](../03-design/01-runtime-contracts.md#末词未定位)
- **和 Agent 核对同一段话。** 打开已保存的 JSON，按 ⇧⌘G（编辑 → 定位段落引用…），粘贴 Agent 返回的 `稿件ID#段落编号`，确认后选中正文，点时间戳回听。也可选中单段正文中的几个字，按 ⇧⌘C（编辑 → 复制段落定位码）交给 Agent。段落从 0 编号。分歧候选、时间标签和跨段选区不能单独生成定位码。若提示版本不符，请确认双方使用同一份 JSON。另存时修改原音文件名、重新转写或重新排版 JSON 都可能改变稿件 ID。详见[引用规则](../03-design/01-runtime-contracts.md#桌面与-agent-定位同一段)。

### 离线核听分歧

在“中文会议”中勾选 Whisper 核对，或在会议稿中“对照另一稿…”并保存有分歧提示的 JSON。在仓库根目录用 Python 3.11 或更新版本与 FFmpeg 执行以下命令。第三个参数请使用未占用的文件名。

```bash
python3 src/domains/transcripts/fact_listening.py "已核对的稿件.asr.json" "会议原音.mp4" "核听.html"
```

用本机浏览器打开 HTML。先听原音，按需慢放，再展开两份机器稿。可选“听不清或无法判断”并记录原话。分歧片段可能跨发言人，缺少局部时间时播放所在段和前后最多各 1.5 秒。没有可播放的分歧时不生成页面。未提示的地方仍可能有错。

关闭前点“导出核听记录”并确认 JSON 下载完成。下次点“继续上次核听”选择该记录，页面会核对原 JSON 指纹及每段的分歧序号。记录里的 `paragraph_id` 和 `fact_index` 均从 0 开始。页面含声音及文字，记录含备注，请按原音同等保密。结果不自动改稿，也不计入正式评分。[实测与局限](../04-testing/records/01-2026-12-21.md#2026-12-21-全场事实核听)

### 未提示区间抽听

两份稿件可能一起漏掉一句话。用已完成对照的 JSON 另生成一页，即使提示数为零也可使用。建议先听这页，再核对分歧。

```bash
python3 src/domains/transcripts/fact_listening.py "已核对的稿件.asr.json" "会议原音.mp4" "抽听.html" --sample-unflagged 12 --seed 20261221
```

从音轨起点每 10 秒划一格，最后一格可能较短。去掉与分歧片段或其所在原段相交的格子，再按时间顺序把剩余格子尽量均分成 12 组，每组随机取一格。可指定 1 至 100 组，格子不足时按报错提示减少组数。使用相同稿件、组数和种子可重现抽样。静音、没有文字的时段也可能抽到。

先记录听到的内容，再展开附近原稿。显示的是相交的完整段落，可能包含片段前后的话。时间边界有误差，听不清可留待复核。关闭前请手动导出记录，重新打开时用同一页载入。抽听记录按稿件指纹、种子和每段起止时间校验，与分歧记录分开保存。[抽听验证与局限](../04-testing/records/01-2026-12-21.md#2026-12-21-未提示区间抽听)

### 导出字幕

[本机文件版](#共用本机文件版) 同时支持选区回听和短字幕。

转写完成后，或从“打开会议稿…”重开 JSON，在稿件窗口下方点“导出字幕”，选 SRT 或 WebVTT，再选保存文件夹。保存后 Finder 会选中新文件，已有同名文件会保留。重开 JSON 导出时无需原录音或重新识别。单独导出字幕不会保存未存盘的 JSON 稿件。

默认每段正文对应一条字幕，使用稿件的毫秒起止时间。说话人和重叠状态随正文导出，未确认的说话人提示、分歧候选、纠错前的原文和回听链接不进入字幕。命令行与 MCP 读取原任务，可能保留更细的识别片段。桌面导出以当前显示稿为准。

**短字幕（试用）。** 如果稿件内有可用的逐词时间，且至少有一段适合拆分，选择文件夹时可以勾选“按词时间拆分长段”。括号中是可拆分的原段数。拆分只影响这次导出的字幕，保留原段首尾时间和 JSON 定位码。内部切点采用模型估计的词起点。缺少对齐、正文已改动、拆分后显示过快等情况会保留原段。字幕仍可能偏长或断在短语中间，请结合视频检查。

### 从源码构建文件版

在 Apple Silicon Mac 上按[开发说明](../04-testing/development.md)安装工具，执行 `tools/dev package`。两款 App 复用同一份模型缓存。将 App 拖到“应用程序”后仍能使用。

### 共用本机文件版

下例从仓库根目录试跑，使用开发任务和设置。正式安装时将整个交付目录复制到项目外，替换下文的 `trial` 路径。请让 App、CLI 和 MCP 在同一环境访问任务。见[数据位置和清理](../04-testing/development.md#数据位置和清理)。

下面使用 3.10.0 源码构建的本机包。打开 `build/releases/v3.10.0/ASR 文件转写.app`，命令行和 Agent 使用同目录的 `asr-file`。移动整个目录后请同步修改 Agent 启动命令。选择“中文会议”时，支持的音轨可并行进行识别和声纹分析，内存占用可能增加。[并行处理记录](../04-testing/records/01-2026-12-21.md#2026-12-21-会议并行处理)

原音不在稿件旁时，点时间戳或回听选区会提示选择原音。通过指纹校验后继续播放。同一原音的已打开窗口可以复用这次选择，每次回听仍校验文件。最后一个相关窗口关闭后清除选择。

在仓库根目录运行。将文件名换成你的录音，准备模型并校验应用后启动任务。用返回的任务编号替换 `TASK_ID` 取稿。

```bash
trial="$PWD/build/releases/v3.10.0"
"$trial/asr-file" models download transcription
"$trial/asr-file" verify
"$trial/asr-file" task run "$PWD/datasets/录音.m4a" --qwen -l zh --progress
"$trial/asr-file" task result TASK_ID
```

如提示无法完整写入 stdout，请先检查磁盘空间。重定向留下的文件可能不完整。保留任务 ID，换到有空间的位置后再次运行 `task result`，无需重新识别。桌面会直接从任务库读取原稿。若任务状态为 `failed` 且错误为 `result_storage_failed`，表示识别完成但稿件没有保存，恢复空间或写入权限后使用 `task retry TASK_ID` 从头重试。若任务已经 `succeeded`，只是 `task result` 导出失败，则继续使用原 ID 取稿。若自动保存失败，可在稿件窗口另存到可写的目录。

在 Agent 的 stdio 配置里使用命令与参数的绝对路径。只传入愿意授权的文件或任务。下面第一条通过 uv 仅读取已有稿件并回听。第二条通过 `asr-file mcp` 允许 Agent 对所列原音提交转写，即使同时传入了已有稿件。启动服务本身不会转写。提交中文文件任务时使用 `qwen=true`、`language="zh"`、`speakers=false`。

```bash
uv run --offline --script "$trial/ASR 文件转写.app/Contents/Resources/asr-resources/agent.py" "$PWD/build/user-data/transcripts/录音.asr.json" --audio "$PWD/datasets/录音.m4a"
"$trial/asr-file" mcp --audio "$PWD/datasets/录音.m4a"
```

桌面默认的“中文与混说”对应 Qwen 的 `-l zh`。命令行和 MCP 的 Qwen 文件任务省略语言时也使用 `zh`，英文为主或未知语言请显式选择 `auto`。自动识别可能把混说中的中文发言写成英文，中文提示也可能误译很长的英文段落。按[录音场景选择语言](../../SKILL.md#本地-qwen-文件任务)。

本版内的 MCP 在任务和存稿分页中都能返回 `qwen_language_mode`。它记录识别时选择的设置，无法据此判断实际发言语言。旧稿缺少可识别的设置时可省略该字段。要让 Agent 对照同一份桌面存稿与任务，可同时授权 JSON、任务 ID 和原音。这样也允许提交该录音的新任务。只有两边的 `document_id` 一致，才可共用段落定位码。

```bash
"$trial/asr-file" mcp "$PWD/build/user-data/transcripts/录音.asr.json" --task TASK_ID --audio "$PWD/datasets/录音.m4a"
```

需要 Python 3、FFmpeg、FFprobe 和 uv。首次使用 `asr-file mcp` 时 uv 可联网准备依赖。离线前需预热 `mcp==1.26.0`。核对事实、双语复核和会议模式的[附加模型](cli.md#模型)可分别准备。`verify` 不检查可选项和 Agent 授权。

### Agent 校对与原稿核听

要查看校对改了哪些段落，可让源码 MCP 读取文件版已完成的任务。需要另有常规听写应用 **ASR Dictation.app** 和已准备好模型的本机 Ollama。请勿把文件版里的同名程序用作校对程序。只需原稿时，继续使用上面的内置 MCP 即可。

从项目根目录运行，替换任务 ID、授权录音和听写应用路径。使用与原任务相同的任务目录。下例也授权对所列录音提交新任务，只读任务文字时可省略 `--audio`。

```bash
trial="$PWD/build/releases/v3.10.0"
ASR_OFFLINE=1 "$trial/asr-file" mcp \
  --task TASK_ID --audio "$PWD/datasets/录音.m4a" \
  --correction-helper "$trial/ASR Dictation.app/Contents/MacOS/ASRDictation"
```

显式调用 `correct_file_task` 后，按 `changed_paragraph_ids` 中的编号逐个调用 `read_file_task`，将编号作为 `start`。用 `read_file_task_audio` 核听，或把 `original_document_id#段落编号` 交给打开同一份原稿的用户。部分回退仍可能有已采纳的改动。[字段与版本说明](../03-design/01-runtime-contracts.md#macos-文件任务)

### 同名录音匹配

同一场会议改了文件名，或两份授权录音重名时，可用文件版内置或源码版 MCP 直接核对原音指纹。在项目根目录启动以下只读服务，分别指定每份获准的原音，无需重新识别。

```bash
uv run --offline --script "$PWD/src/agent.py" "$PWD/build/user-data/transcripts/稿件.asr.json" \
  --audio "$PWD/datasets/上午/会议录音.wav" --audio "$PWD/datasets/下午/会议录音.wav"
```

让 Agent 调用 `list_recordings(include_sha256=true)`，用稿件的 `source.sha256` 匹配列表中的 `sha256`，再按匹配项的 `recording_id` 取音。该选项会完整读取每份授权录音。默认列表不读取音频内容。[匹配与文件移动](../03-design/01-runtime-contracts.md#已保存稿件的只读回听) · [实测](../04-testing/records/01-2026-12-21.md#2026-12-21-agent-同名录音匹配)

### 混说短语检索

本版 MCP 可查询已授权的稿件。使用上面的授权命令，给 `read_transcript` 或 `read_file_task` 传入 `query="被 ASML 认可"`，同样能查到“被ASML认可”。详见[按关键词核听](../03-design/01-runtime-contracts.md#按关键词核听)。

### 构建本机文件版

在根目录运行 `tools/dev package`。默认交付目录已存在时，用 `--output` 指定新目录。用公开测试录音执行以下验收。

```bash
trial="$PWD/build/releases/v3.10.0"
"$trial/asr-file" models download transcription native
uv run --with mcp==1.26.0 python tests/acceptance/qwen_file_task.py --local-trial \
  --check-facts "$trial/asr-file" "$PWD/datasets/公开普通话短录音.wav"
```

如已有同一录音两次出稿的桌面 JSON，可直接检查新版任务与存稿是否一致、旧引用是否被拒绝、导出中断后能否完整取回。使用含 `tasks.sqlite3` 的测试任务目录、新版任务 ID 和两份未经编辑的存稿。脚本仅限制临时输出文件，不重新识别。

```bash
python3 tests/acceptance/local_file_references.py "$trial" "$PWD/build/user-data/tasks" TASK_ID \
  "$PWD/build/user-data/transcripts/新版.asr.json" "$PWD/build/user-data/transcripts/旧版.asr.json"
```

## 使用

1. 打开 `ASR Dictation.app`，点击菜单栏的声波图标。显示「待授权」时点「打开权限设置」，允许使用麦克风和辅助功能。等模型就绪。
2. 点击目标输入框，按住右 Option 说话，松开定稿。文字直接出现在光标处，原有选区会被替换。编辑文字、移动插入点或切换应用会停止自动写入。
3. 没有输入目标时，单行浮窗显示最近的文字。确认没有输入框时，结束后自动复制。权限不足或无法安全写入时，请点「复制最近听写」。密码框和系统安全输入会阻止听写。

按下快捷键后，菜单先显示「正在启动听写」。引擎确认已开始采音后才显示红点和「正在听写」。如果模型已经就绪，发出开始命令后 10 秒仍收不到确认，应用会停止该引擎并提示重试。可以从菜单重新加载模型。

[菜单与热词编辑器预览](../03-design/macos/Index.md)

| 菜单项 | 用法 |
| --- | --- |
| 听写快捷键 | 点当前按键，单独按下并松开左侧或右侧的 Option、Control 或 Shift，再点「保存」。Esc 取消录入，可恢复右 Option |
| 识别语言 | 默认「自动识别」沿用 Zipformer 和 Whisper。可选「中文与混说」或「英语」，首次切换可能需要下载相应的 Qwen 和流式模型 |
| 自定义热词 | 每行一个词，也可用逗号、顿号或分号分隔。去重后保留首次输入的大小写。声学热词保存后等引擎重新就绪。显式选择 X-ASR 时只恢复英文单词大小写，下次听写生效。清空后保存即可移除 |
| 复制最近听写 | 取回最近一轮文字。正常光标输入不改剪贴板 |
| 退出 ASR 听写 | 停止本应用的常驻引擎，保留共享模型文件。外部启动的 Ollama 或 HTTP 服务独立运行 |

热词表上限为 4096 个 UTF-8 字节。热词帮助流式模型识别专名，无法保证每次命中。自动识别模式还将热词交给 Whisper 复核。文字纠错自动开启，见[本机纠错](#文字纠错)。

**听写中断**　若看到「听写中断，文字可能不完整」，请核对最后一句和输入框里的预览。应用会保留已收到的文字，剩余内容需手动复制。[中断与缺段测试](../04-testing/records/01-2026-12-21.md#2026-12-21-桌面听写定稿完整性)

**转写文件**　打开独立的「ASR 文件转写」应用。点「显示稿件」在 Finder 中定位 JSON。纯文本保存失败时，仍可打开已保存的 JSON。

文件任务取消或失败后，在菜单栏选「从头重试原稿（不纠错）」。应用会核对原音指纹并沿用识别选项。本次运行只保留最近一次未完成的文件任务，开始新任务后清除。原音移动或修改后，请重新选择文件。

## 低音量听写增强

这是开发者试验选项。启动听写可执行程序时添加 `--boost-quiet`，只影响本次运行。

持续低音量一秒后，应用逐步提高送给流式识别的音量，最多八倍。正常响度恢复时立即停止放大。句末复核仍用原音，分段可能变化。该功能只影响桌面听写，不改变系统输入音量或录音文件。背景噪声也可能被放大。正常近讲或出现多余文字时建议关闭。

中英混说原稿听写也可以使用这个参数。仅在声音持续偏小、确实漏掉整段时试用。它可能让空白段出字，也可能换错英文词，改变原意。[本机对照](../07-research/experiments/24-final.md#live-omissions-and-quiet-boost-on-x-asr-2026-12-20)中，开启后首段没有更快出现，英文总错误数也没有下降。发送前请核对关键用词。

## 中英混说原稿听写

说普通话时经常夹杂英文、希望少漏词，可以试用 X-ASR。它连续识别并直接交付带标点的文字。首字较慢，偶尔多插英文词。需要快速看到开头、使用术语表或对照两份听写结果时，建议保留原有模式。全程英语可选[纯英文听写](#纯英文听写)。

连续听写遇到引擎分段时，桌面会把段首标点接回上文，并根据模型的词边界保留跨段英文单词和缩写。若纠错改动了相邻任一段，保留分段显示。这项改动不需要重新下载模型。

可在文件版的“模型管理…”选择 X-ASR，或运行 `asr-tool models download x-asr`。下载量约 134 MB。也可用 [setup-x-asr.sh](../../tools/setup/setup-x-asr.sh) 导入已有本地压缩包。

启动听写可执行程序时添加 `--x-asr`。该试验模式与两种 Qwen 听写模式互斥，跳过声学热词、句末二次识别和分歧提示。英文术语在跨段拼接后恢复大小写，保留原始识别结果。

配合 `--x-asr --sentence-endpoints` 可试用句末标点断句。它保留原有静音规则，多数测试录音的及时断句数增加，个别录音的最长等待也增加。[纠错与断句对照](../07-research/experiments/29-runtime.md)

使用 `--adaptive` 启动并选择“自动识别”，关闭低音量增强，可试用混说自适应。运行 `asr-tool hardware` 查看 `mixed_dictation_calibrated`。目前只在[已测配置](../07-research/experiments/30-hardware.md)上启用选择，其他机器保留 Zipformer + Whisper。已测配置无声学热词时优先 X-ASR，提供热词或模型校验失败时选 Zipformer + Whisper。每次启动引擎时按可用内存筛选。没有足够空间时报告失败。指定语言或使用 `--x-asr` 时沿用指定方案。两套方案在[已有的原速混说回放](../07-research/experiments/26-stable-delivery.md)中均未达到两秒定稿目标。

自定义目录时给脚本和应用传相同的绝对路径 `ASR_X_ASR_HOME`。新版命令行也可通过 `asr-tool --live --x-asr` 复用这套模型，输出 JSONL。桌面服务开发回放使用 `--x-asr --replay WAV --replay-output TXT --replay-realtime`。[准确度、速度和适用范围](../07-research/experiments/21-streaming.md#bilingual-streaming-models-on-mac-2026-12-20)

## 中文与混说听写复核

Apple Silicon 上可用 Qwen3-ASR 0.6B 8-bit 对短段复核。可提前运行 `asr-tool models download bilingual`。

在「识别语言」里选择「中文与混说」。切换回「自动识别」即可恢复默认复核。语言选择会保留到下次启动。

试用模式保留原流式出字，用禁网的常驻 Qwen 替换句末 Whisper 复核。术语表只传给流式模型。两份识别在数字或否定词等内容上有冲突时，引擎会尝试保留冲突分句的流式原文，只更新能可靠对齐且通过检查的其他分句。合并后仍需通过整句检查。复核失败、超出停录等待时间或整句仍未通过时保留流式文字。

流式英文有时会省略撇号，例如 `I DONT AGREE`。试用复核可以接受 `I don’t agree` 这种写法，要求人称代词、否定缩写和后一个英文词一致，整句还要通过原有检查。复核把 `I DONT AGREE` 改成 `I do agree` 时，保留原来的否定表述。

模型启动失败时可先切回「自动识别」。中文提示可能翻译英文，全程说英语时可切到「英语」。请核对人名、数字与决定。

### 纯英文听写

在「识别语言」里选择「英语」。首稿使用英文 Zipformer，句末使用英文提示的本地 Qwen。它可能漏掉或翻译中文，中英交替时请切回混说模式。可用 `asr-tool models download english` 提前准备模型。

开发回放中漏词减少，但也出现多插词和数字写法差异。重要的金额、年份和否定表述请再核对。[同音频对照](../07-research/experiments/21-streaming.md#english-dictation-on-mac-2026-12-20)

### 核对最近听写

开启任一种 Qwen 听写模式后，如果流式初稿和 Qwen 候选对否定、数字、币种、日期或时长有分歧，或某一份识别比听写结果多出至少两个英文词，停录后可从菜单栏打开“核对识别分歧”。按类别筛选，再按时间对照听写结果与不同的候选。只显示文字，不保存听写音频。两种识别都可能有误，重要内容请自行确认。

如果某段没有文字，但本地复核给出了未采纳的候选，可选择“可能漏段”查看。候选需包含上述事实线索、至少两个英文词或至少两个汉字。相邻两段可能重复，静音也可能被识别成文字，请结合上下文判断。候选较多时，选“关键事实”可集中查看数字、币种、日期或时长、否定表达，同一段只显示一次。

这个窗口只供查看和选择文字，不会替换输入框里的内容，也不会把备选文字发给纠错服务。下一次开始听写时清除上一轮分歧。没有提示、用户接管或听写失败时不显示该入口。没有提示也可能有漏字。

### 中文连续听写

开发者可在启动时添加 `--qwen-review --continuous-speech`。分段时会保留识别上下文，停录时再处理剩余尾音。

需要项目配套的双语 Zipformer 编码器。自定义权重未通过校验时，请移除连续听写参数。开发回放中，部分中英混说录音漏掉了更多英文词，手机对话的预览改字也变多了。英文较多时建议关闭。开发者可用 `--qwen-review --continuous-speech` 复现。[三组回放结果](../07-research/experiments/21-streaming.md#continuous-bilingual-streaming-2026-12-20)

## 选择本地文件原稿

按[本地 Qwen 配置](cli.md#可选的中英混说离线原稿)准备模型后，打开文件转写版选择录音。Qwen 文件原稿独立于听写热词和文字纠错。

- 配置本版适配器后，可在 Qwen 文件选择框勾选“用 Whisper 核对数字、否定词和中英混说（试用，需再识别一次）”。默认关闭。额外用本机 Whisper Turbo 识别整份录音，耗时增加。点“查看分歧”逐条定位，再点“核对原音”。提示只显示便于比较的片段，完整原稿、字幕与纯文本不变。JSON 重开后仍可查看。缺少 Whisper 模型会保留原稿并提示核对失败。两个模型可能同时听错，重复、音译和口语差异也可能触发提示。开发回放可用 `ASRDictation --qwen --check-facts --file-replay datasets/recording.wav`。
- “中文会议”需要本版适配器和对齐模型。请另备本地说话人模型。原稿生成后再分析说话人，编号仅在本场有效。分析不可用时仍交付原稿。开发回放可用 `ASRDictation --qwen-meeting --file-replay datasets/meeting.wav`。
  新版用现有 ERes2Net 复核可能被拆开的编号，保留重叠提示，不改文字。复核会延长“正在分析说话人”阶段。发言很少的人仍可能被误合并，引用前请按段落回听。[开发对照与限制](../07-research/experiments/22-meetings.md#whole-recording-speaker-review-2026-12-20)
- 已有同一录音的两份 JSON 时，打开第一份并点“对照另一稿…”，选择第二份。请先完成文件转写模型准备。仅比较现有稿件，不再识别。原先的提示仍保留，新增提示写明“对照稿（未采纳）”。结果显示在新窗口，点“保存稿件…”另存。纯文本仍是第一份正文。若原音没有关联，先点“选择原录音…”。录音指纹不同会拒绝对照。
- 稿件和对照结果分别在独立窗口中打开。尚未保存时，关窗可选“返回稿件”或“放弃并关闭”。退出应用时会先回到尚未保存的稿件。请逐份保存或放弃，再退出。此保护适用于正常关窗和退出，强制退出或断电可能丢失未保存内容。

- 核对范围包括常见币种、星期、月日及部分相对时间。若新版文件适配器配有对齐模型，“核对原音”会优先播放分歧附近的录音，悬停可看时间范围。录音可能包含其他人说的话。点段首时间仍可听整段。旧稿或缺少可靠时间时按原段回听。提示中的空格有时用于区分不同数字分组。
- 稿件含重叠标记时，点“查看重叠”逐段选中正文，点击时间戳回听。按住 Option 点击可多听前后各 1.5 秒，便于核对被打断的短句。前后可能是其他人发言，未标记处也可能有插话。此功能无需分离模型，重开稿件仍可用。
- “查看重叠”和“查看分歧”都会停止当前窗口的旧音频。重叠段落可用 ⇧⌘C 复制选中正文的定位码。查看分歧会清除原选区，请回听后选中正文再引用。早期试用版（包括 RC2）需手动停止旧音频并重新选中正文。
- 用[多人短会议脚本](cli.md#可选的中英混说离线原稿)出稿后，在“打开会议稿…”中选择 JSON 和原音。两个不同编号的重叠段落在时间上相交时，点“听插话”可直接听交集及前后各 1.5 秒。相邻回听区间合并，只在首处显示链接。悬停可看范围，点原时间戳仍能听完整段落。说话人不明或只有重叠提示的旧稿仍可按段回听。

- “中文与混说”使用中文语言提示，适合普通话和中英文频繁切换。较长的英文发言可能被译成中文。
- “英文为主”使用自动语言识别，适合英文电话和视频。普通话和英文交替时可能把中文译成英文。有长段英文又夹杂中文时，可勾选文件选择框中的“复核英文段中可能漏掉的中文（试用，耗时较长）”。需要新版 1.7B 配置和本地双语实时模型。只对至少 15 秒、被判为英文且没有汉字的窗口复核。两种模型的中文片段相符且通过数字检查时，整窗采用中文提示重识别结果，自动原稿仍保存在 JSON。复核失败时保留对应原稿并提示。仍可能漏掉短句或误译，重要内容请回听。开发回放可用 `ASRDictation --qwen-bilingual --file-replay datasets/meeting.wav`。
- 中英复核改用另一份识别结果时，受影响的段落旁会出现“复核前原文”。点开可查看对应时间范围内的自动原稿，可能包含多个段落。返回稿件后点击时间戳回听本段。旧稿仅供对照，不进入导出的纯文本或字幕。
- 用[独立脚本](cli.md#可选的中英混说离线原稿)生成的单模型对照稿可通过“打开会议稿…”查看。点击“核对原音”回听有分歧的窗口。候选只供对照，正文和纯文本仍采用原稿。

在稿件窗口按 `Command-F` 查找文字，点击时间戳回听本段。按住 Option 点击可多听前后各 1.5 秒，开头和末尾以原录音为限，稿件和字幕时间不变。可选对齐模型为能可靠匹配文字的句子提供近似定位，其他内容按原识别窗口回听。JSON 同时保存模型信息、原稿、窗口和段落。纯文本按段排版。

## 中文会议分路复听

遇到多人抢话、听不清插话时，可以在稿件时间戳旁点“分路复听”。这项 Apple Silicon 源码版试用功能需要单独配置。它对点选段落附近最多 12 秒的原音做本地双路分离，长段落按“复听1”“复听2”等分段。悬停可看到时间。处理期间可点“取消复听”。

先听原音，再点 A 路、B 路对比。点“查看未核实的中文候选”才会显示文字。分路可能串音、漏字或生成错误文字，英语可能被译成中文。A、B 仅表示本次估计的两路声音，不能用来认人。证据不足时只提供原音，仍可能有重叠。候选不会写入稿件、任务、字幕或发给纠错服务。请以核听为准。

**本地配置**需有 FFmpeg、ffprobe 和两个独立环境。先准备[MLX 环境和 Qwen3-ASR 1.7B 8-bit](cli.md#可选的中英混说离线原稿)。另在 Python 3.12 环境准备 `torch==2.9.1`、`modelscope==1.30.0`、`setuptools==80.10.2`、`numpy`、`scipy`、`einops`、`rotary-embedding-torch`、`addict`、`simplejson`、`sortedcontainers`、`PyYAML`、`soundfile`。从 [MossFormer2 模型页](https://modelscope.cn/models/damo/speech_mossformer2_separation_temporal_8k)准备[固定版本](../07-research/experiments/10-overlap.md#mossformer2-two-speaker-separation-smoke-test-2026-12-17)的 `pytorch_model.pt` 和 `configuration.json`。在仓库根目录运行。将 `MOSSFORMER_MODEL` 设为模型缓存中的快照目录，`.venv/torch` 换成备好的 PyTorch 环境。

```bash
view=$(build/releases/v3.10.0/asr-file models path | python3 -c 'import json,sys; print(json.load(sys.stdin)["view"])')
export ASR_OVERLAP_HOME="$PWD/build/cache/overlap"
bash tools/setup/setup-overlap.sh "$view/qwen/venv" "$view/qwen/model" .venv/torch "$MOSSFORMER_MODEL"
```

脚本禁网验证已有模型和运行环境，在 `ASR_OVERLAP_HOME` 中链接原目录并复制适配器。请保留依赖目录。不会覆盖已有配置。自定义位置时为脚本和应用指定同一个新的绝对目录 `ASR_OVERLAP_HOME`。重新打开有原音指纹的稿件。只支持一条从零开始的音轨，立体声会下混为单声道。首次复听需要载入模型。[实测限制](../07-research/experiments/19-dictation.md#manual-mono-overlap-review-2026-12-19)

## 文字纠错

听写默认启用本机规则。内置规则会清理部分句首口头填充、中文标点旁的空格，并按热词表恢复英文单词的大小写。

常规听写默认连接 Ollama，X-ASR 默认只做内置整理。如果本机 Ollama 已运行且备有 `gemma3:4b`，应用会向 `127.0.0.1:11434` 发送当前短句、有限的本轮上下文和热词，尝试进一步纠错。不会自动调用 Codex。服务未启动、超时或候选未通过检查时，保留本机已有结果。停录后最多等待纠错 1.8 秒。

可在启动应用或 MCP 纠错助手前设置 `ASR_LOCAL_CORRECTION_ENGINE`。只连接指定的本机服务，模型服务由使用者启动和关闭。可用 `ASR_LOCAL_CORRECTION_PORT` 和 `ASR_LOCAL_CORRECTION_MODEL` 覆盖端口和已加载的模型名。

| 取值 | 端口 | 默认模型名 |
| --- | ---: | --- |
| `off` | — | 保留听写内置规则，禁用外部模型纠错 |
| `ollama` | 11434 | `gemma3:4b` |
| `llama.cpp` | 8080 | `local`，启动 llama-server 时用 `-a local` |
| `mlx-lm` | 8080 | `default_model`，使用 mlx_lm.server 启动时指定的模型 |

llama.cpp 和 MLX LM 默认端口相同，切换时核对端口。文件纠错还要求服务能返回符合约定的段落 JSON。

纠错会检查数字、币种、负号、日期、时长和否定等内容。例如把“三点五万元”改成“三到五万元”会被拒绝。声学复核仍可能听错，重要信息请核实。

文件转写版交付原稿。需要单独的校对稿时见 [Agent 校对](#agent-校对与原稿核听)。

## 构建

需要 Xcode 命令行工具、Swift 5.9 或更新版本、CMake、Git 和 FFmpeg。首次构建会获取项目依赖及固定版本的 TOMLDecoder；本地签名适用于本机测试，未做 Developer ID 公证。
构建脚本会生成绿色声波应用图标，优先使用钥匙串中已有的 Apple Development 证书，后续构建保持相同的签名身份；没有开发证书时使用本机临时签名。可用 `ASR_CODESIGN_IDENTITY` 指定构建签名身份。从早期临时签名更新后，系统可能仍把辅助功能授权绑定在旧版指纹上，即使开关显示开启也会拒绝按键；需要在系统辅助功能列表中移除旧条目并添加当前安装的应用。正常更新沿用开发者签名身份。

打包时使用项目指定的 sherpa-onnx 静态库。若自定义了 `ASR_SHERPA_ROOT`，请确认它指向对应架构的静态库目录。脚本检查两个辅助程序的动态依赖，签名后再启动包内命令行验证版本。

首次联网构建会按固定版本获取缺失的依赖。离线重建前，Apple Silicon 可在 `build/cache/deps/` 准备以下三个目录，另需 SwiftPM 的 TOMLDecoder 0.4.5 缓存。

| 本机依赖 | 目录 | 可显式指定的环境变量 |
|---|---|---|
| whisper.cpp 源码 | `whisper-v1.8.3/` | `ASR_WHISPER_SOURCE_DIR` |
| sherpa-onnx 头文件 | `sherpa-headers-v1.13.8/` | `ASR_SHERPA_HEADERS_SOURCE_DIR` |
| sherpa-onnx 静态库 | `sherpa-onnx-v1.13.8-osx-arm64-static-no-tts-lib/` | `ASR_SHERPA_ROOT` |

`ASR_OFFLINE_BUILD=1 tools/dev build` 禁用 CMake 依赖下载。显式路径优先，已有的 CMake 配置会记住来源。更换依赖目录时先运行 `tools/dev clean --build` 清除当前平台的构建结果，以上三个依赖目录会保留。

在仓库根目录执行：

```bash
bash tools/build/build-macos-app.sh
open "$(tools/dev path)/ASR Dictation.app"
```

已有缓存的离线示例

```bash
ASR_OFFLINE_BUILD=1 \
ASR_SHERPA_ROOT="$PWD/build/cache/deps/sherpa-onnx-v1.13.8-osx-arm64-static-no-tts-lib" \
ASR_SHERPA_HEADERS_SOURCE_DIR="$PWD/build/cache/deps/sherpa-headers-v1.13.8" \
ASR_WHISPER_SOURCE_DIR="$PWD/build/cache/deps/whisper-v1.8.3" \
bash tools/build/build-macos-app.sh
```

通过文件版菜单栏的“模型管理…”查看准备情况，或使用[共享模型命令](cli.md#模型)。

## 验证

```bash
swift test --package-path src/apps/macos --scratch-path "$(tools/dev path)/swift" -c release
cmake --build "$(tools/dev path)" --parallel 4
ctest --test-dir "$(tools/dev path)" --output-on-failure
```

以下开发入口不打开麦克风，不修改剪贴板。用公开样本或合成录音验证。

```bash
"$(tools/dev path)/ASR Dictation.app/Contents/MacOS/ASRDictation" --replay datasets/public.wav --replay-output build/user-data/asr-replay.txt
"$(tools/dev path)/ASR Dictation.app/Contents/MacOS/ASRDictation" --file-replay datasets/public.wav
"$(tools/dev path)/ASR Dictation.app/Contents/MacOS/ASRDictation" --ui-preview build/user-data/asr-ui --preview-appearance light
```

快捷键诊断入口 `--check-shortcut build/user-data/asr-shortcut.json` 单独监听 10 秒，仅记录右 Option 的按下、松开及开始／结束动作次数和授权状态，不启动识别引擎、麦克风或联网纠错。用于验证应用隐藏时的真实全局按键链路。快捷键使用事件本身的左右 Option 标记，避免快速按下／松开排队后读取全局键盘状态造成漏触发；普通 Option 组合键仍保留。

输入框回放可附加 `--replay-target-pid PID`，仅连接该进程当前聚焦的可写输入框。回放诊断包含输入框连接状态、脱离原因及悬浮窗是否出现，用于验证直接写入和原位纠错，不记录输入框原有文档。

自动回放可附加 `--replay-realtime` 按原速输入，附加 `--boost-quiet` 试用低音量增强，附加 `--qwen-review` 试用上述本地复核。两个开关可单用或合用。加 `--replay-raw` 可在开发回放中跳过文字纠错，单独评估识别原稿。诊断文件记录试用开关、引擎各类终稿数量和停录到稳定的时长。实际交付文字以输出文件为准。

附加 `--replay-shortcut` 后，按住所设快捷键才开始原速回放，松开即可中断，全程不打开麦克风。配合 `--replay-target-pid` 可验证后台按住、连续更新和松开结束。与 `--replay-output` 合用时，完成后输出诊断并退出。省略输出参数可在同一进程连续验证多次听写。

应用偏好的 `lastInteractionDiagnostics` 只保存最近一次听写的诊断，不含录音和听写正文。`session_id` 区分每次尝试，`audio_source` 区分麦克风模式（`microphone`）和文件回放（`replay`）。每轮开始时替换上一轮记录，结束时用同一编号更新 `outcome`。

| `outcome` | 含义 |
| --- | --- |
| `pending` | 已发起，尚未记录结束。进程意外退出也可能留下这个状态 |
| `completed` | 本轮处理结束并得到非空文字。写入位置和内容正确性需另行核对 |
| `empty` | 本轮结束，没有可交付文字 |
| `interrupted` | 编辑器内容、选区或焦点改变等原因导致停止自动写入 |
| `cancelled` | 启动前松键，或本轮结束前退出应用 |
| `blocked` | 安全输入阻止了听写 |
| `failed` | 本轮启动或处理失败 |

回放指定 `--replay-output` 后，终态诊断另存为同名的 `.diagnostics.json`。核对记录时同时检查会话编号、进程 ID、音频来源和结果状态。下列时长按事件填写，只有 `completed` 记录稳定稿耗时。

| 字段 | 测量区间 |
| --- | --- |
| `run_start_to_first_render_ms` | 收到采集启动通知到首次请求显示非空文字。包含开口前的等待，实际出字还取决于编辑器 |
| `stop_to_capture_ack_ms` | 应用请求停止到收到停采确认，自动播完时无此项 |
| `capture_ack_to_stable_ms` | 收到停采确认到应用结束本轮处理 |
| `stop_to_stable_ms` | 请求停止到本轮处理结束，自动播完从停采确认起算 |

真人验收还要核对开口、松键、实际可见文字和内容是否正确。按实际尝试次数登记，漏触发、缺记录、失败和中断也要保留。相同会话编号只计一次，不能把回放和真人结果混算。

`src/apps/macos/Tests/Fixtures/GroupedInputFixture.swift` 复现焦点停留在输入框外层容器的应用。用 `swiftc` 编译后，传入状态 JSON 的保存路径启动；该 JSON 提供进程 PID 和合成文本状态。以此 PID 回放公开音频，应保留原有前后缀，`input_attached`、`input_updated`、`microphone_indicator_shown` 为 1，`panel_shown`、`panel_visible`、`microphone_indicator_visible` 为 0。

`src/apps/macos/Tests/Fixtures/WebInputFixture.swift` 提供 WebKit 网页输入框，编译和回放方式相同，用于覆盖异步选区和网页编辑器的原位纠错。附加 `--empty` 从空白段落开始，覆盖首字写入后占位换行消失的情况；附加 `--paragraph` 验证已有段落的选区替换。三种情况都应保持 `input_attached=1`、`input_updated=1`、`panel_shown=0`。

输入框写入依赖应用提供可校验的 macOS Accessibility 文本范围。网页编辑器先等待选区确认，再定向发送带标记的文字输入事件；程序不会把自己的写入当作用户手动编辑，结束前会等待最后一次修正写入。空白网页段落的占位换行按空内容校验，已有文档中的换行保留。Codex 空框暴露的提示文字需要同时由 `placeholder` 子树确认，才能按空内容处理；不能仅依据提示标签判断，避免将用户输入的同名文字当作占位内容。网页输入框中各句以空格连接，不发送回车或 Tab 按键，避免触发消息发送或焦点跳转。原有文档不会整篇重写。成功写入输入框时不自动修改剪贴板。无法确认目标时由用户从菜单手动复制。

早期安装版还曾在 Codex 聊天输入框验证空框、含 emoji 的草稿、选区替换、连续输入和用户接管。旧版可隐藏图标和联网纠错，这两项已从听写界面移除。

TOML 解析使用 [TOMLDecoder 0.4.5](https://github.com/dduan/TOMLDecoder)，MIT 许可证随应用打包。其他许可见[第三方声明](../06-licensing/THIRD_PARTY_NOTICES.txt)。
