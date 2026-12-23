<h1 align="center">
  <img src="assets/asr-tool.svg" alt="asr-tool · Local speech recognition for people and agents" width="100%">
</h1>

Transcribe recordings and videos locally. Export text or subtitles, dictate into a Mac app, or ask Codex and Claude Code to find a passage in a meeting.

[中文](../../README.md) · [Quick start](#quick-start) · [Benchmark](#benchmark) · [Download](https://github.com/xpfo-go/asr-tool/releases/latest) · [Documentation](../Index.md) · [Contributing](../09-contributing/CONTRIBUTING.md)

## About

On macOS, Windows and Linux, the CLI, MCP server and HTTP API share saved tasks. You can transcribe a meeting in the terminal, then ask an agent for the exact wording and timestamp of a decision. Searching a saved transcript does not reload the speech model.

Recognition runs locally by default. You can also send a recording to your own server. The apps and CLI share a model cache and download missing files on first use. An agent receives the text or audio it requests.

## Platforms and hardware

[Download 3.4.2](https://github.com/xpfo-go/asr-tool/releases/tag/v3.4.2) · [Release notes](../releases/v3.4.2.md) · [Windows and Linux setup](platforms.md)

| Platform | File transcription | Desktop apps | CLI, Skills, MCP and HTTP |
| --- | --- | --- | --- |
| macOS on Apple Silicon | Qwen3-ASR 1.7B via MLX, Whisper via Metal | [Transcription and dictation](#5-macos-apps) | Yes |
| Windows x86-64 | Qwen3-ASR via Transformers, Whisper | [Tray dictation preview](platforms.md#windows-听写预览) | Yes |
| Linux x86-64 and ARM64 | Qwen3-ASR via Transformers, Whisper | None | Yes, including [Docker](platforms.md#docker-部署) |

On Windows and Linux, `asr-tool models plan portable` shows which Qwen model and device fit the current memory budget. The default tries CUDA, then CPU, then Whisper if Qwen does not fit. Use `--whisper` for speaker labels. Run `asr-tool hardware` to see the devices available to Whisper.

## Quick start

### 1. Codex and Claude Code Skills

Install Git, Python 3 and [uv](https://docs.astral.sh/uv/getting-started/installation/). On Linux ARM64, [build from source or use Docker](platforms.md#linux-服务). On other supported platforms, run the installer in your terminal (Git Bash on Windows) and select your client. Open a new terminal and check `asr-tool --version`.

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh | bash
```

To install just the CLI, download [install.sh](https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh) and run `bash install.sh --cli-only`.

<details>
<summary>Build from source on Apple Silicon</summary>

Install the Xcode command line tools, Git and Python 3. Run the following commands from the source directory. Skip the last line if you only need the CLI or server.

```bash
brew install cmake ffmpeg uv
tools/dev build
export PATH="$(tools/dev path):$PATH"
tools/dev skill codex claude
```

</details>

In a new session, try `$asr-tool Transcribe datasets/meeting.m4a` in Codex or `/asr-tool Transcribe datasets/meeting.m4a` in Claude Code.

### 2. Local MCP

Install uv and FFmpeg. See the [PowerShell examples](platforms.md#windows-听写预览) for Windows. Create a dedicated inbox and choose the registration command for your client. Media files added to this directory will also be available to the client. Replace `--inbox` and its directory with `--audio "$PWD/datasets/meeting.m4a"` to authorize one file.

```bash
mkdir -p datasets/inbox
asr-tool mcp --help
codex mcp add asr -- "$(command -v asr-tool)" mcp --inbox "$PWD/datasets/inbox"
claude mcp add --scope local --transport stdio asr -- "$(command -v asr-tool)" mcp --inbox "$PWD/datasets/inbox"
```

The client manages the stdio process. Ask it to list recordings and transcribe one. See [permissions and tools](agents.md).

### 3. CLI

The first command writes a text file next to the recording on all three platforms. The second command saves a task. Use its ID in place of `TASK_ID`.

```bash
asr-tool datasets/meeting.m4a -l auto

# Save a task and export its transcript
asr-tool task run datasets/meeting.m4a --qwen -l auto --progress
asr-tool task result TASK_ID > datasets/meeting.json
```

On Apple Silicon, file transcription defaults to Qwen3-ASR 1.7B 8-bit with a Mandarin hint. Use `-l auto` for English or unknown speech, `--qwen-meeting` for speaker labels and `--whisper` for Whisper.

Upgrading from an older release? Preview the offline import with `asr-tool models migrate --dry-run`. Run `asr-tool models migrate` to share existing weights with other Hugging Face clients on the same filesystem.

Run `asr-tool doctor` to check your environment. On Apple Silicon, `asr-tool models plan transcription` estimates the download size for Qwen. Find the task with `asr-tool task list` and resume with `asr-tool task resume TASK_ID --progress`. For Mandarin meetings on Apple Silicon, use `asr-tool task run datasets/meeting.m4a --meeting --review` for optional speaker and fact checks. Inspect the JSON warnings before relying on the review.

### 4. HTTP

Install asr-tool 3.4.2 on both machines. Install uv on both and FFmpeg on the server. Start the server on loopback with a random token.

```bash
export ASR_HTTP_TOKEN="$(openssl rand -hex 32)"
asr-tool serve
```

On your laptop, run `ssh -N -L 8765:127.0.0.1:8765 user@workstation`. In another terminal, set `ASR_TOKEN` to the same secret and choose one of these commands. The laptop needs no speech model. For Codex, add `env_vars = ["ASR_TOKEN"]` under `[mcp_servers.asr-remote]` in your local config after registration.

```bash
asr-tool meeting.mp4 --server http://127.0.0.1:8765 -l auto -o meeting.srt
codex mcp add asr-remote -- asr-tool mcp --server http://127.0.0.1:8765 --audio "$PWD/meeting.mp4"
curl -fsS -H "Authorization: Bearer $ASR_TOKEN" -F file=@meeting.mp4 \
  -F language=auto http://127.0.0.1:8765/v1/audio/transcriptions
```

The server keeps uploads and results for 24 hours by default. [Upload API and retention](http.md) · [MCP configuration](agents.md)

### 5. macOS apps

On Apple Silicon with macOS 15 or later, download and unzip the [desktop apps](https://github.com/xpfo-go/asr-tool/releases/download/v3.4.2/asr-desktop-macos-arm64.zip) or build them from source.

```bash
tools/dev package
open "build/releases/v3.4.2/ASR 文件转写.app"
```

Select a timestamp to replay the original audio. For dictation, launch `ASR Dictation.app` and hold right Option while speaking. The dictation engine stays ready in the background until you quit the app.

For mixed Mandarin and English dictation, `--adaptive` enables automatic model selection on the [tested 10-core M2 Pro with 16 GB and Metal](../07-research/experiments/30-hardware.md). Other configurations keep the default pair.

## Benchmark

On an M2 Pro with 16 GB of memory, [RC3.3](../07-research/experiments/01-delivery.md#rc33-单声道交付复现2026-12-21) transcribed 46 minutes 27 seconds of mono audio in **4 minutes 31 seconds**. We ran each recording once with Qwen3-ASR 1.7B 8-bit and independent 60-second windows. We disabled text correction, speaker attribution and extra review. Timing excludes subtitle export.

| Dataset | Files | Error rate |
| --- | ---: | ---: |
| SpeechIO Mandarin presentations | 6 | 2.29% CER |
| ASCEND Mandarin and English | 11 | 10.82% CER |
| CoVoST English reading | 6 | 4.50% WER |

We used these recordings for model selection. The mixed-language sample covers three speakers. Scoring just the 839 English reference words gave 24.31% WER. See [benchmark details and model comparisons](../04-testing/results.md) and [3.4.2 verification](../releases/v3.4.2.md#本机验证) for the separate release checks.

Run `tools/dev bench compare --models qwen-1.7b-q8,whisper-turbo --suite mixed` from the repository root. The [benchmark guide](../04-testing/benchmark/quickstart.md) covers whole-file transcription, parameter sweeps and release comparisons. You can [compare inference engines](../04-testing/benchmark/quickstart.md#对比推理引擎) on the same audio or [add a model adapter](../04-testing/benchmark/quickstart.md#接入研究模型).

## License and credits

[MIT](../../LICENSE) · [Third-party components](../06-licensing/components.md) · [Acknowledgements](../../README.md#acknowledgements)
