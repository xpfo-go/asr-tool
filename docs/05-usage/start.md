# From a recording to a transcript

[English home](../../README.md) · [中文指南](cli.md) · [Agent examples](skill/examples.md)

## Install or upgrade

Download [the installer](https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh) and run it with Bash. Use Python 3.11 or newer, [uv](https://docs.astral.sh/uv/getting-started/installation/) and FFmpeg including ffprobe. Use Git Bash on Windows. The installer from 3.5.0 onward checks each download and installs one CLI for all selected clients. A fresh Skill install needs no Git.

```bash
bash install.sh --both
asr-tool --version
```

Choose `--codex`, `--claude` or `--cli-only` for a smaller install. Run the same command to upgrade. Restart the client after changing a Skill. Use `bash install.sh --uninstall` with the 3.5.0 installer to remove managed files. Local edits, model caches, task history and recordings stay in place.

## Local CLI

The setup and client management commands below require 3.5.0. In a checkout, run `tools/dev build` and add the directory printed by `tools/dev path` to PATH.

```bash
asr-tool setup --dry-run
asr-tool setup
asr-tool doctor --human
asr-tool meeting.m4a -l auto -o meeting.srt
```

The preview shows disk space and missing weights. For offline use, prepare once while connected. Check with `asr-tool setup --offline`. Run `asr-tool doctor --json` in scripts. An exit code of 3 means the selected profile needs attention. Set `ASR_UI_LANGUAGE=en` or `zh` for the interface. Use `-l` for the language in the recording.

For more than one output, save a task and reuse its ID. Pick new output names before redirecting.

```bash
asr-tool task run meeting.m4a -l auto --progress
asr-tool task result TASK_ID -f txt > meeting.txt
asr-tool task result TASK_ID -f vtt > meeting.vtt
```

## Codex and Claude Code

A Skill uses the CLI from your shell. MCP lets you specify exactly which recordings the client can use. Register one client from the project directory.

```bash
asr-tool mcp install codex --audio meeting.m4a
asr-tool mcp status
asr-tool mcp remove codex
```

Substitute `claude` for a project-local Claude Code registration. Codex stores the registration in its user configuration. Use `--task TASK_ID` for a saved task or `--inbox DIR` to include current and future media files in one directory. Without a grant the installer creates an empty inbox and prints its path. Restart the client after adding or removing access. To end an active session, close it as well.

## HTTP

On the machine running the models, generate a random token and start the server.

```bash
export ASR_HTTP_TOKEN="$(openssl rand -hex 32)"
asr-tool serve
```

In a second terminal set `ASR_TOKEN` to the same value. For a remote machine, forward port 8765 through SSH or use an HTTPS reverse proxy. The client only needs curl.

```bash
curl --fail-with-body -H "Authorization: Bearer $ASR_TOKEN" \\
  -F file=@meeting.m4a -F model=auto -F response_format=srt \\
  http://127.0.0.1:8765/v1/audio/transcriptions
```

For long recordings use `asr-tool task run meeting.m4a --server http://127.0.0.1:8765 --progress`. Repeating an interrupted upload resumes from the last accepted byte.

## Saved tasks and batches

With 3.6.0, add `--save` to keep a local task. A single recording otherwise leaves only the requested files. To keep a batch out of history, use `--no-history`.

```bash
asr-tool meeting.wav --save -l auto --formats txt,json,srt
asr-tool history
asr-tool search Friday --task last --json
asr-tool replay last --at 00:02.720 -o excerpt.wav
asr-tool export last --vtt -o review.vtt
asr-tool batch recordings --recursive --resume
asr-tool batch inbox --watch --scene subtitles
```

Replace `last` with a unique ID prefix of six or more characters. Search returns the original passage, paragraph IDs and timestamps. Replay verifies the original recording. Batch jobs run serially and reuse matching saved transcripts. Use `--force` with a fresh output directory to run recognition again.

## Model selection and reuse

With 3.7.0, inspect the default route, then time a recording with cached models. The timing includes process startup. The benchmark discards the transcript.

```bash
asr-tool plan
asr-tool setup --quality fast
asr-tool plan --quality fast --benchmark meeting.wav
asr-tool models inventory
asr-tool batch recordings --quality fast --keep-alive 10m --formats txt,srt
```

For ordinary files, `fast` selects Qwen 0.6B and skips the extra alignment pass on Mac. `accurate` prefers 1.7B. On Windows and Linux this can favor CPU over a smaller GPU model. The default `auto` favors available acceleration and adapts to memory pressure. Use `auto` or `accurate` for meeting review or `-l zh-en`.

Batch and upload servers load models on demand by default. Set `--keep-alive` to reuse a Qwen worker between files. It exits when idle or when the owner exits. To load the first model before accepting uploads, add `--prewarm`.

```bash
export ASR_HTTP_TOKEN="$(asr-tool serve --init-token)"
asr-tool serve --quality fast --keep-alive 10m --prewarm
```

## Python client

Install the standalone 3.7.0 client wheel with `python -m pip install ./asr_tool_client-3.7.0-py3-none-any.whl`. Set `ASR_TOKEN` to the server token in the client shell. Use HTTPS for a remote host or forward the port over SSH.

```python
import asyncio
import os
from asr_tool_client import Client


async def main():
    async with Client("http://127.0.0.1:8765", os.environ["ASR_TOKEN"]) as client:
        print(await client.health())
        result = await client.transcribe("clip.wav", language="auto")
        print(result["text"])


asyncio.run(main())
```

Use [submit, wait and download](http.md#模型预热和-python-客户端) for resumable uploads. The upload service exposes `/v1/health` and `/openapi.json` with the same bearer token.
