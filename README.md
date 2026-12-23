<h1 align="center">
  <img src="docs/05-usage/assets/asr-tool.svg" alt="asr-tool" width="100%">
</h1>

<p align="center"><strong>Transcribe meetings, subtitle videos, and let your agent find the exact quote.</strong></p>

<p align="center">
  <a href="https://github.com/xpfo-go/asr-tool/releases/latest"><img alt="GitHub release" src="https://img.shields.io/github/v/release/xpfo-go/asr-tool?color=147b68"></a>
  <a href="LICENSE"><img alt="MIT" src="https://img.shields.io/badge/license-MIT-14648c"></a>
  <a href="#benchmark"><img alt="MLX, CUDA and CPU" src="https://img.shields.io/badge/MLX%20%C2%B7%20CUDA%20%C2%B7%20CPU-202f45"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#platforms-and-hardware">Platforms and hardware</a> ·
  <a href="#benchmark">Benchmark</a> ·
  <a href="#project-comparison">Project comparison</a> ·
  <a href="https://github.com/xpfo-go/asr-tool/releases/latest">Download</a> ·
  <a href="docs/05-usage/start.md">Guide</a> ·
  <a href="docs/Index.md">Docs</a> ·
  <a href="README.zh-CN.md">简体中文</a>
</p>

## About

asr-tool runs Qwen3-ASR and Whisper on macOS, Windows, and Linux. Work offline on a laptop or share a consumer GPU with your team over HTTP and MCP.

[**M2 Pro** · 46 min 27 s of audio in **4 min 31 s**　|　**RTX 3060** · 308 s of Mandarin speech in **10.66 s**](#benchmark)

> **Ask your agent**　“What time is the review now? Quote the recording.”
>
> **Friday at 3 p.m.** · `00:00.000–00:02.720`<br>
> “The project review has moved to Friday at 3 p.m.”

<details>
<summary>See the subtitles or try dictating the follow-up on a Mac</summary>

These cues came from a local run on a synthesized recording.

```bash
asr-tool meeting.wav -l auto -o meeting.srt
```

```srt
1
00:00:00,000 --> 00:00:02,720
The project review has moved to Friday at 3 p.m.

2
00:00:02,720 --> 00:00:04,865
Please send the slides to David by noon.
```

On a Mac, open ASR Dictation and click in a draft email. Hold Right Option, say “Please send the slides to David by noon,” and release to insert the text at the cursor.

</details>

## Features

- Use the CLI directly or connect Codex and Claude Code through a Skill or MCP.
- [Host a transcription service](#4-remote-transcription) with an HTTP API and remote MCP access. Docker is available on Linux.
- Automatically select an inference configuration based on available hardware. Run on Apple Silicon with MLX or Metal, on NVIDIA GPUs with CUDA, or on CPU.
- Transcribe audio and video offline with automatic language detection and support for mixed Mandarin and English. Export TXT, JSON, SRT, or VTT.
- Automatically split long recordings, skip silence, and resume interrupted uploads.
- Label speakers and timestamp their turns. On macOS, meeting mode can flag overlapping speech and double-check numbers, negations, and English terms.
- Let agents [search transcripts you share](docs/05-usage/agents.md) and retrieve the original audio for any passage.
- Stream audio over [WebSocket](docs/05-usage/http.md#实时转写) and receive live updates and final transcripts for each utterance.
- Dictate into the active text field on macOS and Windows.

## Quick start

[Skill](#1-install-the-skill) · [MCP](#2-connect-an-agent-over-mcp) · [CLI](#3-local-cli) · [HTTP](#4-remote-transcription) · [macOS apps](#5-macos-apps)

The release installer provides 3.4.3. In a [3.9.0 source build](docs/05-usage/start.md#local-cli), you can also [transcribe a folder and search saved quotes](docs/05-usage/start.md#saved-tasks-and-batches), [time a recording or keep Qwen warm](docs/05-usage/start.md#model-selection-and-reuse), and [call the service from Python](docs/05-usage/start.md#python-client).

### 1. Install the Skill

Install Python 3.11 or later and [uv](https://docs.astral.sh/uv/getting-started/installation/). The 3.4.3 Skill installer also needs Git. On Windows, run the installer in Git Bash. On Linux ARM64, [build from source or use Docker](docs/05-usage/platforms.md#linux-服务).

**Download models now or wait until your first transcription.** On a fresh install, the [3.9.0 installer](docs/05-usage/start.md#install-or-upgrade) lists missing models and the download size. Type `y` to download now or press Enter to wait.

The public 3.4.3 installer below skips all models, including Qwen3-ASR. When you transcribe a recording, asr-tool checks the Hugging Face cache and downloads only missing files. For remote transcription, the server handles downloads.

<details>
<summary>Choose a cache folder before installing</summary>

On Windows, run these commands in PowerShell to put the Hugging Face cache and other caches in the AI folder on drive D. Restart Git Bash and your agent afterward.

```powershell
$root = Join-Path (Get-PSDrive D).Root 'AI'
setx HF_HOME "$root\huggingface"
setx XDG_CACHE_HOME "$root\cache"
```

On macOS and Linux, open a terminal in the folder you want to use. These settings apply to that shell and programs you start from it.

```bash
export HF_HOME="$PWD/huggingface"
export XDG_CACHE_HOME="$PWD/cache"
```

Other programs that read these variables will use the new folders too. If set, `HF_HUB_CACHE` or `HUGGINGFACE_HUB_CACHE` takes priority over `HF_HOME`. After installation, check `hub` in `asr-tool models path`.

</details>

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh | bash
```

Select Codex, Claude Code, or Hermes. All three share one CLI. For a CLI-only install, download [install.sh](https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh) and run `bash install.sh --cli-only`.

With the **3.9.0 installer scripts**, you can also choose when to download models on the command line. These examples install the CLI and the Skills for both Codex and Claude Code.

| Download models | Bash | Windows PowerShell |
| --- | --- | --- |
| During installation | `bash install.sh --both --download-models` | `.\install.ps1 -Client Both -DownloadModels` |
| On first transcription | `bash install.sh --both --skip-models` | `.\install.ps1 -Client Both -SkipModels` |

Open a new terminal and run `asr-tool --version`. [Windows installation and upgrades](docs/05-usage/platforms.md#windows-安装和升级)

Start a new session and replace the example path with your recording.

- Codex  `$asr-tool Transcribe datasets/meeting.m4a in English and include timestamps.`
- Claude Code  `/asr-tool Create SRT subtitles for datasets/meeting.m4a.`

<details>
<summary>Build from source on Apple Silicon</summary>

Install the Xcode command line tools, Git, and Python 3. Run these commands from the repository root.

```bash
brew install cmake ffmpeg uv
tools/dev build
export PATH="$(tools/dev path):$PATH"
tools/dev skill codex claude
```

The last command installs the Skill for this project. For a single client, run `tools/dev skill codex` or `tools/dev skill claude`. Repeat the `export PATH` command in each new terminal.

</details>

### 2. Connect an agent over MCP

With a [source build](docs/05-usage/start.md#codex-and-claude-code), run `asr-tool mcp install codex --audio meeting.m4a` to share one recording. Replace `codex` with `claude` for Claude Code.

<details>
<summary>Manual setup for 3.4.3</summary>

Install the CLI, uv, and FFmpeg. The Skill is optional. The first run of `asr-tool mcp --help` installs the MCP dependencies through uv. [Windows PowerShell examples](docs/05-usage/platforms.md#powershell-接入-agent)

```bash
mkdir -p datasets/inbox
asr-tool mcp --help
```

Put recordings in `datasets/inbox/`. The `--inbox` option gives the client access to current and future recordings in that directory. To share just one file, use `--audio "$PWD/datasets/meeting.m4a"` instead.

Codex

```bash
codex mcp add asr -- "$(command -v asr-tool)" mcp --inbox "$PWD/datasets/inbox"
```

Claude Code

```bash
claude mcp add --scope local --transport stdio asr -- "$(command -v asr-tool)" mcp --inbox "$PWD/datasets/inbox"
```

The client starts and stops the local MCP server. Ask it to list the recordings, transcribe one, then find a quote and play back the corresponding audio. [Read-only access, permissions, and tools](docs/05-usage/agents.md)

</details>

### 3. Local CLI

Replace `datasets/meeting.m4a` with an audio or video file. The first command saves a TXT file next to the recording. The second writes SRT subtitles.

```bash
asr-tool "datasets/meeting.m4a" -l auto
asr-tool "datasets/meeting.m4a" -l auto -o "datasets/meeting.srt"
```

Use `-l auto` to detect the language. Qwen defaults to Mandarin. You can also specify a language, such as `-l en` for English or `-l ja` for Japanese. For mixed Mandarin and English, `--qwen -l zh-en` adds a bilingual review pass.

Add `--whisper` for speaker labels. On Apple Silicon, use `--meeting` (also available as `--qwen-meeting`) for Mandarin meetings. Add `--review` to double-check speaker labels and key numbers.

To track a job and export JSON, replace `TASK_ID` with the ID from the first command.

```bash
asr-tool task run "datasets/meeting.m4a" -l auto --progress
asr-tool task result TASK_ID > datasets/meeting.json
```

If a job stops early, find its ID with `asr-tool task list` and resume it with `asr-tool task resume TASK_ID --progress`.

On a Mac, run `asr-tool --live` to transcribe your microphone in real time. Press Ctrl-C to stop. [CLI options and model setup](docs/05-usage/cli.md)

<details>
<summary>Check your environment or migrate existing models</summary>

Run `asr-tool doctor` to check your setup. On Apple Silicon, `asr-tool models plan transcription` estimates the remaining download size.

In 3.8.0, if a model download fails, your agent can read the cause and a recovery hint from the [task status](docs/05-usage/start.md#local-cli).

When upgrading, preview the [offline migration](docs/05-usage/cli.md#迁移旧版权重) with `asr-tool models migrate --dry-run`. Run `asr-tool models migrate` to share the weights with other Hugging Face clients.

</details>

### 4. Remote transcription

Start the server on your workstation with the [3.9.0 source build](docs/05-usage/start.md#local-cli), uv and FFmpeg. [Deploying 3.4.3](docs/05-usage/http.md#可选的访问令牌)

```bash
asr-tool serve
```

On your laptop, open an [SSH tunnel](docs/05-usage/http.md#从另一台电脑访问). Upload the recording from a second terminal.

```bash
curl --fail-with-body -F file=@meeting.mp4 -F model=auto -F language=auto \
  http://127.0.0.1:8765/v1/audio/transcriptions
```

[Remote MCP setup](docs/05-usage/agents.md#录音在客户端模型在服务器) · [Deployment, resumable uploads, and retention](docs/05-usage/http.md) · [Docker](docs/05-usage/platforms.md#docker-部署)

### 5. macOS apps

[Download the desktop apps](https://github.com/xpfo-go/asr-tool/releases/download/v3.4.3/asr-desktop-macos-arm64.zip) for Apple Silicon running macOS 15 or later.

- Open an audio or video file in `ASR 文件转写.app` and click a timestamp to replay the original audio. Press ⇧⌘G and paste a `transcriptID#paragraphNumber` reference from your agent to jump to a passage.
- Launch `ASR Dictation.app` and grant Microphone and Accessibility permissions. The app runs in the menu bar. Hold the right Option key to speak and release it to insert the text. Quitting the app unloads the model.

[macOS guide](docs/05-usage/macOS.md) · [Correction benchmarks](docs/07-research/experiments/29-runtime.md) · [Model memory usage](docs/05-usage/agents.md#模型什么时候占用内存)

<details>
<summary>Package the macOS apps from source</summary>

```bash
tools/dev package
open "build/releases/v3.9.0/ASR 文件转写.app"
```

</details>

## Platforms and hardware

[Download 3.4.3](https://github.com/xpfo-go/asr-tool/releases/tag/v3.4.3) · [Release notes](docs/releases/v3.4.3.md) · [Windows and Linux setup](docs/05-usage/platforms.md)

| Platform | File transcription | Desktop apps |
| --- | --- | --- |
| macOS · Apple Silicon | Qwen3-ASR 1.7B 8-bit (MLX), Whisper (Metal) | [Transcription and dictation](#5-macos-apps) |
| Windows · x86-64 | Qwen3-ASR (Transformers), Whisper | [Tray dictation preview](docs/05-usage/platforms.md#windows-听写预览) |
| Linux · x86-64, ARM64 | Qwen3-ASR (Transformers), Whisper · [Docker](docs/05-usage/platforms.md#docker-部署) | - |

On Apple Silicon, file transcription defaults to Qwen3-ASR 1.7B on MLX. For [mixed Mandarin and English dictation](docs/05-usage/macOS.md#中英混说原稿听写) on a [10-core M2 Pro with 16 GB](docs/07-research/experiments/30-hardware.md), `--adaptive` selects X-ASR or Zipformer + Whisper based on available memory and your custom vocabulary.

On Windows and Linux, asr-tool chooses a Qwen3-ASR model based on free RAM and the memory available on a single NVIDIA GPU. Run `asr-tool models plan portable` to see which model and device it selects.

<details>
<summary>Qwen3-ASR selection order and memory requirements</summary>

| Device | Qwen3-ASR | Free RAM | Free VRAM |
| --- | --- | ---: | ---: |
| NVIDIA CUDA | 1.7B | 5 GiB | 6 GiB |
| NVIDIA CUDA | 0.6B | 3 GiB | 3 GiB |
| CPU | 1.7B | 12 GiB | - |
| CPU | 0.6B | 6 GiB | - |

The default selects the first configuration that fits. If none fits, it uses Whisper.

</details>

Whisper automatically selects a GPU or CPU. Run `asr-tool hardware` to list its devices. The Windows release uses PyTorch for Qwen CUDA acceleration and runs Whisper on CPU. To run Whisper on an NVIDIA GPU, [build the CUDA version](docs/05-usage/platforms.md#windows-上的-whisper-cuda-构建).

[Build options](docs/05-usage/platforms.md) · [Compare inference engines](docs/04-testing/benchmark/quickstart.md#对比推理引擎)

## Benchmark

[Windows · RTX 3060](#cpu-vs-cuda-on-windows) · [Mac · M2 Pro](#file-transcription-on-apple-silicon) · [Meetings](#multi-speaker-meetings) · [Reproduce the results](#reproduce-the-results)

### CPU vs. CUDA on Windows

Whisper turbo transcribed 308.2 seconds of FLEURS Mandarin audio in **10.66 seconds** on an RTX 3060, **45.8×** as fast as the CPU.

| Model | CPU time | CUDA time | Speedup | CPU CER | CUDA CER |
| --- | ---: | ---: | ---: | ---: | ---: |
| Whisper turbo | 487.64 s | **10.66 s** | 45.8× | 4.88% | **4.75%** |
| Qwen3-ASR 0.6B | 127.61 s | 29.11 s | 4.4× | 5.26% | 5.26% |
| Qwen3-ASR 1.7B | - | 35.25 s | - | - | 5.52% |

Windows 11 · i7-13700F · 16 GB RAM · RTX 3060 12 GB · [Mixed-language results](docs/07-research/experiments/windows-nvidia.md#合并前回归) · [Batch and long-form results](docs/07-research/experiments/windows-nvidia.md#批量与长录音)

### File transcription on Apple Silicon

On an M2 Pro with 16 GB of memory, Qwen3-ASR 1.7B 8-bit transcribed 23 mono recordings totaling 46 minutes 27 seconds in **4 minutes 31 seconds**, or **10.3× real time**.

| Speech | Dataset | Files | Audio | Time | Character error rate (CER) | Word error rate (WER) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Mandarin talks | SpeechIO | 6 | 1,413.35 s | 114.63 s | **2.29%** | - |
| Mandarin and English | ASCEND | 11 | 1,163.08 s | 119.63 s | **10.82%** | 24.31% (English) |
| Read English | CoVoST | 6 | 210.48 s | 36.33 s | - | **4.50%** |

[Test configuration and raw results](docs/07-research/experiments/01-delivery.md#rc33-单声道交付复现2026-12-21)

### Model comparison

On 11 ASCEND recordings mixing Mandarin and English, Qwen3-ASR 1.7B 8-bit made **54.9% fewer character errors** than Whisper large-v3-turbo Q8. Their character error rates were **10.82%** and 23.96%, respectively.

![Character error rates for Qwen and Cohere on Mandarin talks (2.29% vs. 3.46%), read Mandarin (7.36% vs. 6.31%), and mixed Mandarin and English (10.82% vs. 11.77%).](docs/04-testing/benchmark/mono-cer-en.svg)

[Talks and read speech](docs/07-research/experiments/25-scenario-ablation.md) · [Four models on mixed-language audio](docs/07-research/model-selection.md#离线中英混说)

### Decoding speed and memory

On the same 58.46-second clip, switching from Qwen3-ASR 1.7B to 0.6B cut decoding time by **53%** and peak MLX memory use by **1.45 GiB**.

![Qwen3-ASR 1.7B had the lowest character error rate. Qwen3-ASR 0.6B decoded fastest and used the least MLX memory.](docs/04-testing/benchmark/mlx-cost-en.svg)

[Model loading and decoding times](docs/07-research/experiments/25-scenario-ablation.md#小模型能节省多少资源)

### Multi-speaker meetings

The raw transcripts of [six single-channel, far-field AliMeeting recordings](docs/04-testing/results.md#多人会议) had a **14.65%** character error rate. Reviewing speaker labels across each meeting reduced speaker-attributed character error rate by **27.25 percentage points**.

| Metric | Before review | After review |
| --- | ---: | ---: |
| Diarization error rate (DER) | 42.85% | **30.01%** |
| Concatenated minimum-permutation character error rate (cpCER) | 62.51% | **35.26%** |

### Reproduce the results

[Benchmark guide](docs/04-testing/benchmark/quickstart.md) · [Long recordings](docs/04-testing/results.md) · [Methodology](docs/04-testing/04-benchmark.md) · [Acceptance criteria](docs/01-requirements/02-product-goals.md)

<details>
<summary>Benchmark commands for Windows and Apple Silicon</summary>

Run these commands from the repository root. Add `--dry-run` to preview a run.

On Windows, compare Qwen3-ASR on CPU and CUDA. For Whisper, [specify a CUDA-enabled executable](docs/07-research/experiments/windows-nvidia.md#复现).

```powershell
python tools/dev bench run --suite fleurs --case fleurs-cmn-00-replay-dev --model qwen-0.6b --devices cpu,cuda
```

On Apple Silicon, compare error rates across four models, then measure decoding speed with the models already loaded.

```bash
tools/dev bench compare --suite mixed --quality-only \
  --models qwen-1.7b-q8,cohere-2b-q8,qwen-0.6b-q8,whisper-turbo
tools/dev bench compare --suite mixed --case ascend-spk12-ses1-mixed-dev \
  --models qwen-1.7b-q8,qwen-0.6b-q8,cohere-2b-q8 --warm-runs 2
```

</details>

## Project comparison

Transcribe a meeting once from the CLI. Later, ask Codex to find a quote, extract the original audio, or export subtitles for the entire meeting. Searching a saved transcript doesn't reload the speech model.

| Task | Related projects | What asr-tool offers |
| --- | --- | --- |
| Desktop dictation | [Handy](https://github.com/cjpais/Handy) | On Mac, add names and technical terms to your vocabulary. A local model reviews the text when you release the shortcut. |
| Recordings and subtitles | [Buzz](https://github.com/chidiwilliams/buzz) | The CLI, MCP server, and HTTP API share saved transcripts. Use speaker labels and timestamps to jump back to the audio. |
| Model deployment | [FireRedASR](https://github.com/FireRedTeam/FireRedASR) · [whisper.cpp](https://github.com/ggml-org/whisper.cpp) · [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Start a server with one command and call Qwen3-ASR and Whisper through the same API. |

Use your own recordings to compare accuracy, speed, and memory use. [Benchmark adapters](docs/04-testing/benchmark/quickstart.md#接入研究模型) let you repeat the same tests when you switch models or inference engines.

## Documentation and contributing

[Skills and MCP](docs/05-usage/agents.md) · [CLI](docs/05-usage/cli.md) · [HTTP API](docs/05-usage/http.md) · [macOS](docs/05-usage/macOS.md) · [All docs](docs/Index.md)

[Project overview](docs/02-architecture/project.md) · [Contributing guide](docs/09-contributing/CONTRIBUTING.md) · [CLI entry point](src/apps/cli/main.cpp)

For changes to a model or inference engine, include before-and-after error rates, timings, and memory use on the same recordings.

## Projects and papers

[Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) · [whisper.cpp](https://github.com/ggml-org/whisper.cpp) · [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) · [Transformers](https://github.com/huggingface/transformers) · [PyTorch](https://github.com/pytorch/pytorch) · [MLX](https://github.com/ml-explore/mlx) · [mlx-audio](https://github.com/Blaizzy/mlx-audio)

[Whisper](https://arxiv.org/abs/2212.04356) · [CB-Whisper](https://aclanthology.org/2024.lrec-main.262/) · [CTC keyword spotting](https://arxiv.org/abs/2406.07096) · [Research notes](docs/07-research/literature.md)

## Acknowledgements

Thanks to the maintainers of the projects above, [FFmpeg](https://ffmpeg.org/), [Silero VAD](https://github.com/snakers4/silero-vad), and [3D-Speaker](https://github.com/modelscope/3D-Speaker). The benchmarks use public recordings and annotations contributed by the ASCEND, SpeechIO, CoVoST, FLEURS, and AliMeeting teams.

## License

asr-tool is available under the [MIT License](LICENSE). For model, dataset, and dependency licenses, see the [component list](docs/06-licensing/components.md) and [third-party notices](docs/06-licensing/THIRD_PARTY_NOTICES.txt).
