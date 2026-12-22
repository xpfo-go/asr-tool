<h1 align="center">
  <img src="assets/asr-tool.svg" alt="asr-tool · Local speech recognition for people and agents" width="100%">
</h1>

Transcribe audio and video locally. On macOS, dictate into the active text field and replay the audio behind a transcript. An MCP client can search transcripts and work with recordings you authorize.

[中文](../../README.md) · [Documentation](../Index.md) · [Contributing](../09-contributing/CONTRIBUTING.md)

## Platforms and hardware

| Platform | Current entry points | File transcription |
| --- | --- | --- |
| macOS on Apple Silicon | CLI, Skills, MCP, HTTP, transcription and dictation apps | Qwen3-ASR via MLX by default, Whisper via Metal |
| Linux on x86-64 and ARM64 | CLI, Skills, saved tasks, [MCP and HTTP](platforms.md#linux-服务) | Whisper on CPU, optional CUDA in [source builds](platforms.md) |
| Windows on x86-64 | CLI, Skills and a [tray dictation prototype](platforms.md#windows-听写预览) | Whisper on CPU, optional CUDA in [source builds](platforms.md) |

The CPU build passed a CLI, HTTP and MCP round trip on Ubuntu 24.04 ARM64 with CPU inference. The Windows tray prototype is a separate build target. Run `asr-tool hardware` to inspect available Whisper backends. On macOS, `--adaptive` enables mixed-language dictation selection on the [tested 10-core M2 Pro with 16 GB and Metal](../07-research/experiments/30-hardware.md). Other configurations retain the default model pair. Developers can [compare two inference engines](../04-testing/benchmark/quickstart.md#对比推理引擎) on the same recordings.

## Quick start

On Windows (Git Bash) and Linux, use the public installer in step 1 and the first command in step 3. To build on Linux, see the [server setup](platforms.md#linux-服务). The desktop examples below target macOS.

### 1. Codex and Claude Code Skills

For the latest public CLI and Skill, run the installer, select your client and start a new session. Check `asr-tool --version`.

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh | bash
```

For [3.2.1](../releases/v3.2.1.md), build from source on an Apple Silicon Mac. Install the Xcode command line tools, Git and Python 3 first. Run the commands below at the repository root. The last line links the Skill for both clients in this project. Skip it if you only need the CLI or server.

```bash
brew install cmake ffmpeg uv
tools/dev build
export PATH="$(tools/dev path):$PATH"
tools/dev skill codex claude
```

In a new session, try `$asr-tool Transcribe datasets/meeting.m4a` in Codex or `/asr-tool Transcribe datasets/meeting.m4a` in Claude Code.

### 2. Local MCP

Create a dedicated inbox and choose the registration command for your client. Media files added to this directory will also be available to the client. Replace `--inbox` and its directory with `--audio "$PWD/datasets/meeting.m4a"` to authorize one file.

```bash
mkdir -p datasets/inbox
asr-tool mcp --help
codex mcp add asr -- "$(command -v asr-tool)" mcp --inbox "$PWD/datasets/inbox"
claude mcp add --scope local --transport stdio asr -- "$(command -v asr-tool)" mcp --inbox "$PWD/datasets/inbox"
```

The client manages the stdio process. Ask it to list recordings and transcribe one. See [permissions and tools](agents.md).

### 3. CLI

```bash
asr-tool datasets/meeting.m4a -l auto

# Saved tasks on macOS
asr-tool task run datasets/meeting.m4a --qwen -l auto --progress
asr-tool task result TASK_ID > datasets/meeting.json
```

Linux uses Whisper for saved tasks. Run `asr-tool task run datasets/meeting.m4a --no-speakers` to transcribe without speaker labels.

On Apple Silicon, file transcription defaults to Qwen3-ASR 1.7B 8-bit with a Mandarin hint. Use `-l auto` for English or unknown speech, `--qwen-meeting` for speaker labels and `--whisper` for Whisper. The first command writes a text file. The second starts a saved task. Use its ID in the last command.

Run `asr-tool doctor` to check your environment or `asr-tool models plan transcription` to estimate missing model data. After interruption, find the task with `asr-tool task list` and resume with `asr-tool task resume TASK_ID --progress`. For Mandarin meetings on Apple Silicon, use `asr-tool task run datasets/meeting.m4a --meeting --review` for optional speaker and fact checks. Inspect the JSON warnings before relying on the review.

### 4. HTTP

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

## Benchmark

Run `tools/dev bench compare --models qwen-1.7b-q8,whisper-turbo --suite mixed` from the repository root. See the [benchmark guide](../04-testing/benchmark/quickstart.md) for whole-file delivery, parameter sweeps and local release comparisons.

On an M2 Pro with 16 GB of memory, the RC3.3 file pipeline used Qwen3-ASR 1.7B 8-bit with independent 60-second windows. Text correction and speaker attribution were off.

| Development replays | Files | Error rate |
| --- | ---: | ---: |
| SpeechIO Mandarin presentations | 6 | 2.29% CER |
| ASCEND Mandarin and English | 11 | 10.82% CER |
| CoVoST English reading | 6 | 4.50% WER |

These recordings were used for development. See [benchmark details and model comparisons](../04-testing/results.md) and [3.2.1 verification](../releases/v3.2.1.md#本机验证) for the separate release checks.

## License and credits

[MIT](../../LICENSE) · [Third-party components](../06-licensing/components.md) · [Acknowledgements](../../README.md#acknowledgements)
