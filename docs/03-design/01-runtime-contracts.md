# 入口与数据契约

以下描述当前接口。适用范围和待定行为见 [用户场景与产品边界](../01-requirements/01-product-scope.md)。

## CLI 与转写 Skill

| 入口 | 调用与结果 | 兼容边界 |
| --- | --- | --- |
| `asr-tool <文件>` | 文件路径是必填输入。支持 `-o`、`-f`、`-p`、`-l`、`-m` 和 `--no-speakers`。默认在原文件旁输出文本，重名时追加序号 | 显式 `-f` 优先于输出扩展名。原文件路径与指向原文件的路径返回 1，其他已占用的 `-o` 路径返回 4。退出码 `0/1/2/3/4` 对应成功、参数或输入、FFmpeg、模型、转写或输出错误 |
| macOS 文件取消 | 文件任务可用 `Ctrl-C` 或向 CLI 发送 `SIGTERM` 取消。取消返回 130，可对同一原音重试 | FFmpeg 转码被取消时回收子进程并清理暂存。ASR 支持协作中止，VAD 和说话人分析在阶段返回时检查取消。最终成稿发布前再次检查取消 |
| 文件 JSON | `segments` 提供 `start`、`end`、`text` 和说话人等字段，时间单位为秒。根字段 `duration` 给出输入总时长，`speakers_available` 表示有无可用的说话人分析 | `speaker: null` 与 `overlap` 保留未知和重叠证据。`confidence` 为数值或 `null`，缺失置信度的段落标记 `needs_review` 并带 `confidence_unavailable` 原因。可能有近似时间、纠错前后文本与诊断 |
| 文件 JSON 的 `decoding_reviews` | 记录窗口候选及是否采纳 | `original_score` 和 `candidate_score` 为数值或 `null`。比较分数增益时双方评分均须存在 |
| 文件 JSON 的 `paragraphs` | 每段包含稿件内的 `id`、`start_ms`、`end_ms`、`speaker`、`overlap`、`timing` 和 `text`。同一份结果的 CLI 文本与桌面使用这些段落 | ID 从 0 开始，作用域为本次稿件。区间对应输入音轨的毫秒轴，结束点排除在外。`estimated` 表示解码定位，`approximate` 表示段内至少一处依赖补齐或插值 |
| 文件 JSON 的 `source.sha256` | macOS CLI 对输入文件字节计算 SHA-256，转写结束时复核后写入。桌面读取同一字段并在回听前再次核对 | 素材由调用方提供。JSON 仅包含小写十六进制指纹。转写中发现素材变化时返回 4，无稿件发布。旧 JSON 和其他平台的该字段可能缺失 |
| 桌面 `.asr.json` | 保留最终 `paragraphs`、`duration`、`speakers_available`、`source.sha256`，另有 `source.file_name` 和 `correction_fallback` | 文件名只存 basename，用于在稿件旁寻找原音。桌面和 Agent 均可按相同段落区间回听。内部诊断使用 CLI JSON |
| `asr-tool --live` | macOS 默认麦克风，`Ctrl-C` 停止，JSONL 可通过 `-o` 逐行写入新文件，路径已占用时返回 4。运行状态有 `run_start` 和 `run_end` | 同一 utterance 的 provisional、revision、final 使用同一 `utterance_id`，`revision` 递增。消费者以 final 为最终版本。停止采音后复核预算为 1 秒，到期的段落以原稿和 `review_deadline` 定稿，并请求正在运行的解码取消。`run_end.status` 为 `completed` 或 `failed`，失败时 `error` 为 `capture_failed`、`transcription_failed` 或 `review_failed`，多个失败报告首先发生的类型。麦克风启动失败也报告 `capture_failed`。结束事件之后仍需等待复核线程释放资源，输出写入或关闭失败还需检查进程退出码 |
| 转写 Skill | 将用户提供的本地路径、语言和格式映射到 CLI，长文以文件交付 | 沿用 CLI 行为。麦克风实时采集通过 `--live` 进入 |

[CLI 实现](../../src/main.cpp) · [输出编码](../../src/output.cpp) · [CLI 需求](../REQUIREMENTS.md) · [转写 Skill](../../SKILL.md)

### macOS 文件任务

```bash
asr-tool task run meeting.wav
asr-tool task status TASK_ID
asr-tool task cancel TASK_ID
asr-tool task result TASK_ID > meeting.json
asr-tool task retry TASK_ID
```

`run` 和 `retry` 在前台等待，stdout 第一行是带 `id` 的任务快照，结束时再输出最终状态。可在另一终端或进程用 ID 查询、取消和取稿。任务入口复用 `-p` 术语提示与 `--no-speakers`。转写诊断写入 stderr。已取消任务退出 130。成功任务可重复取稿，重试会校验原音指纹、沿用选项并产生新 ID。控制器退出后遗留的 `queued` 任务也可显式重试，取得执行锁且原音指纹匹配后，旧任务转为 `cancelled` 并创建关联的新尝试。创建失败时旧任务仍可重试。

每个本机用户默认使用 `~/Library/Application Support/asr-tool` 下的私有任务库。测试可用 `ASR_TASK_DIRECTORY` 指定已有私有目录或一个尚未创建的绝对路径。当前一次执行一个文件任务，同时启动的第二个任务会提示忙碌。桌面、CLI 和 MCP 使用同一任务库。常驻执行待完成。 [实现](../../src/tasks/file_task_command.cpp)

### MCP 读取稿件

在支持 stdio 的 MCP 客户端中，将 `command` 设为 `uv` 的绝对路径。将 `args` 设为以下数组，并替换仓库和稿件路径。

```json
["run", "--script", "/path/asr-tool/adapters/mcp/server.py", "/path/meeting.asr.json"]
```

启动参数可传一个或多个授权稿件，支持含 `paragraphs` 的 CLI JSON 与桌面 `.asr.json`。服务在启动时载入这些稿件的只读快照，更新文件后重启服务。首次运行由 `uv` 准备 Python 3.11 或更高版本和 MCP SDK，依赖缓存后可在参数开头加入 `--offline`。

1. 调用 `list_transcripts`，从返回的文件名、时长和段落数选取 `document_id`。该 ID 是稿件文件字节的 SHA-256。
2. 调用 `read_transcript`，传入 `document_id`。每次最多读取 20 段，继续时把 `next_paragraph` 作为 `start`。也可用已知段落 ID 直接开始读取。
3. 引用带上稿件 ID、段落 ID、毫秒范围和原音 SHA-256。调用方有权读取原音时，按下节校验并截取。原音指纹缺失或区间长度为零时，引用只定位文字。

未配置文件任务时，stdio 服务的授权范围是启动时列出的稿件快照。 [实现](../../adapters/mcp/server.py)

### MCP 文件任务

需要在 macOS 准备好 `asr-tool` 和本地模型。MCP 客户端的 `command` 使用 `uv` 的绝对路径，`args` 可配置为：

```json
["run", "--script", "/path/asr-tool/adapters/mcp/server.py", "--asr", "/path/bin/asr-tool", "--audio", "/path/meeting.wav"]
```

1. 用 `list_recordings` 获取录音 ID，调用 `submit_file_task` 并保存返回的任务 ID。需要提示术语时可传 `prompt`，例如 `{"recording_id":"1","prompt":"赛轮 SAP"}`。无需说话人归属时可传 `"speakers":false`。
2. 用 `file_task_status` 查询，成功后用 `read_file_task` 读取段落和原音引用。也可用同一个 ID 在 CLI 查询或取稿。
3. 用 `cancel_file_task` 取消任务。终态或控制器退出后遗留的排队任务可用 `retry_file_task` 重新执行，沿用原任务的术语提示及说话人选项，返回一个关联原任务的新 ID。

`--audio` 可重复指定授权录音。`--task TASK_ID` 可授权一个已有任务的查询、取消、读稿和重试，新尝试在当前会话中自动授权。关闭 stdio 会话时，服务取消由本会话启动而仍在执行的任务。控制器异常退出且工作进程已释放任务锁后，状态查询报告 `failed` 和 `interrupted`。查询本身不修改任务库，取消或重试时写入恢复状态。已发布的稿件留在本机任务库。 [适配器](../../adapters/mcp/file_tasks.py)

### 按段落截取原音

以下命令用 Python 3 和 FFmpeg 核对并截取时间轴从零开始的单音轨录音。参数依次为 JSON 稿件、调用方有权读取的原录音、段落 ID 和新 WAV 路径。

```bash
python3 - meeting.json meeting.wav 0 excerpt.wav <<'PY'
import hashlib
import json
from pathlib import Path
import subprocess
import sys

document, audio, paragraph_id, destination = sys.argv[1:]
result = json.loads(Path(document).read_text(encoding="utf-8"))
expected = result.get("source", {}).get("sha256")
with Path(audio).open("rb") as stream:
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(1048576), b""):
        digest.update(block)
if digest.hexdigest() != expected:
    raise SystemExit("原录音校验失败")
paragraph = next((p for p in result["paragraphs"] if p["id"] == int(paragraph_id)), None)
if paragraph is None:
    raise SystemExit("段落不存在")
start = paragraph["start_ms"]
end = paragraph["end_ms"]
if not 0 <= start < end <= round(result["duration"] * 1000):
    raise SystemExit("原音区间无效")
subprocess.run(["ffmpeg", "-nostdin", "-n", "-v", "error", "-protocol_whitelist", "file,pipe",
                "-ss", f"{start / 1000:.3f}", "-i", audio,
                "-t", f"{(end - start) / 1000:.3f}", "-vn", "-f", "wav", destination], check=True)
PY
```

## Swift 与桌面引擎

| 方向 | 当前实现 |
| --- | --- |
| App → 引擎 stdin | 每行一条 `START`、`STOP` 或 `QUIT`。辅助进程在空闲时等待开始指令，完成一轮后准备下一轮。关闭 stdin 也能结束 |
| 引擎 stdout → App | 每行一个 UTF-8 JSON 对象。`ready`、`run_start`、`capture_stopped`、`run_end`、`error` 表示进程或会话进展。转写事件复用 CLI 的 utterance 字段。候选已跑通严格 JSONL 回放。 [实测](../04-testing/03-acceptance-records.md) |
| 桌面停录后的音频复核 | 停录后给音频复核 1 秒。到期时未完成的段落以流式原稿发出一次 `final`，原因为 `review_deadline`。引擎交付 `run_end` 后等待仍在执行的推理释放，再发下一轮 `ready` |
| 引擎 stderr → App | 当前持续排空并丢弃。异常以事件、进程退出或前台超时向 App 报告，排障时应保留可复核且不含转写正文的错误类型 |
| App → bundled CLI | 桌面用 `task run` 传文件和术语，按共享任务 ID 读取原稿。Swift 检查段落 ID 和源区间。可选纠错只修改导出稿正文，任务库保留 ASR 原稿 |

设计提到版本化 JSONL。当前桌面命令、状态与文本事件没有显式协议版本，事件也未携带跨运行的会话 ID。Swift 用进程 generation 屏蔽旧进程事件，用 session ID 与 utterance generation 屏蔽旧纠错。现阶段将 helper 与 App 作为同一构建产物验证。需要演进事件字段时，先补一轮进程契约测试，再决定是否增加版本或会话标识。 [进程实现](../../src/desktop_service.cpp) · [Swift 解码](../../macos/Sources/ASRDictation/EngineService.swift)

## 文字保护与输出副作用

- 写入目标以当前焦点、PID、可写文本区及选区作为依据。修改范围仅限本次听写在原始选区内写入的文本。键入、鼠标改动、移动光标或切换应用使本次自动写入失效。输入成功时剪贴板保持原值，悬浮模式有非空结果时在完成后复制一次。 [输入写入](../../macos/Sources/ASRDictation/TextInsertion.swift) · [会话完成](../../macos/Sources/ASRDictation/AppController.swift)
- 本地识别和远程校对分别完成。实时服务只接收当前段、受限上下文和术语，会议服务只接收段落 ID、文字和术语。时间、说话人与重叠标记留在本地。候选失效或服务失败时，应保留本地结果。数字与否定保护的当前差距见验收记录。 [纠错传输](../../macos/Sources/DictationCore/CorrectionClient.swift) · [失败记录](../04-testing/03-acceptance-records.md)
