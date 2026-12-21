# asr-tool for macOS

Transcribe audio and video, dictate into the active text field, and replay the audio behind a transcript. An MCP client can search transcripts and work with recordings you authorize.

[中文](../../README.md) · [Documentation](../Index.md) · [Contributing](../09-contributing/CONTRIBUTING.md)

## Build and run

Version 3.0.0 targets Apple Silicon Macs running macOS 15 or later. Install the Xcode command line tools, Git and Python 3, then run these commands from the repository root.

```bash
brew install cmake ffmpeg uv
tools/dev doctor
tools/dev package
open "build/releases/v3.0.0/ASR 文件转写.app"
```

Choose Chinese for Mandarin with occasional English, or automatic language detection for English recordings. Select a timestamp to replay the original audio. Save the JSON transcript and keep the original recording for later review. For dictation, launch `ASR Dictation.app` and hold right Option while speaking.

Apps and CLI builds share a model cache. First use downloads missing files. Recognition runs locally. Optional online text correction sends text to the configured provider. Builds run inside the project use separate development settings and tasks.

### Published CLI and Skill

The installer fetches the latest public GitHub release. For the 3.0.0 desktop apps, use the source build above.

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh | bash
```

## Benchmark

On an M2 Pro with 16 GB of memory, the RC3.3 file pipeline used Qwen3-ASR 1.7B 8-bit with independent 60-second windows. Text correction and speaker attribution were off.

| Development replays | Files | Error rate |
| --- | ---: | ---: |
| SpeechIO Mandarin presentations | 6 | 2.29% CER |
| ASCEND Mandarin and English | 11 | 10.82% CER |
| CoVoST English reading | 6 | 4.50% WER |

These recordings were used for development. See [benchmark details and model comparisons](../04-testing/results.md) and [3.0.0 verification](../04-testing/v3.0.0.md) for the separate release checks.

## License and credits

[MIT](../../LICENSE) · [Third-party components](../06-licensing/components.md) · [Acknowledgements](../../README.md#acknowledgements)
