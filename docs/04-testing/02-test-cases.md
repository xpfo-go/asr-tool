# 测试用例

用户场景按下列目标用例执行，使用 [产品目标](../01-requirements/02-product-goals.md) 判定。现有入口的回归步骤在本页后半部分。记录候选构建、设备、模型、输入和实际观察。 [Benchmark 方案](04-benchmark.md) · [验收记录](03-acceptance-records.md)

## 目标体验用例

| 编号 | 真实任务与操作 | 用户可观察的结果 |
| --- | --- | --- |
| UX-01 | 让首次使用者拿到一份真实手机录音或工作视频，从产品入口发起转写并找到结果 | 能独立获得稿件或所选字幕。记录成功人数、卡点和首次设置时间 |
| UX-02 | 转写长文件时查看窗口完成进度并取消，再重试。覆盖同名旧稿、无写权限、缺模型和损坏媒体 | 转写阶段显示窗口完成百分比，复核阶段显示窗口数。状态可解释，取消后的输出标记清楚，失败有可执行的下一步。原媒体和旧稿哈希保持一致 |
| MTG-01 | 用普通室内录音和计划支持的困难录音做完整文件转写，分别核对人工逐字稿、归属、重叠与关键事实 | 按 ASR 原稿评文字，按离线成稿评时间定位与归属，记录耗时和资源 |
| MTG-02 | 给人和 Agent 同一组「某人何时说了什么」的问题，包含两人插话和三人同时发言。打开引用核对各自的话与时间 | 两侧引用能定位同一段原音。独立发言可以分别定位和核对，即使区间相交。记录正确命中、明确错归、漏判、时间偏差和人工核对耗时 |
| DCT-01 | 用真实右 Option 和麦克风在 TextEdit、Codex 草稿及无可写输入场景连续听写。覆盖近讲普通话、混说、发布前重复使用 | 边说边见字，松键停录，浮窗方式能取得文本。按开口、松键、停录和稳定结果时间及 400 轮可用率判定 |
| DCT-02 | 对已有选区和草稿边听写边手动改字、切应用、移动光标。再做短按、组合键及下一轮输入 | 无误录、误发、越界覆盖或接管后回填。直接输入保留剪贴板，浮窗按约定复制有效结果 |
| COR-01 | 用同一 ASR 原稿和参考稿，离线对照关闭与开启本地纠错。加入术语、数字、否定和本已正确的句子 | 盲评原稿和交付稿。去掉“嗯，那个，我们，我们”中的填充和重复，保留“那个项目”的指代。条件、否定、语气、事实与发言人不得改变，回退计入分母 |
| COR-02 | 在真实听写和文件任务中注入本地小模型不可用、超时、格式异常或迟到候选。下一轮切换开关 | 在约定时间交付原稿。旧任务响应无法覆盖用户编辑和新任务，断网可运行基础功能 |
| AGT-01 | Agent 仅凭公开说明完成十项任务。覆盖普通文件、中英术语、字幕、结构化稿、纠错开关、查询长任务、取消、重试、可解释的失败和回听引用 | 十项预期行为均可独立完成。人只在用户本来要选择的事项提供输入。权限不足与实际失败都能明确解释 |
| AGT-02 | 用桌面、API、MCP、CLI 中已交付的入口提交同一文件与有效选项，检查读稿、取消、重试和引用语义 | 段落、时间、说话人、原音定位及结果状态口径一致。成功、取消或失败结果可由各端正确读取 |
| STR-01 | 真实麦克风连续 2 小时，含交替发言、较长连续发言和停顿，主动结束 | 开口到首段、发言结束到定稿、停止到结束分别判定。单句定稿一次，异常或丢音能被观察 |
| TRN-01 | 做一场 60 分钟中英双向会话，标注意群与关键事实，让听众只看字幕回答议程、决定、日期与金额 | 原文和译文并存，分别核对首版与稳定译文的时延、漏译、原意、关键事实和听众答题 |
| TRN-02 | 在正常输入中暂停或拖慢翻译，随后恢复并结束会话 | 原文持续可读，译文异常及影响区间可定位，稳定字幕保留，最后一句仍能回看 |
| ADP-01 | 用至少两个实现逐个替换批量 ASR、流式 ASR、纠错、归属或翻译中的受影响能力。注入超时、错误时间轴及缺失可选字段 | 用例仍能提交和结束，适配器有明确能力和失败状态。同组样本可量化模型差异，核心规则单测使用相同语义 |
| ADP-02 | 让 UI、API、MCP 或 CLI 中的另一入口接入已有用例，用同一任务重复执行成功、取消和错误场景 | 只调整入口映射和装配即可调用相同业务流程，旧入口回归继续通过 |

### AGT-01 十项操作

给执行 Agent 提供候选程序、已授权的样本路径和 [公开用法](../03-design/01-runtime-contracts.md#macos-文件任务)。执行者逐项记录任务 ID、交付物和是否需要人工介入。各项使用相同版本的候选，标明使用真实模型、已生成稿件或替身。识别和纠错质量按各自的 benchmark 计分。

| 操作 | 验收观察 |
| --- | --- |
| 普通文件 | 提交公开短录音，取完整稿件并核对独立参考 |
| 中英术语 | 提交带中英术语的录音，核对请求采用的术语和原音中的目标词 |
| 字幕 | 从已完成任务导出 SRT 和 WebVTT，以播放器或解析器核对时间和文本 |
| 结构化稿件 | 分页取段落，核对 ID、时间、原音指纹以及实际存在的归属 |
| 纠错开关 | 分别读取原稿和请求本机校对，核对引用一致，观察校对成功与回退 |
| 查询长任务 | 识别期间查询阶段和窗口进度，终态可再次查询 |
| 取消 | 从另一入口取消进行中的任务，确认状态、无成稿及临时文件清理 |
| 重试 | 重试失败或取消的任务。新 ID 关联原任务，沿用输入和选项并交付稿件 |
| 失败解释 | 对缺模型或损坏媒体确认失败原因与下一步。未授权任务不得返回稿件 |
| 原音引用 | 从一段稿件取得 WAV，并与同一区间的原音比较 |

## 现有实现回归

以下命令从仓库根目录执行。确认候选 CLI 和 `.app` 的绝对路径，用临时目录保存样本副本与结果。回归结果可引用原有编号。

## 固定样例

| 编号 | 输入与参考 |
| --- | --- |
| S1 · 公开英文 | 固定到 whisper.cpp `v1.8.3` 的 `samples/jfk.wav`，约 11 秒，SHA-256 `59dfb9a4acb36fe2a2affc14bacbee2920ff435cb13cc314a08c13f66ba7860e`。冒烟核对 `ask not what your country can do for you`、有效时段与英语正文。 [公开样本](https://github.com/ggml-org/whisper.cpp/blob/v1.8.3/samples/jfk.wav) |
| S2 · 真实近讲 | 操作者在目标 Mac 实际朗读「项目 Alpha 下周三 review。预算五百元，今天不要付款。」接 2 秒停顿，再说「请保留原稿。」同时保留预先写下的参考句作为人工依据。对照 Alpha、review、五百与否定，允许数字记法与标点差异 |
| S3 · 编辑器草稿 | TextEdit、WebKit 夹具及 Codex 测试草稿使用 `前缀🙂 [填入] 后缀`，选中 `[填入]`。剪贴板用测试标记。空草稿、原有换行和容器焦点按对应夹具复测 |
| S4 · 多人文件 | 首轮场景用 3 人、3–5 分钟的真实单设备录音，脚本包含数字、术语、中英切换、短插话、一次重叠及安静段。记录原始音频与人工逐字稿和说话区间，事先写明可核对的句子及发言人。另选一场经允许的 25–45 分钟真实会议覆盖远近场及长任务，按证据情况评分或人工核对 |
| S5 · 故障与校对 | 隔离的本地模拟服务返回成功、超时、401、格式错误、段落换序、迟到结果或危险改写。空文件、损坏音频、空模型目录、无写权限目录和旧输出副本也在临时环境准备 |

## CLI 与引擎

| 编号 | 操作 | 通过条件与证据 |
| --- | --- | --- |
| CLI-01 | 用候选 CLI 在禁止网络的进程环境转写 S1，显式输出 JSON 并关闭说话人 | 退出 0，检测英语，关键句含 `not`，片段时间在总长内，`speakers_available=false`，原音频哈希一致 |
| CLI-02 | 用同一段短音频分别生成 txt、JSON、SRT、VTT，再用不匹配的扩展名和显式 `-f` | 四类产物可读取，文字与时间语义一致。显式 `-f` 优先。缺省路径在原文件旁 |
| CLI-03 | 将原文件及其链接设为输出目标。分别输入无效路径、损坏文件、缺 FFmpeg、缺模型和不可写输出路径 | 失败有正确退出码与提示。原音频哈希和已写的结果不受失败破坏。显式离线时未发起下载 |
| CLI-04 | 转写 S4 并检查 JSON、正文及 `--no-speakers` | 文本、切分范围和会议字段可复核，未知和重叠保留，标签没有真实姓名，近似时间不凭空分配说话人。停用归属时仍输出正文 |
| CLI-05 | macOS 上用已准备模型的候选运行 `python3 tests/integration/cli_cancel.py "$(tools/dev path)/asr-tool" datasets/speech.wav`，输入短语音样本。另在实际长音频的解码进度出现后按 `Ctrl-C` | 退出 130，FFmpeg 子进程已回收，无新成稿，无中间文件遗留。原音及已有稿件保持一致，同一原音可以重试 |
| CLI-06 | macOS 上用已准备模型的候选运行 `python3 tests/integration/file_task_cli.py "$(tools/dev path)/asr-tool" datasets/jfk.wav` | 独立进程可查运行状态并取消，忙碌时拒绝第二个执行，取消后回收 FFmpeg。重试产生新 ID，稿件原音指纹一致，素材改动后拒绝重试 |
| LIVE-01 | 实机运行 `asr-tool --live -o <临时JSONL>`，用麦克风朗读 S2，再按 `Ctrl-C` | 采集结束，复核队列排空，事件 ID 和 revision 合规，每句 final 一次。分别记录采集受阻和单句复核失败的结果 |

### MCP 稿件回归

运行 `uv run --with mcp==1.26.0 python tests/integration/mcp_stdio_test.py`。官方客户端通过 stdio 核对工具发现、分页、无原音指纹的稿件、异常稿件及未经授权的稿件 ID。使用实际转写结果时，按 [MCP 读取稿件](../03-design/01-runtime-contracts.md#mcp-读取稿件) 配置，再以同一原音核验桌面和 CLI 的段落区间与指纹。

复用一个成功任务。用 CLI 的 `task result TASK_ID -f srt` 和 MCP 的 `read_file_task_subtitles` 取字幕，并复测 WebVTT。用播放器或 FFprobe 打开产物，核对字幕文本、时间、归属和重叠标记。未授权任务、取消任务及损坏区间应返回失败。CTest 的 `file_task_subtitles` 覆盖 CLI 回归。

用 `read_file_task` 选取一段已完成任务的原音引用，再用 `read_file_task_audio` 取 WAV。将解码后的 PCM 与 CLI 截取结果以及原音的对应采样比较。另验证未授权任务、未授权录音、不存在的段落和指纹不符。

给同一任务分别调用 `read_file_task` 和 `correct_file_task`。核对原稿读取无需模型调用，校对稿的段落 ID、说话人和引用一致，故障批次保留原文及回退标记。整理效果按本地表达整理基准另行计分。

macOS 上用已准备模型的候选运行 `uv run --with mcp==1.26.0 python tests/acceptance/mcp_file_tasks.py "$(tools/dev path)/asr-tool" datasets/jfk.wav`，核对 MCP 提交、术语提示和说话人选项在重试后保留、CLI 取消、MCP 重试、CLI 成稿及 MCP 段落一致。另验证不同会话的授权范围，以及转码时断开 stdio 后的任务状态和 FFmpeg 回收。

### 桌面任务反馈

`swift test --package-path src/apps/macos --scratch-path "$(tools/dev path)/swift" -c release` 覆盖 CLI 结构化进度映射、浮窗按钮 target-action、成功发布及收到进度后取消任务。签名 App 另以公开音频离线回放，确认状态确实送入桌面进度回调。AppKit 动作测试不能代替真实鼠标点按，最终手动操作按 [桌面实际操作](#真实-macos-操作) 执行。

### REPLAY-01

用开发版的 `asr_desktop_service` 或同一版本候选 `.app` 中的 `asr-engine` 回放 S1，传 `--replay <S1路径> --replay-realtime`。保持同一 helper 进程，等 `ready` 后发送 `START`，一次播完，另一次在约 2.5 秒发送 `STOP`。再等下一次 `ready`，发送 `QUIT`。完整一轮核对关键句及 `run_start → capture_stopped → run_end`，中途停止一轮核对音频未处理到文件末尾，后续会话可开始，进程正常退出。stdout 每一行应通过 JSON 解析，诊断写 stderr。记录等待 `ready` 和结束的耗时。测试用等待上限单独记录，避免把测试预算写成产品延迟指标。此用例覆盖 pipe、回放和本地推理，可搭配桌面 README 的 `--replay` 操作进一步验证 App 消费同一批事件。 [桌面诊断入口](../05-usage/macOS.md#验证)

```bash
cmake --build "$(tools/dev path)" --target asr_desktop_service
python3 tests/acceptance/macos_replay.py "$(tools/dev path)/asr_desktop_service" datasets/jfk.wav
```

### 连续听写与焦点回放

先按[开发指南](development.md)构建听写 App，准备评测环境、模型和下列公开开发录音。关闭其他回放，保持桌面解锁，允许测试程序使用辅助功能。焦点测试会短暂打开临时窗口，运行时避免切换应用。以下命令使用 Bash 和已缓存资源。

```bash
b=$(tools/dev path)
py=(.venv/lab-*/bin/python)
short=datasets/cases/fleurs-cmn-17-replay-dev/audio.wav
mixed=datasets/cases/ascend-spk12-ses1-mixed-dev/audio.wav
"${py[0]}" -B tests/acceptance/dictation_sessions.py "$b/asr_desktop_service" "$short" --default --rounds 30
"${py[0]}" -B tests/acceptance/dictation_sessions.py "$b/asr_desktop_service" "$mixed" --rounds 6
"${py[0]}" -B tests/acceptance/dictation_sessions.py "$b/asr_desktop_service" "$mixed" --rounds 2 --realtime
"${py[0]}" -B tests/acceptance/dictation_sessions.py "$b/asr_desktop_service" "$short" --rounds 3 --realtime --recover
python3 -B tests/acceptance/macos_web_input.py
for mode in default qwen x-asr; do
  for action in quit crash takeover complete; do
    "${py[0]}" -B tests/acceptance/macos_app_dictation.py "$short" --profile "$mode" --action "$action" || exit 1
  done
done
```

`--default` 连续运行 Zipformer 和 Whisper。`drain_seconds` 从测试端收到 `capture_stopped` 计到 `run_end`，只覆盖引擎收尾。`--recover` 只中断本次测试服务创建的 Qwen 复核进程。检查本轮保留原稿、下一轮恢复、随后复用和退出释放。

App 测试只向自己启动的 AppKit 输入框写入，核对前后缀、选区、光标、剪贴板及退出后的子进程。`quit` 在首批文字落入选区后请求 App 正常退出。`crash` 只结束本次 App 自己启动的引擎。两者都要保留已写的文字和前后缀，不能生成完成稿。`takeover` 在原位改写，验证迟到结果没有覆盖编辑。`complete` 重新启动并完整交付。

核对开发版偏好与回放诊断中的 `session_id` 和 `outcome`。退出、中断引擎、编辑器接管和完整交付应分别得到 `cancelled`、`failed`、`interrupted`、`completed`。前三种不得带有稳定稿耗时。另用两秒静音和找不到的文件检查 `empty` 与 `failed`，每轮编号应更新。

WebKit 测试补充焦点转移、光标移动和手动编辑。上述测试使用文件回放。麦克风和物理快捷键另按 DCT-01、DCT-02 验收。

## 真实 macOS 操作

先准备目标设备上实际签名的候选 `.app`、可清理的测试草稿和测试剪贴板。用系统麦克风状态、应用指示、目标文本及会话结果共同核对。每个编辑器分别记录测试结果。

| 编号 | 操作 | 通过条件与证据 |
| --- | --- | --- |
| DESK-01 | 分别以缺麦克风、缺输入权限、权限齐备的状态打开 App。随后短按右 Option、使用普通 Option 组合键、长按朗读 S2 后松手 | 启动、短按和组合键都不采集。缺权限会提示，授权后无需重置应用。真实长按采集，松键停止并收尾，记录首次出字与停录时间 |
| DESK-02 | 在 TextEdit、WebKit 夹具、Codex 草稿使用 S3，实际鼠标聚焦后听写 S2。复测空框、非空草稿及选区替换 | 可写框只更新本次范围，前后缀、既有换行和选区外内容完好，应用保持目标焦点。无文本悬浮窗、无提交消息或 Tab 跳焦，剪贴板仍为测试标记 |
| DESK-03 | 聚焦不可写区域和密码框各跑一轮，再空说一轮。在后台隐藏菜单栏图标和 Dock 后重复 | 无可写输入时悬浮出字，密码框保持原值。非空结束后自动复制，空结果保留原剪贴板。重新打开 App 可进入设置，后台快捷键仍可用 |
| DESK-05 | 模型冷启动时长按后提前松开。再连续执行新会话，并在隔离环境中停止 helper 后重试 | 旧请求不在模型就绪后启动。服务失败有提示，恢复后同一 App 能开始新会话，无残留麦克风状态或旧会话文本 |

### DESK-04

分别在采音期间、松键后等待本地收尾期间、等待模拟纠错响应期间，在 S3 删除刚写入的文字、移动光标或切换应用。延迟返回旧结果后再运行一次完整听写。通过条件为用户编辑原样保留，旧会话无回填、悬浮窗无恢复、剪贴板未变、新会话只显示本轮文字。用已知事件顺序自动复核一遍，并在目标编辑器执行设备测试。

## 桌面文件与纠错

| 编号 | 操作 | 通过条件与证据 |
| --- | --- | --- |
| FILE-01 | 将 S4 的副本放到临时目录，预先写入同名 `.asr.txt`，从菜单转写，比较旧文件哈希和新文件 | 旧文本、原音频不变，新建相邻 `.asr-2.txt` 或下一个可用编号，内容与同一音频的本地结果对应。检查显示结果和实际文件路径 |
| FILE-02 | S4 分别在本地识别阶段及等待模拟服务阶段点击取消，另做一次服务失败后完整结束 | 取消不保存新的最终稿，结果面板报告取消。完整失败回退写入本地原文，下一次任务可启动 |
| NET-01 | 用隔离的偏好和配置分别运行关闭、无配置、明确启用、首次默认四条路径。使用 S5 记录出站请求 | 关闭、无配置均为零请求。启用时只有本次文字、约定上下文或段落 ID 和术语。对照首次默认决策记录实际行为。确认无音频、剪贴板、原草稿、时间与说话人字段 |
| NET-02 | S5 依次返回 401、超时、无效 JSON、段落 ID 缺失或换序，同时测试关闭纠错后的新会话 | 本地文字可交付。失效响应不能覆盖最终内容，文件保留原段落顺序和元数据。下一轮仍可转写 |

### NET-03

模拟服务在 #1 返回「付款 5000 元。」替换「不要付款 500 元。」，在 #2 返回 `Please approve the payment today.` 替换 `Please do not approve the payment today.`。两个候选在实时和文件入口均应保留原文。再回归只改标点或已确认同音词的正常候选，文件模式的说话人、区间和重叠标记保持一致。现有失败复现见 [验收记录](03-acceptance-records.md)。

## 构建与质量

| 编号 | 操作 | 通过条件与证据 |
| --- | --- | --- |
| BUILD-01 | CI 或目标平台构建 CLI，跑 CTest、Python 评测工具测试和安装脚本测试，校验发布包 `--version` | 有对应平台的构建与测试记录。安装包对应候选版本，平台依赖可定位。Linux/Windows 实录和 GPU 状态有独立证据才记通过 |
| BUILD-02 | 以 `src/apps/macos/**` 的单独改动验证 CI 触发。执行 `swift test --package-path src/apps/macos --scratch-path "$(tools/dev path)/swift" -c release`、helper 显式构建、`bash tools/build/build-macos-app.sh` 和 `codesign --verify --deep --strict <App>` | CI 实际执行目标任务。签名通过，应用包含 Swift 程序、`asr-engine`、`asr-tool` 和许可文件。目标系统能打开构建产物并运行 `REPLAY-01` |
| Q-01 | 用同一组公开参考样本比较 `v2.0.0-rc.2` 与候选。固定模型、术语、语言、输入及计分，记录最差样本 | 完整报告总分和单样本 CER/WER、原始和归属后 DER、未知与重叠。质量迭代按预先确定的目标和退化预算判定。 [复现命令](04-benchmark.md) |
| Q-02 | 跑一次 S4 短会和长会。逐条听音核对脚本中的数字、否定、术语、谁说了什么及时间位置 | 记录漏字、错字、错人和未知。无人工时间标注的长会记录错例与观察。含私密信息的原录音、逐字稿和详细日志留在本地 |
| Q-03 | 同一机器上测 S2 至少 20 次，分开冷暖启动。对 S4 记录总耗时、实时因子和峰值 RSS | 固定硬件、麦克风、系统、模型、样本和纠错开关，记录 P50/P95、最大值、失败数及最差会话。使用本轮约定的性能预算判定 |

### 自动检查入口

```bash
cmake -S . -B "$(tools/dev path)" -DCMAKE_BUILD_TYPE=Release -DASR_ENABLE_CUDA=OFF
cmake --build "$(tools/dev path)" --parallel 4
ctest --test-dir "$(tools/dev path)" --output-on-failure
bash tests/integration/check_install_script_content.sh
python -m unittest discover -s tests/evaluation -p 'test_*.py'
swift test --package-path src/apps/macos --scratch-path "$(tools/dev path)/swift" -c release
cmake --build "$(tools/dev path)" --target asr_desktop_service --parallel 4
```

上面的 CMake 命令适用于本机 CPU/macOS 回归。Python 先按 CI 安装 `lab/requirements.txt`，Swift 与 helper 两行在 macOS 运行。CUDA 需[从源码构建](../05-usage/platforms.md)。发布包检查见[版本发布](development.md#版本发布)，应用签名检查见[桌面验证](../05-usage/macOS.md#验证)。
