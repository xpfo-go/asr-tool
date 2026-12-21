# asr-tool

[简体中文](../../README.md) | English

Local release [v3.0.0](../releases/v3.0.0.md) includes two macOS apps. See the [domain map](../02-architecture/04-domain-map.md).

See the [project documentation index](../Index.md) for development status, architecture, and acceptance tests.

Local speech-to-text for meetings recorded on one device, with mixed-language transcription, speaker labels, and conservative correction. The CLI keeps audio, transcripts, and voice embeddings on your machine.

Build the native macOS app from source. Hold Right Option to dictate into a focused input field and release to finish. The floating panel copies its result when dictation ends. File transcription saves beside the recording and picks an unused name. Text correction is off by default. Settings can enable local Ollama or a Codex provider. [Desktop setup and usage](macOS.md)

File transcription automatically levels audio to help recognize quiet speech. Speaker analysis keeps the original audio. No additional settings are needed.

Built on whisper.cpp, Silero VAD, and sherpa-onnx. The default ASR model is `ggml-large-v3-turbo-q8_0.bin`. macOS defaults to Metal. Linux and Windows use CUDA with CPU fallback. Diarization runs on CPU.

---

## Dependencies

- Required: `ffmpeg` and prepared local models
- Model preparation requires `curl` and `tar`. Preparing the encoder for an experimental Core ML build also requires `unzip`.
- Install `ffmpeg`: macOS `brew install ffmpeg`, Linux `sudo apt install ffmpeg`, Windows `choco install ffmpeg`

The optional MCP adapter lets agents read authorized transcripts and cite source intervals. On macOS, agents can also submit authorized recordings and use the same task ID from MCP and the CLI. The adapter requires `uv`. [Read transcripts](../03-design/01-runtime-contracts.md#mcp-读取稿件) · [File tasks](../03-design/01-runtime-contracts.md#mcp-文件任务)

---

## Public installer

The following command installs the public GitHub release. Local version 3.0.0 is distributed separately.

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh | bash
```

The installer automatically:

- Detects `~/.claude/skills`, `~/.codex/skills`, `~/.agents/skills`, `~/.gemini/skills`, `~/.openclaw/skills`, and `~/.hermes/skills`
- Shows an interactive multi-select list and defaults to installing into every detected Skill root
- The selector supports `Up/Down` to move, `Space` to toggle, `a` to toggle all, and `Enter` to confirm
- Installs or updates each selected Skill directory to the GitHub `latest release`
- Installs one shared binary at `~/.local/bin/asr-tool`
- Reuses one shared model directory at `~/.cache/whisper/`
- Prepares ASR, VAD, and speaker models during installation; inference works offline
- Tries to install `ffmpeg` automatically and falls back to manual instructions only if no package manager is available
- Adds `~/.local/bin` to PATH automatically when needed

Notes:

- macOS / Linux: run the command above in your terminal
- Windows: run it in Git Bash; after installation, `asr-tool` is available from Git Bash, PowerShell, and `cmd`
- If an existing Skill directory has local modifications, the installer exits with an error instead of overwriting your changes

---

## Model

The installer prepares the models. After building from source, or when models are missing, run:

```bash
asr-tool --prepare-models
```

Only model preparation downloads files. Transcription never downloads models or calls a cloud service. Copy the entire model directory to provision an offline machine.

- Default model: `ggml-large-v3-turbo-q8_0.bin` (~800MB)
- Live model: `streaming-zipformer-bilingual-zh-en-2023-02-20` (about 200MB), prepared by `--prepare-models`
- Default directory: macOS/Linux `~/.cache/whisper/`, Windows `%USERPROFILE%\\.cache\\whisper\\`
- Discovery strategy: prefer `ggml-large-v3-turbo-q8_0.bin`; if missing, auto-discover `ggml-large-v3*.bin` in the same directory
- Additional models: `ggml-silero-v6.2.0.bin`, `segmentation.onnx`, and the default `3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx`. Existing `wespeaker_en_voxceleb_resnet34_LM.onnx` files remain compatible.
- Pass `-m /path/to/models` for both preparation and transcription to use a custom directory

Manual download (macOS/Linux):
```bash
mkdir -p ~/.cache/whisper && curl -fL -o ~/.cache/whisper/ggml-large-v3-turbo-q8_0.bin "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q8_0.bin"
```

For a Core ML comparison build, configure with `-DASR_ENABLE_COREML=ON` and run `asr-tool --prepare-models` to prepare the encoder. To switch an existing Core ML build directory to Metal, reconfigure with `-DASR_ENABLE_COREML=OFF`.

Manual download (Windows PowerShell):
```powershell
$dir = "$env:USERPROFILE\.cache\whisper"; New-Item -ItemType Directory -Force -Path $dir | Out-Null; curl.exe -fL -o "$dir\ggml-large-v3-turbo-q8_0.bin" "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q8_0.bin"
```

---

## Usage

### 1) In Claude Code / Codex

You can use a direct prompt, for example:

```text
Please transcribe /path/video_path.mp4 to text.
```

### 2) asr-tool Binary

```bash
asr-tool recording.mp3
```

```bash
asr-tool meeting.m4a -o transcript.txt
```

```bash
asr-tool audio.mp3 -l zh -p "drug names, test items"
```

```bash
asr-tool audio.mp3 -m /data/models/whisper
```

```bash
asr-tool video.mov -f srt -o subtitles.srt
```

For local live transcription from the default macOS microphone:

```bash
asr-tool --live -p "project names, model names, domain terms" -o meeting-live.jsonl
```

The default live command emits JSONL provisional, revision, and final events. It uses a
local streaming recognizer for early text and locally re-decodes completed
utterances with the Turbo model. Both models are prepared by the explicit
`asr-tool --prepare-models` command; inference never calls a cloud service.

For mixed Mandarin and English on macOS, the source build also supports
`asr-tool --live --x-asr -o mixed-live.jsonl`. Reuse the desktop X-ASR weights
or run `bash tools/setup/setup-x-asr.sh` once from the repository root. This option
delivers punctuated streaming text directly, with no Whisper review. It can
take longer to show the first words. Omit `-p`, `-m` and explicit language
selection. Concatenate adjacent nonempty final segments without a separator
when the second carries `join_previous: true`.

Default `.txt` output is saved beside the input, with numeric suffixes for
occupied names. The program automatically
selects the transcript and groups consecutive speech into paragraphs with time
positions and anonymous speaker labels. Internal review markers stay in JSON;
there is no manual correction step. Use `-o meeting.json`,
`-o meeting.srt`, or `-o meeting.vtt` to select the format; explicit `-f` takes
precedence. An occupied path supplied with `-o` returns an error and preserves the existing file.

## Meetings

```bash
asr-tool meeting.mp4 -p "MAP, rolling hours, cycle, graph" -f json -o meeting.json
```

Speaker labels are assigned across the entire recording in first-occurrence order (`speaker_1`, `speaker_2`, ...). They are anonymous and apply to this file only. Use the existing `-p` prompt for industry terminology; keep it short and relevant. The final 160 tokens are retained.

VAD skips silence and prefers pauses as window boundaries. Windows do not overlap; a small amount of accepted text carries context forward. Automatic language selection uses continuity only when current audio weakly favors a switch and still supports the previous language. Clear switches retain the original language. Low-confidence or repetitive windows are decoded again locally. Candidates that change numbers or negations, substantially rewrite the text, or increase repetition are rejected. JSON includes `corrections` with the original and accepted replacement text; `confidence` is a token score, not an accuracy estimate.

Local ERes2Net is the default speaker model. Existing WeSpeaker installations continue to work offline; `asr-tool --prepare-models` updates the cache. No speaker count, threshold, or configuration file is required. Acoustic alignment places text on the speaker timeline. When alignment fails, the complete utterance is kept together and receives a speaker only if the evidence is consistent throughout; otherwise its speaker is unknown. `--no-speakers` skips diarization and the additional alignment. JSON adds `speaker_model`, the independent `speaker_turns` timeline, and per-segment `review_reasons`. Public meeting evaluation and limitations are documented in [EVALUATION.md](../07-research/experiments.md).

Overlapping speech has `overlap: true`; uncertain text has `needs_review: true`. Uncertain speakers are `null`. Brief interjections, distant microphones, and simultaneous speech can still cause errors; the tool does not separate voices. Use `--no-speakers` to skip diarization. Missing speaker models produce a warning and text-only output; missing ASR/VAD models produce an error.

File transcription retains original and normalized PCM, requiring about 440MiB per hour, plus about 220MiB per hour for the temporary WAV and additional model and inference memory. At least 8GB RAM is recommended for long meetings.

## Build and Test

```bash
cmake -B .cache/build/native -DCMAKE_BUILD_TYPE=Release
cmake --build .cache/build/native --parallel 4
ctest --test-dir .cache/build/native --output-on-failure
.cache/build/native/asr-tool --prepare-models
```

Build dependencies are pinned. Models are excluded from Git. See [third-party licenses](../06-licensing/components.md) and [local meeting validation and limitations](../04-testing/meeting-validation.md).
