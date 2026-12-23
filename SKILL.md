---
name: asr-tool
description: 使用本地 asr-tool 转写音视频、区分会议说话人，或进行本机实时听写。适用于会议录音、采访、播客、字幕及离线语音转文字。
metadata:
  origin: user
---

# asr-tool

默认用本机转写。用户指定自己的服务器或已配置远程转写时，用 `asr-tool "文件" --server URL` 或已配置的远程 MCP 提交。`ASR_SERVER` 会让 CLI 和 stdio MCP 发送录音，要求本地处理时先在子进程中取消该变量并使用本机 CLI。令牌由环境变量 `ASR_TOKEN` 提供，不输出令牌。远程任务要在同一服务器取稿。

默认输出文本。会议需要检查说话人、时间戳或纠错记录时用 `json`，字幕用 `srt`/`vtt`。

## 选择入口

- 有已接入的 asr-tool MCP 时，先用 `list_transcripts` 或 `list_recordings` 查授权内容。用户只要查稿就直接检索，避免重复转写。找不到目标时说明需要授权哪个文件。
- 直接调用 CLI 时，在本项目根目录优先用 `"$(tools/dev path)/asr-tool"` 运行已构建的版本。其他工作区用 PATH 中的 `asr-tool`。录音和输出路径用引号包住。
- 使用 CLI 或 stdio MCP 无需另起 HTTP 服务。已有的 HTTP MCP 和 stdio 使用同一组工具。不要在聊天中索取服务令牌。

## 使用流程

1. 文件转写使用用户提供的本地音频/视频路径；macOS 用户明确要求麦克风实时听写时使用 `--live`。
2. 普通命令默认在输入文件旁输出 `<输入文件名>.txt`。指定 `-o` 为 `.json`、`.srt` 或 `.vtt` 时自动选择格式，显式 `-f` 优先。文件任务按下节取稿。
3. 若用户指定语言、术语、领域词或字幕格式，映射到对应参数。
   普通命令用简短的 `-p` 提示术语。Qwen 文件任务省略语言时使用中文提示，适合普通话和中文为主混说。英文为主或未知语言显式使用 `auto`，用户要求原文时保留原语言，识别器仍可能把整段话误译。
4. 执行 `asr-tool`，程序在本机自动选定结果；完成后直接交付输出文件，不增加人工校正或选择候选的使用步骤。
5. 除非用户明确要求，不要把长转写全文直接贴进回复。

<a id="mac-本地-qwen-文件任务"></a>

## 本地 Qwen 文件任务

macOS、Windows 和 Linux 都支持 Qwen 文件任务。Windows 和 Linux 用 `asr-tool models plan portable` 检查配置。使用文件任务时，按用户描述选择识别语言。不要根据用户提问的语言猜录音语言。文件版用其目录内的 `asr-file` 代替下表的 `asr-tool`。Qwen 不接收 `-p`。

| 录音场景 | `asr-tool task run FILE` 附加参数 | MCP `submit_file_task` 参数，另传授权的 `recording_id` |
| --- | --- | --- |
| 普通话或中文为主的中英混说 | `--qwen`（省略语言即 `zh`） | `{"qwen":true,"speakers":false,"language":"zh"}` |
| 英文为主或语言未知 | `--qwen -l auto` | `{"qwen":true,"speakers":false,"language":"auto"}` |
| 英文长段夹中文，需要额外核对 | `--qwen -l zh-en` | `{"qwen":true,"speakers":false,"language":"zh-en"}` |
| Apple Silicon 中文会议，需要匿名说话人编号 | `--qwen-meeting -l zh` | `{"qwen_meeting":true,"language":"zh"}` |

Windows 和 Linux 需要发言人时用 `--whisper`，MCP 传 `"speakers":true`。Apple Silicon 需要核对中文会议发言人和事实时，用 `task run FILE --meeting --review`，或给 MCP 传 `qwen_meeting=true`、`check_speakers=true`、`check_facts=true`。检查 `warnings`。按 `speaker_check_paragraph_ids` 和 `fact_paragraph_ids` 回听，不能将 `speaker_checks` 的候选人当作确定归属。

自动识别可能把中文发言写成英文，强制中文也可能误译长段英文。`zh-en` 需要本地双语复核模型。检查 `warnings` 和复核记录（JSON 的 `language_checks`、MCP 的 `language_replacements`）。MCP 的可选字段 `qwen_language_mode` 仅记录识别设置，不能证明实际说了哪种语言。引用交付段落，保留未核实的疑点。

- CLI 保留任务 ID，确认 `task status ID` 为 `succeeded` 后用 `task result ID` 取 JSON，或加 `-f srt`、`-f vtt`。导出失败时不要交付残稿，恢复空间后用原 ID 再取。若任务状态是 `failed` 且错误码为 `result_storage_failed`，稿件未保存，恢复空间后用 `task retry ID` 重试并返回新 ID，Qwen 会复用校验通过的识别窗口。`task cancel ID` 可取消。
- 模型缺失时用 `asr-tool doctor` 检查环境。中断后用 `task list` 查最近的任务，确认 ID 后用 `task resume ID --progress` 恢复。
- 若返回 `incomplete_audio`，先确认录音已完整导出、传输完毕且磁盘空间充足。不要把残缺文件转码后当成完整录音。重新取得完整原音后，若文件内容已变，提交新任务。
- MCP 用 `list_recordings` 查授权 ID，调用 `submit_file_task` 一次，保存返回的 `id`。提交和重试可加唯一的 `request_id`。同一服务内响应丢失时，用原键和原参数重发。服务重启后先找回任务 ID 并重新授权。用 `file_task_status` 查询，状态为 `succeeded` 时用 `read_file_task` 取稿，失败或取消时告知原因。已有稿用 `read_transcript`。按 `next_paragraph` 翻页。引用附上时间与 `document_id#段落编号`，关键事实按权限调用 `read_file_task_audio` 或 `read_transcript_audio` 核听。`speaker_hint` 仅供回听，不据此认定发言人。
- 核对句首的否定、金额或人名时，若听不清开头，在段落取音请求中加 `include_context: true`，前后各多听最多 1.5 秒。不要与 `fact_index` 同传。相邻发言可能来自其他人，引用仍用原段落的时间和编号。

## 命令

```bash
asr-tool <输入文件> [-o <输出文件>] [-l <语言>] [-p <prompt>] [-m <模型目录>] [-f <格式>] [-v]
asr-tool --live [-o <JSONL>] [-p <prompt>] [-m <模型目录>]
asr-tool --live --x-asr [-o <JSONL>]
```

## 参数

| 参数 | 用途 |
|------|------|
| `-o, --output <路径>` | 指定输出文件 |
| `-l, --language <语言>` | 指定语言，如 `zh`、`en`、`ja`、`auto` |
| `-p, --prompt <文本>` | 提供术语、姓名、领域词等识别提示 |
| `-m, --model-dir <目录>` | 指定包含 `ggml-large-v3*.bin` 的模型目录 |
| `-f, --format <格式>` | `text`、`json`、`srt`、`vtt` |
| `-v, --verbose` | 输出详细日志 |
| `--qwen` | 使用 Qwen3-ASR 生成不含说话人标签的原稿 |
| `--qwen-meeting` | Apple Silicon 上增加匿名说话人分析 |
| `--whisper` | 显式使用 Whisper，提供术语时自动选用 |
| `--no-speakers` | 跳过说话人分析，仅转写 |
| `--prepare-models` | 预热原生模型。默认首次使用会自动补齐缺失的模型，严格离线时设置 `ASR_OFFLINE=1` |
| `--live` | 使用 macOS 默认麦克风本地实时转写，输出 JSONL provisional/revision/final 事件 |

## 示例

```bash
asr-tool recording.mp3
asr-tool meeting.m4a -o transcript.txt
asr-tool meeting.mp4 -p "MAP、rolling hours、cycle" -o meeting.json
asr-tool doctor_recording.mp3 -l zh -p "药物名称、检查项目"
asr-tool video.mov -f srt -o subtitles.srt
```

## 输出选择

- Apple Silicon 默认用 Qwen 中文原稿，按段落输出 `text`。需要说话人时选 `--qwen-meeting`，需要诊断信息时用 `json`。
- 文本不显示内部 `[需复核]` 标记；不确定的说话人与重叠发言仍如实标注，诊断分数和原因保留在 JSON。
- 用户要字幕：用 `srt` 或 `vtt`
- 用户要程序处理、时间戳或结构化数据：用 `json`
- 说话人编号只在当前文件内有效，不代表真实姓名，也可能拆分或合并真人。JSON 的 `speaker: null` 表示不确定，`overlap` 表示重叠发言；`needs_review` 的原因见 `review_reasons`。时间对齐失效且全句说话人不一致时保留整句未知，不按插值分配观点。`timing_approximate` 不等于文字错误，token 分数不等于正确率。
- 自动纠错仅通过本地音频重解码；`corrections` 保留变更。不要另用文本模型改写转写内容冒充识别结果。
- `--live` 只使用本机麦克风和本地流式/复核模型；按 `Ctrl-C` 结束。默认实时模型由 `--prepare-models` 一并准备。支持 `--x-asr` 的版本可选中英混说原稿，可用 `models download x-asr` 预热，省略 `-p`、`-m` 和语言选项，跳过复核。相邻非空 final 的后一段带 `join_previous: true` 时直接拼接。
- 说话人标签和通顺文字不代表经过人工核实的事实；引用观点时保留不确定标记。

## 故障处理

- `asr-tool` 不存在：检查可执行文件所在目录是否已加入 `PATH`。若当前 Skill 目录有 `install.sh`，可运行安装脚本。
- `FFmpeg 未安装`：提示用户安装 `ffmpeg`。
- 模型缺失：运行 `asr-tool --prepare-models`（需联网），或复制已准备好的模型目录并传入 `-m`。不要在离线转写中自动运行下载命令。
- 缺少说话人模型时仍可转写，但需向用户说明结果没有说话人标签。
- 原生 Whisper 转写保留原始和音量增强后的两路 PCM，内存约每小时 440MiB；临时 WAV 约每小时 220MiB，此外还需要推理内存。磁盘空间不足时检查临时目录。

## 退出码

- `0`：成功
- `1`：参数错误或文件不存在
- `2`：FFmpeg 缺失
- `3`：模型加载失败
- `4`：转写或输出写入错误
