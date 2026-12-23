# HTTP 转写服务

[快速开始](../../README.zh-CN.md#快速开始) · [Agent 接入](agents.md) · [Docker](platforms.md#docker-部署)

以下示例使用 3.8.0 源码版。工作站安装 asr-tool、uv 和 FFmpeg，笔记本用 curl 就能上传录音并取回稿件。使用 3.4.3 时先[配置访问令牌](#可选的访问令牌)。

## 上传文件

在工作站上启动服务。按 Ctrl-C 停止。

```bash
asr-tool serve
```

在笔记本上[建立 SSH 隧道](#从另一台电脑访问)，另开终端运行下面的命令。使用 HTTPS 反向代理时，把 `base` 换成实际地址，允许 PATCH、WebSocket 和足够长的请求超时。

```bash
base=http://127.0.0.1:8765
asr-tool meeting.mp4 --server "$base" -o meeting.srt
```

只想拿到文字，可直接发一次请求。这个接口兼容 OpenAI 音频转写的常用参数。

```bash
curl --fail-with-body \
  -F file=@meeting.mp4 -F model=auto -F response_format=json \
  "$base/v1/audio/transcriptions"
```

返回 `{"text":"…"}`，响应头 `X-Task-Id` 和 `X-Recording-Id` 可用于下载或删除。`model` 支持 `auto`、`qwen` 和 `whisper-1`（也可写 `whisper`），`response_format` 支持 `json`、`text`、`verbose_json`、`srt` 和 `vtt`。英文录音加 `-F language=en`。`prompt` 用于 Whisper，`temperature` 只接受 0。

## 模型预热和 Python 客户端

连续处理短录音时可以让 Qwen 留在内存里。下面的命令在启动服务时加载快速模型，空闲十分钟后释放。

```bash
asr-tool serve --quality fast --keep-alive 10m --prewarm
```

默认按需加载，每个任务结束后释放。只传 `--keep-alive` 时，第一份录音触发加载。同一服务按顺序处理文件，切换 Qwen 权重或设备时替换旧进程。有效期支持秒、分、小时，最长 24 小时。预热需要受管的 Qwen 模型。模型驻留时间和上传内容的保存期限分开设置。

`GET /v1/health` 返回服务状态、推理是否繁忙、待处理任务数和模型预热状态。`GET /openapi.json` 返回接口定义。

从[渠道产物](install.md#生成渠道文件)中取客户端 wheel，用 Python 3.11 或以上版本运行 `python -m pip install ./asr_tool_client-3.8.0-py3-none-any.whl`。客户端只依赖 HTTPX。示例通过本机端口或 SSH 隧道提交一段录音。

```python
import asyncio
from pathlib import Path
from asr_tool_client import Client


async def main():
    async with Client("http://127.0.0.1:8765") as client:
        print(await client.health())
        job = await client.submit("meeting.m4a", {"language": "auto"})
        result = await client.wait(job["id"])
        if result["state"] != "succeeded":
            raise RuntimeError(result)
        Path("meeting.srt").write_bytes(await client.download(job["id"], "srt"))


asyncio.run(main())
```

短录音也可在同一连接内直接执行 `await client.transcribe("clip.wav", language="auto")`，返回带 `text` 的对象。

## 分片续传与异步任务

长录音建议用 `asr-tool task run meeting.mp4 --server "$base" --progress`。CLI 每次最多传 4 MiB，重跑时根据文件摘要从已收字节继续。自行接入的客户端可以按下面的顺序调用。

| 请求 | 请求内容和响应 |
| --- | --- |
| `GET /v1/limits` | 单文件字节上限、总容量、保留秒数和任务上限 |
| `POST /v1/uploads` | JSON 包含 `name`、`size`（字节）和可选的 `sha256`（小写十六进制）。返回 `recording_id`、`offset` 和 `ready`。服务器只取扩展名 |
| `GET /v1/uploads/{id}` | 查询偏移量。连接中断后从 `offset` 指向的字节继续上传 |
| `PATCH /v1/uploads/{id}` | 请求头 `Upload-Offset` 填当前偏移量，请求体为二进制文件片段。最后一段校验摘要和音轨，通过后 `ready` 为真 |
| `POST /v1/tasks` | `{"recording_id":"…","mode":"qwen"}`，返回任务 `id`。可提供 `Idempotency-Key` 防止重复提交 |
| `GET /v1/tasks` | 列出当前客户端可见的任务。按下文的[接口](#接口)查询、取消、重试、搜索和回听 |
| `GET /v1/tasks/{id}/download?format=json` | 成功后取回完整原稿。也可选 `txt`、`srt`、`vtt` |
| `DELETE /v1/uploads/{id}` | 删除这份上传及其所有任务和结果。先取消仍在运行或排队的任务 |

偏移冲突返回 409，超出单文件上限返回 413，无法读取音轨返回 415，摘要不一致返回 422 并归零，存储空间不足返回 507。

### 存储与排队

`asr-tool serve` 默认接收上传。`--uploads` 可指定专用目录，Unix 下已有目录须归当前用户所有且权限为 0700。开发构建默认使用 `build/user-data/uploads`。每个目录只启动一个服务进程。

默认单文件 2048 MiB，共可存 8192 MiB 音频，同时运行和排队最多 32 项。可用 `--max-upload-mib`、`--quota-mib`、`--queue-limit` 修改。给临时文件、识别中间结果和模型另留空间。

上传和任务结束后默认保留 24 小时，`--ttl` 以秒计。服务启动时和运行期间定期清理，活动任务保留。沿用同一目录和访问配置重启后可以继续取稿，中断任务可以重试。

### 实时转写

`asr-tool --live --server "$base"` 在客户端通过 FFmpeg 采音，Windows 另传 `--input-device` 指定 DirectShow 麦克风。也可回放文件。

```bash
ffmpeg -v error -i meeting.mp4 -ac 1 -ar 16000 -f s16le - | \
  asr-tool --live --pcm-stdin --server "$base"
```

连接 `/v1/audio/stream`，收到 `run_start` 后发送 16 kHz、单声道、有符号 16 位小端 PCM 二进制帧，每帧最多 64 KiB。最后发文本 `end`。服务端用 X-ASR 返回 JSON 事件，按 `utterance_id` 更新临时结果，收到 `final` 后定稿，以 `run_end` 结束。实时连接不创建文件任务。推理忙时返回 WebSocket 1013，30 秒没有新帧或连续使用 4 小时会断开。

## 共享服务器上已有的录音

指定 `--audio`、`--inbox`、`--task` 或已有稿件时，服务只开放授权内容，关闭上传和实时流。

Windows 见 [PowerShell 示例](platforms.md#windows-听写预览)。在 Apple Silicon Mac 上按[构建说明](../04-testing/development.md)运行 `tools/dev build`，Linux 按[服务构建说明](platforms.md#linux-服务)设置 PATH 并跳过下面第一行。准备好 uv、FFmpeg 和一份中文录音。下面在同一个终端启动、调用和停止服务，替换示例文件名即可。

```bash
export PATH="$(tools/dev path):$PATH"
asr-tool serve --port 8765 --audio "$PWD/datasets/会议.m4a" &
asr_pid=$!
```

看到 Uvicorn 启动提示后再发请求。所有连接到这个实例的客户端共享这组文件和任务。只读服务可以传 `--read-only "$PWD/datasets/meeting.json"`。

## 从请求到结果

以下命令只需要 curl 和 Python 3。定义一个请求函数，先确认授权列表。

```bash
base=http://127.0.0.1:8765
asr_request() {
  curl --fail-with-body "$@"
}
asr_request "$base/v1/recordings"
```

只传入一份 `--audio` 时，返回的 `recording_id` 为 `"1"`。使用 `--inbox` 时，请从列表复制对应 ID。请求只接受已授权的 ID，音频保存在服务所在的机器上。

```bash
key=$(openssl rand -hex 16)
task_id=$(asr_request "$base/v1/tasks" \
  -H 'Content-Type: application/json' -H "Idempotency-Key: $key" \
  -d '{"recording_id":"1","mode":"native","language":"zh"}' |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
echo "$task_id"
asr_request "$base/v1/tasks/$task_id"
```

返回 `queued` 或 `running` 时，重复查询状态即可。看到 `succeeded` 后读取结果。若返回 `failed`，查看 `error_code`。模型下载失败时还有 [`reason` 和 `hint`](cli.md#排查下载失败)。同步转写接口会返回 HTTP 422，`error` 内包含任务 ID 和失败原因。任务运行中关闭 HTTP 客户端，服务仍会继续处理。

```bash
asr_request "$base/v1/tasks/$task_id/result"
asr_request -G "$base/v1/tasks/$task_id/result" --data-urlencode "query=预算"
asr_request "$base/v1/tasks/$task_id/subtitles?format=vtt" -o meeting.vtt
asr_request "$base/v1/tasks/$task_id/audio?recording_id=1&paragraph_id=0" -o first.wav
```

结果按段落分页。每页最多 20 段。若返回的 `next_paragraph` 为 20，下一次请求加 `?start=20`。搜索时翻页保留相同的 `query`。要导出完整 JSON，在服务所在主机的同一任务库执行 `asr-tool task result "$task_id"`。

提交或重试时建议用 `Idempotency-Key`。响应丢失时用原键重发相同请求，服务返回已有任务的最新状态。换录音、换参数或主动发起下一次重试时请换键。共享已有录音时，服务进程和它的 MCP 客户端共用最近 1024 个成功提交的键，重启后失效。键长 1 到 128 个字符，可用英文字母、数字和 `._:-`。重启后先用 `asr-tool task list` 查找已有任务。

## 接口

| 请求 | 用途 |
| --- | --- |
| `GET /v1/recordings` | 列出授权录音和 ID |
| `POST /v1/tasks` | 提交已授权的录音，返回 HTTP 202 和任务状态 |
| `GET /v1/tasks/{id}` | 查询状态 |
| `GET /v1/tasks/{id}/result` | 读取成稿，支持 `start` 和 `query` |
| `POST /v1/tasks/{id}/cancel` | 取消任务 |
| `POST /v1/tasks/{id}/retry` | 重试并返回新任务 ID，符合条件时复用已完成的 Qwen 窗口 |
| `GET /v1/tasks/{id}/subtitles` | 下载字幕，`format=srt`（默认）或 `format=vtt` |
| `GET /v1/tasks/{id}/audio` | 取回指定段落的 WAV |
| `GET /v1/transcripts` | 列出启动时授权的已保存稿件 |
| `GET /v1/transcripts/{document_id}` | 按页读取或搜索已保存的稿件 |
| `GET /v1/transcripts/{document_id}/audio` | 取回已保存稿件对应的段落 WAV |

两个原音接口都要求另行授权录音并通过指纹核对。传 `recording_id` 和稿件中的 `paragraph_id`。可加 `include_context=true` 听上下文，或传从 0 开始的 `fact_index` 听某处事实分歧。

提交请求必填字符串 `recording_id`。三端都支持 `qwen`、`native` 和 `native-meeting`，分别用于 Qwen 原稿、Whisper 原稿和 Whisper 多人会议。省略 `mode` 时沿用本机 CLI 的选型。Apple Silicon 还支持 `qwen-meeting`。`language` 可选 `zh`、`en`、`auto`，普通 Qwen 原稿还可选 `zh-en`。Qwen 默认中文，原生 Whisper 默认自动识别。Apple Silicon 上 Qwen 的 `check_facts: true` 会增加一次 Whisper 复核。中文会议可同时提交 `{"recording_id":"1","mode":"qwen-meeting","check_facts":true,"check_speakers":true}`，用 OpenMOSS 核对说话人。先检查 `warnings`，再按 `speaker_check_paragraph_ids` 和 `fact_paragraph_ids` 查找待核听段落。

同一任务库同时执行一个转写任务。令牌无效返回 401，未开放的接口或未知任务 ID 返回 404，参数格式错误返回 400，任务忙或结果尚未就绪等工具错误返回 409。提交 JSON 上限为 4 KiB。共享已有录音的服务重启后，已有任务需用 `--task TASK_ID` 重新授权。

## 从 Agent 连接

按客户端选择一条命令。连接后调用 `list_recordings` 或 `list_transcripts`。[工具参数与取稿流程](agents.md#agent-如何取稿)

```bash
codex mcp add asr-http --url http://127.0.0.1:8765/mcp
claude mcp add --scope local --transport http asr-http http://127.0.0.1:8765/mcp
```

## 可选的访问令牌

3.8.0 默认不要求令牌。能连接到同一上传服务的客户端可以查看和删除彼此的任务。需要区分用户时，在启动前设置 `ASR_HTTP_TOKEN`。3.4.3 必须设置这个变量。

```bash
export ASR_HTTP_TOKEN="$(openssl rand -hex 32)"
asr-tool serve
```

令牌至少 32 个可打印 ASCII 字符，不含空格。3.8.0 也可用 `asr-tool serve --init-token` 生成令牌。通过安全渠道将它交给客户端，在客户端设置同值的 `ASR_TOKEN`。

- CLI 和远程 stdio MCP 读取 `ASR_TOKEN`。Codex 在 `[mcp_servers.asr-remote]` 下加 `env_vars = ["ASR_TOKEN"]`，Claude Code 从启动它的终端继承变量。
- curl 请求加 `-H "Authorization: Bearer $ASR_TOKEN"`。WebSocket 握手使用同一请求头。Python 客户端传 `Client(base, token)`。Docker 直接运行时加 `-e ASR_HTTP_TOKEN`，Compose 自动读取该变量。
- 直接连接 HTTP MCP 时，用下面的命令注册。启动 Agent 的进程需要能读到 `ASR_TOKEN`。

```bash
codex mcp add asr-http --url http://127.0.0.1:8765/mcp --bearer-token-env-var ASR_TOKEN
claude mcp add --scope local --transport http asr-http http://127.0.0.1:8765/mcp \
  --header 'Authorization: Bearer ${ASR_TOKEN}'
```

上传服务还支持用空格分隔的 `ASR_EXTRA_TOKENS`。只设置额外令牌也会启用鉴权。每个令牌有独立的录音、任务和配额，共用推理设备。无令牌模式有单独的存储目录。切换令牌后，旧文件仍按原有清理机制到期删除。

## 从另一台电脑访问

默认监听 `127.0.0.1`。有 SSH 访问权限时，在客户端建立隧道，把 `user@mac-host` 换成运行服务的账号和主机名。

```bash
ssh -N -L 8765:127.0.0.1:8765 user@mac-host
```

保持隧道运行。在客户端另一个终端沿用上面的请求地址。上传模式下，客户端可直接提交本机音视频。共享已有录音时，客户端通过服务器给出的 ID 选择文件。如果客户端已有本地服务占用 8765，可将隧道的第一个端口改为 8766，并相应调整客户端地址。

## 停止

先确认转写已完成。停止服务会终止它仍在运行的工作进程。回到启动服务的终端执行以下命令。前台启动时也可按 Ctrl-C。

```bash
kill "$asr_pid"
```
