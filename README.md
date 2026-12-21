# asr-tool

在 Mac 上把录音、视频和口述内容转成文字。打开会议稿，点时间戳就能听到原话。也可以让 Agent 搜索已授权的稿件，找出相关段落和对应的音频。

[快速开始](#快速开始) · [工作原理](#工作原理) · [Benchmark](#benchmark) · [模型对比](#模型对比) · [项目对比](#项目对比) · [文档与贡献](#文档与贡献) · [参考项目与论文](#参考项目与论文) · [Acknowledgements](#acknowledgements) · [English](docs/05-usage/README_en.md)

| 场景 | 入口 | 用法 |
| --- | --- | --- |
| 录音和视频 | ASR 文件转写 | 打开单声道或立体声文件，保存文字、JSON 稿件或 SRT、WebVTT 字幕 |
| 多人会议 | 中文会议模式 | 按发言人查看段落，回听插话，核对数字和否定词 |
| 实时听写 | ASR Dictation | 按住右 Option 说话，松开后将文字写入当前输入框 |
| 自动化 | CLI 和 MCP | 提交任务、查询进度、检索稿件、按段落截取原音 |

## 快速开始

[3.0.0](docs/releases/v3.0.0.md) 从源码构建。桌面版需要 Apple Silicon、macOS 15 或更新版本、Xcode 命令行工具、Git 和 Python 3。下面用 Homebrew 安装其余工具。在仓库根目录运行。

```bash
brew install cmake ffmpeg uv
tools/dev doctor
tools/dev package
open "build/releases/v3.0.0/ASR 文件转写.app"
```

选择一段录音。普通话和中文夹英文选「中文与混说」，英文为主选「英文为主」。转写完成后，点击段落时间戳回听。保留 JSON 和原音，下次可以从「打开会议稿」继续核对。

首次使用会下载缺少的模型，之后各版本共用缓存。识别在本机完成。听写的联网纠错默认关闭，开启后会将待纠错文字发送给所选服务。离线使用前请先[准备模型和依赖](docs/05-usage/cli.md#模型)。

### 安装公开版 CLI 和 Skill

如果只需要 GitHub 上已发布的命令行工具和 Agent Skill，可以使用安装脚本。它获取最新公开版本。当前 3.0.0 桌面版请按上方步骤从源码构建。

```bash
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/install.sh | bash
```

## 工作原理

文件转写使用 Qwen3-ASR 1.7B 8-bit，在 Apple Silicon 上通过 MLX 每次处理 60 秒音频。对齐模型把文字映射回录音时间。会议模式再标注匿名发言人和重叠区域。实时听写走独立流程，边说边显示文字。[项目导览](docs/02-architecture/project.md)介绍各入口如何共用任务、稿件和模型。

## Benchmark

下表来自 [RC3.3 文件版的 23 份单声道开发回放](docs/04-testing/results.md#文件转写)。测试机为 M2 Pro、16 GB。沿用原始参考稿，关闭文字纠错、额外复核和说话人分析。字错率（CER）和词错率（WER）越低越好。

| 数据集 | 场景 | 份数 | 错误率 | 音频总时长 | 出稿总耗时 |
| --- | --- | ---: | ---: | ---: | ---: |
| SpeechIO | 普通话演讲 | 6 | CER 2.29% | 1,413.35 秒 | 114.63 秒 |
| ASCEND | 中英混说 | 11 | CER 10.82% | 1,163.08 秒 | 119.63 秒 |
| CoVoST | 英文朗读 | 6 | WER 4.50% | 210.48 秒 | 36.33 秒 |

混说中的英文单独计算，WER 为 **24.31%**。在另一次[六段远场会议测试](docs/04-testing/results.md#多人会议)中，文字 CER 为 14.65%，说话人分离错误率（DER）为 30.01%。多人抢话时，建议回听后再引用发言。

3.0.0 沿用了上述文件识别配置。[版本验证记录](docs/04-testing/v3.0.0.md)列出了这次构建、跨入口和非语音测试的结果。以上开发数据已用于选型，独立验收仍待完成。

## 模型对比

从四个开发集各取一份录音，比较两套本地转写方案。各列统一报告 CER，包括英文列。Qwen 固定分窗 60 秒，Nano 按静音位置切分，窗口上限 35 秒。

| 方案 | FLEURS 普通话 | ASCEND 混说 | SpeechIO 演讲 | CoVoST 英文 |
| --- | ---: | ---: | ---: | ---: |
| Qwen3-ASR 1.7B 8-bit | 5.52% | 13.62% | 3.11% | 1.14% |
| Cohere Transcribe 2 Nano 450M | 6.16% | 15.03% | 7.66% | 2.65% |

Qwen 在这四份录音上分别少错 5、10、41、4 个字符，因此保留为文件版默认方案。[对照条件与复现方法](docs/04-testing/results.md#模型对比)

## 项目对比

| 项目 | 主要用途 | 适合的任务 |
| --- | --- | --- |
| asr-tool | macOS 应用、命令行和 MCP 服务 | 从录音生成可回听的稿件，让 Agent 定位原话 |
| [FireRedASR](https://github.com/FireRedTeam/FireRedASR) | 中文、方言和英语识别模型 | 用 Python 或命令行比较 AED 和 LLM 两种识别模型 |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) | C/C++ Whisper 推理库与工具 | 在原生应用中嵌入 Whisper，选择硬件后端和量化模型 |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | 跨平台语音处理工具包 | 自行组合流式识别、语音活动检测和说话人分析 |

## 文档与贡献

[macOS 操作](docs/05-usage/macOS.md) · [命令行与 Agent](docs/05-usage/cli.md) · [项目导览](docs/02-architecture/project.md) · [贡献指南](docs/09-contributing/CONTRIBUTING.md) · [全部文档](docs/Index.md)

## 参考项目与论文

- [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) 提供文件识别和时间对齐模型。[MLX](https://github.com/ml-explore/mlx) 与 [mlx-audio](https://github.com/Blaizzy/mlx-audio) 支持本机推理。
- [Whisper](https://arxiv.org/abs/2212.04356) 和 [whisper.cpp](https://github.com/ggml-org/whisper.cpp) 用于原生转写和交叉核对。[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 支持流式识别和说话人分析。
- [CB-Whisper](https://aclanthology.org/2024.lrec-main.262/) 和 [CTC 关键词检测](https://arxiv.org/abs/2406.07096) 是术语识别研究的参考。更多论文和实验结论见[研究笔记](docs/07-research/literature.md)。

## Acknowledgements

感谢上述项目以及 [FFmpeg](https://ffmpeg.org/)、[Silero VAD](https://github.com/snakers4/silero-vad)、[3D-Speaker](https://github.com/modelscope/3D-Speaker) 的维护者。感谢 ASCEND、SpeechIO、CoVoST、FLEURS 和 AliMeeting 的贡献者提供公开录音和标注。

项目源码采用 [MIT 许可证](LICENSE)。模型、数据和第三方组件按各自的条款使用，详见[组件清单](docs/06-licensing/components.md)和[第三方声明](docs/06-licensing/THIRD_PARTY_NOTICES.txt)。
