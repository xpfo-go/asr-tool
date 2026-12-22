# 通过 HTTP 使用本机转写

[快速开始](../../README.md#快速开始) · [Agent 接入](agents.md) · [模型与缓存](cli.md#模型)

在 macOS、Windows 或 Linux 上运行转写服务，脚本通过 JSON API 调用，Codex 和 Claude Code 通过 Streamable HTTP MCP 调用。服务持有录音授权，任务按需启动推理。适合个人自动化和同一用户的多个客户端。

## 启动

Windows 见 [PowerShell 示例](platforms.md#windows-听写预览)。在 Apple Silicon Mac 上按[构建说明](../04-testing/development.md)运行 `tools/dev build`，Linux 按[服务构建说明](platforms.md#linux-服务)设置 PATH 并跳过下面第一行。准备好 uv、FFmpeg 和一份中文录音。下面在同一个终端启动、调用和停止服务，替换示例文件名即可。

```bash
export PATH="$(tools/dev path):$PATH"
export ASR_HTTP_TOKEN="$(openssl rand -hex 32)"
asr-tool serve --port 8765 --audio "$PWD/datasets/会议.m4a" &
asr_pid=$!
```

看到 Uvicorn 启动提示后再发请求。使用已有令牌时，至少需要 32 个无空格的可打印 ASCII 字符。客户端和服务要使用同一个值。需要轮换时停止进程，用新令牌重启。不要把令牌写进项目配置、截图或聊天记录。

每个服务实例有一组授权，持有令牌的客户端共享这组文件、任务和操作权限。需要不同权限时，分别使用不同端口和令牌启动。只读服务可以传 `--read-only "$PWD/datasets/meeting.json"`。

## 从请求到结果

以下命令只需要 curl 和 Python 3。定义一个请求函数，先确认授权列表。

```bash
base=http://127.0.0.1:8765
asr_request() {
  curl -fsS -H "Authorization: Bearer $ASR_HTTP_TOKEN" "$@"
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

返回 `queued` 或 `running` 时，重复查询状态即可。看到 `succeeded` 后读取结果。若返回 `failed`，查看 `error_code`。任务运行中关闭 HTTP 客户端，服务仍会继续处理。

```bash
asr_request "$base/v1/tasks/$task_id/result"
asr_request -G "$base/v1/tasks/$task_id/result" --data-urlencode "query=预算"
asr_request "$base/v1/tasks/$task_id/subtitles?format=vtt" -o meeting.vtt
asr_request "$base/v1/tasks/$task_id/audio?recording_id=1&paragraph_id=0" -o first.wav
```

结果按段落分页。每页最多 20 段。若返回的 `next_paragraph` 为 20，下一次请求加 `?start=20`。搜索时翻页保留相同的 `query`。要导出完整 JSON，在服务所在主机的同一任务库执行 `asr-tool task result "$task_id"`。

提交或重试时建议用 `Idempotency-Key`。响应丢失时用原键重发相同请求，服务返回已有任务的最新状态。换录音、换参数或主动发起下一次重试时请换键。每个服务进程和它的 MCP 客户端共用最近 1024 个成功提交的键，重启后失效。键长 1 到 128 个字符，可用英文字母、数字和 `._:-`。重启后先用 `asr-tool task list` 查找已有任务。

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

同一任务库同时执行一个转写任务。令牌无效返回 401，未开放的接口或未知任务 ID 返回 404，参数格式错误返回 400，任务忙或结果尚未就绪等工具错误返回 409。提交 JSON 上限为 4 KiB。服务重启后，已有任务需用 `--task TASK_ID` 重新授权。

## 从 Agent 连接

在已设置相同 `ASR_HTTP_TOKEN` 的终端，按客户端选择一条命令。Claude Code 命令用单引号保留环境变量占位符。启动 Agent 的进程也要能读到令牌。

```bash
codex mcp add asr-http --url http://127.0.0.1:8765/mcp --bearer-token-env-var ASR_HTTP_TOKEN
claude mcp add --scope local --transport http asr-http http://127.0.0.1:8765/mcp \
  --header 'Authorization: Bearer ${ASR_HTTP_TOKEN}'
```

连接后调用 `list_recordings` 或 `list_transcripts`。[工具参数与取稿流程](agents.md#agent-如何取稿)

## 从另一台电脑访问

服务只绑定 `127.0.0.1`。有 SSH 访问权限时，在客户端建立隧道，把 `user@mac-host` 换成运行服务的账号和主机名。

```bash
ssh -N -L 8765:127.0.0.1:8765 user@mac-host
```

保持隧道运行。在客户端另一个终端设置与服务器相同的令牌，沿用上面的请求地址。识别读取服务器上的文件，HTTP 接口不接收录音上传。如果客户端已有本地服务占用 8765，可将隧道的第一个端口改为 8766，并相应调整客户端地址。

## 停止

先确认转写已完成。停止服务会终止它仍在运行的工作进程。回到启动服务的终端执行以下命令。前台启动时也可按 Ctrl-C。

```bash
kill "$asr_pid"
unset ASR_HTTP_TOKEN
```
