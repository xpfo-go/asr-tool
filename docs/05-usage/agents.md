# Codex 和 Claude Code 接入指南

[快速开始](../../README.md#快速开始) · [HTTP 服务](http.md) · [CLI](cli.md) · [MCP 数据格式](../03-design/01-runtime-contracts.md#mcp-读取稿件)

## 选择 Skill 还是 MCP

Skill 告诉 Codex 或 Claude Code 如何调用本机 CLI 转写文件。macOS、Windows 和 Linux 都可以使用。Agent 能读哪些文件，取决于终端和工作区权限。

在 macOS、Windows 或 Linux 上启动 MCP 服务后，可以指定允许访问的录音，让 Agent 查进度、搜索原话或回听片段。其他电脑也可以[连接远程 MCP 服务](http.md#从另一台电脑访问)。MCP 的授权只约束 MCP 工具，Agent 的终端权限由客户端单独管理。

## 安装和更新 Skill

Windows 下 Codex、Claude Code 和 Hermes 通过 PATH 访问同一份 CLI。升级到 3.4.3 的[独立安装目录](platforms.md#windows-安装和升级)后，重启客户端。如果 MCP 配置里写了可执行文件的完整路径，也要改成新路径。

在仓库根目录先运行 `tools/dev build`。项目级安装只在当前仓库为选定客户端链接 [SKILL.md](../../SKILL.md) 和[示例](skill/examples.md)，源码更新后重开会话即可。

| 使用范围 | 命令 |
| --- | --- |
| 当前项目的 Codex | `tools/dev skill codex` |
| 当前项目的 Claude Code | `tools/dev skill claude` |
| 当前项目的两个客户端 | `tools/dev skill codex claude` |

跨项目使用时，下载 [GitHub Releases](https://github.com/xpfo-go/asr-tool/releases/latest) 中的 `install.sh`，在下载目录任选一条命令。脚本获取公开版的 CLI 和 Skill，检查 FFmpeg 和命令搜索路径。

```bash
bash install.sh --codex
bash install.sh --claude
bash install.sh --both
bash install.sh --cli-only
```

执行 `asr-tool --version` 确认当前终端使用的版本。若要使用源码构建的 MCP 或 HTTP 功能，先执行 `export PATH="$(tools/dev path):$PATH"`，再用 `asr-tool mcp --help` 检查环境。

从 3.5.0 起，安装脚本共用一次 `asr-tool-skill.zip` 下载。新装 Skill 无需 Git。压缩包包含英文入口、[中文说明](skill/transcription.zh-CN.md)和使用示例。原先克隆的仓库在升级时会检查未提交的改动，并保留备份。手动编辑过的 Skill 需要先另存。

重复执行安装命令可升级。3.5.0 的 `bash install.sh --uninstall` 按清单移除本次安装的 CLI 和 Skill，保留用户改动、旧版备份、模型和稿件。已注册的 MCP 先用下方命令移除。

## 一条命令注册 MCP

3.5.0 起可直接管理客户端。以下示例只共享一份录音。

```bash
asr-tool mcp install codex --audio meeting.m4a
asr-tool mcp status
asr-tool mcp remove codex
```

把 `codex` 换成 `claude` 即可在当前项目注册 Claude Code。Codex 使用用户级配置。可用 `--task TASK_ID` 共享已有任务，或用 `--inbox DIR` 共享目录中现有和后续添加的录音。省略授权参数会创建专用空目录并显示位置。修改范围时先移除再注册，关闭旧会话后重开客户端。

## 引用已有任务

已授权的稿件用 `read_file_task` 的 `query` 查询并引用段落 ID、时间和原文。3.6.0 本机 MCP 同时持有录音和任务权限时，`submit_file_task` 可设 `reuse=true`，有匹配的成功任务就直接返回。仅共享录音不会开放同名文件的历史稿件。`request_id` 用于原请求重发，和 `reuse` 分开使用。

## 录音在客户端，模型在服务器

[启动上传服务并建立 SSH 隧道](http.md#从另一台电脑访问)后，把示例中的文件名换成实际路径，选择一个客户端注册。以下命令使用 3.8.0。

```bash
codex mcp add asr-remote -- "$(command -v asr-tool)" mcp --server http://127.0.0.1:8765 --audio "$PWD/meeting.mp4"
claude mcp add --scope local --transport stdio asr-remote -- "$(command -v asr-tool)" mcp --server http://127.0.0.1:8765 --audio "$PWD/meeting.mp4"
```

使用 3.4.3 或启用鉴权时，参见[访问令牌配置](http.md#可选的访问令牌)。

`list_recordings` 列出本机授权文件，`submit_file_task` 才上传所选录音。`read_file_task` 读取远程稿件，`read_file_task_audio` 用指纹匹配本机原音，再由本机 FFmpeg 截取片段。可换成 `--inbox DIR` 授权目录，省略文件、目录和任务时使用 `ASR_INBOX` 或用户目录下的 `asr-inbox`。重新连接时用 `--task TASK_ID` 授权已有任务。

直接连接服务器的 `/mcp` 可处理已经传到服务器的文件。要让 Agent 选取笔记本上的文件，用上面的 stdio 配置。

## 注册本机 MCP

以下示例使用 Bash。Windows 也可以用 [PowerShell 注册](platforms.md#powershell-接入-agent)。先准备 uv 和 FFmpeg，确保 `asr-tool` 在 PATH 中。stdio 模式下，客户端在连接时启动子进程。直接在终端运行 `asr-tool mcp` 并传入文件后，它会等待 MCP 消息，终端不会显示聊天界面。

**先确定允许读取的内容**。下面以一份录音为例，录音和文件夹需要已存在。执行前换成实际文件名。注册命令使用绝对路径，切换工作目录后仍可使用。

```bash
asr="$(command -v asr-tool)"
"$asr" mcp --help
audio="$PWD/datasets/会议.m4a"
```

**Codex** 的注册会写入当前用户配置，其他项目也可能使用此服务。只想在特定项目使用时，注意控制授权范围。

```bash
codex mcp add asr -- "$asr" mcp --audio "$audio"
codex mcp get asr
```

**Claude Code** 的 `local` 配置只对当前用户和项目生效。

```bash
claude mcp add --scope local --transport stdio asr -- "$asr" mcp --audio "$audio"
claude mcp get asr
```

重开会话，请 Agent「调用 list_recordings，告诉我能看到哪些录音，先不转写」。能列出文件说明服务可用。模型会在第一次转写时自动准备。要提前下载默认模型，Apple Silicon 用 `"$asr" models download transcription`，Windows 和 Linux 用 `asr-tool models download portable`，需要 Whisper 说话人分析时用 `asr-tool models download native-meeting`。

## 只读查稿和多文件授权

替换注册命令中 `mcp` 后面的参数即可。更改配置前先移除同名服务。

| 想开放的内容 | 参数 |
| --- | --- |
| 已保存的 JSON，只查文字 | `--read-only "$PWD/datasets/meeting.json"` |
| 已保存的 JSON 和对应原音，只查稿和回听 | `--read-only "$PWD/datasets/meeting.json" --audio "$audio"` |
| 两份可提交的录音 | `--audio "$audio" --audio "$PWD/datasets/second.wav"` |
| 专用录音目录 | `--inbox "$PWD/datasets/inbox"` |
| 已有任务及其重试 | `--task TASK_ID` |

`--inbox` 每次列举时刷新。目录顶层现有和以后加入的常见音视频都可提交。隐藏文件、子目录、符号链接不参与。将完整录音移入目录后再让 Agent 列举，按返回的 ID 调用。移出原音后，已生成的任务和稿件仍可在获授权的会话中查询。

`--read-only` 需要 JSON，禁止提交和重试。普通 `--audio` 允许新建转写任务。只授权稿件时，Agent 仍能读到文字。远程 Agent 有可能将工具返回的内容发给它使用的模型服务。

## Agent 如何取稿

1. 已有 JSON 时用 `list_transcripts` 取 `document_id`，再调用 `read_transcript`。查指定内容可传 `query`。
2. 新录音先调 `list_recordings`。选择对应的 `recording_id`，调用一次 `submit_file_task`。三个平台都可以传 `"qwen":true` 生成中文原稿。英文为主加 `"language":"auto"`，Apple Silicon 上的匿名说话人加 `"qwen_meeting":true`。指定 `"qwen":false`、单独指定 `"speakers":true` 或提供非空 `prompt` 时使用 Whisper。下面的 ID 以实际列表为准。

```json
{"recording_id":"1"}
```

3. 保存返回的 `id`，用 `file_task_status` 间隔查询。状态为 `succeeded` 后调用 `read_file_task`。一页最多 20 段，下一页把 `next_paragraph` 作为 `start`。字幕用 `read_file_task_subtitles`。
   需要核对中文会议时，提交参数加 `"qwen_meeting":true,"check_speakers":true,"check_facts":true`。检查 `warnings` 和 `speaker_check_model`。从 `speaker_check_paragraph_ids`、`fact_paragraph_ids` 找到待听段落。候选人不能作为署名依据。

4. 需要引用时附上时间和 `document_id#段落编号`。已授权原音时，可用 `read_file_task_audio` 或 `read_transcript_audio` 核对。取消用 `cancel_file_task`，重试用 `retry_file_task` 并保存新 ID。

`submit_file_task` 和 `retry_file_task` 可以传 `request_id`。响应丢失时，用同一键和参数重新调用，可取回同一任务。新操作用新键。[键的有效期和范围](http.md#从请求到结果)

**会话结束**时，stdio 服务会停止其仍在执行的任务。已保存任务由同一任务库保留。重新连接后用 `--task` 明确授权已有任务。长时间运行或多个客户端共用时可选 [HTTP 服务](http.md)。

## 取消授权

从对应客户端移除配置后，关闭已连接的会话。已保存的转写结果会保留。

```bash
codex mcp remove asr
claude mcp remove --scope local asr
```

## 模型下载失败时

[3.10.0 安装脚本](install.md#使用-3100-安装脚本)默认在首次本机转写时下载缺少的文件。需要离线使用时，安装时加 `--download-models`。用远程服务时由服务器下载。

3.8.0 的文件任务失败后，Agent 可以通过 `file_task_status` 或 `asr-tool task status TASK_ID` 读取 `error_code`、`reason` 和 `hint`。例如，`model_download_failed` 表示下载失败，`offline_cache_miss` 表示离线时缺少可用的模型或运行环境。完整列表见[模型排查](cli.md#排查下载失败)。

本机任务可以先运行 `asr-tool doctor --json`。远程任务要在服务器上排查。解决后，通过 `retry_file_task` 或 `asr-tool task retry TASK_ID` 重试并保存新 ID。

## 模型什么时候占用内存

下载把权重存入共享缓存。加载指推理进程把模型放进内存。多个入口可以复用磁盘上的权重，各推理进程分别占用内存。

| 入口 | 空闲时 | 什么时候释放识别模型 |
| --- | --- | --- |
| Skill、单次 CLI、CLI 文件任务 | 无常驻 ASR 服务 | 文件处理完成或取消，推理进程退出 |
| stdio MCP | 连接期间有 Python 服务 | 每个文件任务结束后。查稿、查询状态、按段取音无需加载 ASR |
| HTTP 与 HTTP MCP | 持续监听，默认收到文件才加载模型 | 默认在任务结束后释放。3.7.0 上传服务可[预热并设置空闲时间](http.md#模型预热和-python-客户端) |
| 批量转写 | 默认逐个文件加载，3.7.0 可用 `--keep-alive 10m` 复用 Qwen | 空闲到期或批处理退出时释放 |
| 实时 CLI `--live` | 只在命令运行期间保留流式模型和所选复核模型 | Ctrl-C 结束进程后 |
| 文件转写 App | 打开窗口、阅读和回听无需常驻 ASR | 文件处理结束后 |
| 听写 App | 引擎加载所选模型，等待下一次按键。收起菜单仍在后台运行 | 退出应用或切换引擎时。松开听写快捷键仅结束本次采音 |
| 实时翻译管道 | 所选方向的翻译进程随管道运行 | 上游结束并处理完剩余译文后 |

以上描述项目自身的进程。另行启动的 Ollama 等服务由各自的运行配置决定。
