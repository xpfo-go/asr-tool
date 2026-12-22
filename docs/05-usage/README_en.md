<h1 align="center">
  <img src="assets/asr-tool.svg" alt="asr-tool · Local speech recognition for people and agents" width="100%">
</h1>

Transcribe recordings and videos locally. Export text or subtitles, dictate into a Mac app, or ask Codex and Claude Code to find a passage in a meeting.

[中文](../../README.md) · [Quick start](#quick-start) · [Benchmark](#benchmark) · [Download](https://github.com/xpfo-go/asr-tool/releases/latest) · [Documentation](../Index.md) · [Contributing](../09-contributing/CONTRIBUTING.md)

## About

On macOS and Linux, the CLI, MCP server and HTTP API share saved tasks. You can transcribe a meeting in the terminal, then ask an agent for the exact wording and timestamp of a decision. Searching a saved transcript does not reload the speech model.

Recognition runs on the machine that has the recording. The apps and CLI share a model cache and download missing files on first use. An agent receives the text or audio it requests.

## Platforms and hardware

| Platform | Default file transcription | Desktop apps | CLI and Skills | Local MCP and HTTP servers |
| --- | --- | --- | --- | --- |
| macOS on Apple Silicon | Qwen3-ASR 1.7B 8-bit via MLX | [Transcription and dictation](#5-macos-apps) | Yes | Yes |
| Windows x86-64 | Whisper on CPU | [Tray dictation prototype](platforms.md#windows-听写预览), separate source build | Yes | No |
| Linux x86-64 and ARM64 | Whisper on CPU | None | Yes | [Yes](platforms.md#linux-服务) |

Whisper can use Metal on Mac. The Windows and Linux x86-64 downloads use CPU inference. [Build from source](platforms.md) for Linux ARM64 or to enable CUDA for Whisper. Run `asr-tool hardware` to list available Whisper devices. The Qwen3-ASR integration in this release requires Apple Silicon.

On Ubuntu 24.04 ARM64, we tested CPU transcription and retrieved the same saved task through the CLI, HTTP and MCP. On Windows, use the CLI directly or [connect to a server](http.md#从另一台电脑访问) on macOS or Linux. The server reads authorized recordings on its own filesystem.

## Quick start

### 1. Codex and Claude Code Skills

Install Git, Python 3 and [uv](https://docs.astral.sh/uv/getting-started/installation/). Run the installer in your terminal (Git Bash on Windows) and select your client. Open a new terminal and check `asr-tool --version`.

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh | bash
```

To install just the CLI, download [install.sh](https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh) and run `bash install.sh --cli-only`.

<details>
<summary>Build from source on Apple Silicon</summary>

Install the Xcode command line tools, Git and Python 3. Run the following commands from the [3.2.1](../releases/v3.2.1.md) source directory. Skip the last line if you only need the CLI or server.

```bash
brew install cmake ffmpeg uv
tools/dev build
export PATH="$(tools/dev path):$PATH"
tools/dev skill codex claude
```

</details>

In a new session, try `$asr-tool Transcribe datasets/meeting.m4a` in Codex or `/asr-tool Transcribe datasets/meeting.m4a` in Claude Code.

### 2. Local MCP

On macOS or Linux, install uv and FFmpeg. Create a dedicated inbox and choose the registration command for your client. Media files added to this directory will also be available to the client. Replace `--inbox` and its directory with `--audio "$PWD/datasets/meeting.m4a"` to authorize one file.

```bash
mkdir -p datasets/inbox
asr-tool mcp --help
codex mcp add asr -- "$(command -v asr-tool)" mcp --inbox "$PWD/datasets/inbox"
claude mcp add --scope local --transport stdio asr -- "$(command -v asr-tool)" mcp --inbox "$PWD/datasets/inbox"
```

The client manages the stdio process. Ask it to list recordings and transcribe one. See [permissions and tools](agents.md).

### 3. CLI

The first command writes a text file next to the recording on all three platforms. The saved Qwen task below runs on Apple Silicon. Replace `TASK_ID` with the ID it returns.

```bash
asr-tool datasets/meeting.m4a -l auto

# Saved tasks on macOS
asr-tool task run datasets/meeting.m4a --qwen -l auto --progress
asr-tool task result TASK_ID > datasets/meeting.json
```

Linux uses Whisper for saved tasks. Run `asr-tool task run datasets/meeting.m4a --no-speakers` to transcribe without speaker labels.

On Apple Silicon, file transcription defaults to Qwen3-ASR 1.7B 8-bit with a Mandarin hint. Use `-l auto` for English or unknown speech, `--qwen-meeting` for speaker labels and `--whisper` for Whisper.

Run `asr-tool doctor` to check your environment. On Apple Silicon, `asr-tool models plan transcription` estimates the download size for Qwen. On macOS and Linux, find the task with `asr-tool task list` and resume with `asr-tool task resume TASK_ID --progress`. For Mandarin meetings on Apple Silicon, use `asr-tool task run datasets/meeting.m4a --meeting --review` for optional speaker and fact checks. Inspect the JSON warnings before relying on the review.

### 4. HTTP

Start the service on macOS or Linux with access to one recording.

```bash
export ASR_HTTP_TOKEN="$(openssl rand -hex 32)"
asr-tool serve --audio "$PWD/datasets/meeting.m4a" &
asr_pid=$!
```

Once startup finishes, run this request in the same shell. Stop the service with `kill "$asr_pid"`.

```bash
curl -fsS -H "Authorization: Bearer $ASR_HTTP_TOKEN" http://127.0.0.1:8765/v1/recordings
```

See [JSON API and Streamable HTTP MCP](http.md). Both services load speech models on demand and release them when the file task exits.

### 5. macOS apps

On Apple Silicon with macOS 15 or later, download and unzip the [desktop apps](https://github.com/xpfo-go/asr-tool/releases/download/v3.2.1/asr-desktop-macos-arm64.zip) or build them from source.

```bash
tools/dev package
open "build/releases/v3.2.1/ASR 文件转写.app"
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

We used these recordings for model selection. The mixed-language sample covers three speakers. Scoring just the 839 English reference words gave 24.31% WER. See [benchmark details and model comparisons](../04-testing/results.md) and [3.2.1 verification](../releases/v3.2.1.md#本机验证) for the separate release checks.

Run `tools/dev bench compare --models qwen-1.7b-q8,whisper-turbo --suite mixed` from the repository root. The [benchmark guide](../04-testing/benchmark/quickstart.md) covers whole-file transcription, parameter sweeps and release comparisons. You can [compare inference engines](../04-testing/benchmark/quickstart.md#对比推理引擎) on the same audio or [add a model adapter](../04-testing/benchmark/quickstart.md#接入研究模型).

## License and credits

[MIT](../../LICENSE) · [Third-party components](../06-licensing/components.md) · [Acknowledgements](../../README.md#acknowledgements)
