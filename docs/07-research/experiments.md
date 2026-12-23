# 公开评测与研究记录

[Windows 与 NVIDIA 实测](experiments/windows-nvidia.md)覆盖可选 Whisper CUDA 包、Transformers 设备对照和 X-ASR 原速回放。

This repository keeps developer-only public evaluations for local ASR and
speaker diarization. Data, models, generated transcripts, and reports stay in
the ignored `datasets/` directory. Earlier reports refer to the original `.cache/evaluation/` location. The current acceptance thresholds
and test coverage are tracked in the
[product goals](../01-requirements/02-product-goals.md),
[Benchmark plan](../04-testing/04-benchmark.md) and [project status](../08-progress/current.md).

The October 2026 RC reports below document the prerelease candidate and its
frozen inputs. The local meeting follow-up and its stage regression are in
[ACCURACY-2026-10-16.md](meeting-accuracy.md).

以下按原记录顺序归档。历史命令、版本及结论均以当时为准。

## 分组查阅

- [硬件分档、连续听写与焦点输入](experiments/30-hardware.md)
- [本机纠错、连续听写与跨平台运行](experiments/29-runtime.md)
- [推理设备对照与实时识别回放](experiments/28-inference.md)
- [单声道交付、事实核听与收敛消融](experiments/01-delivery.md)
- [语言提示、分窗、参考数据与指标](experiments/02-baselines.md)
- [原生识别候选](experiments/03-native.md)
- [说话人模型与语音覆盖](experiments/04-speakers.md)
- [普通话、中英混说与 FireRed](experiments/05-mixed.md)
- [数字格式、说话人状态与实时回放](experiments/06-live.md)
- [翻译选型、本地纠错与实时限制](experiments/07-translation.md)
- [语音归一化、翻译事件与故障恢复](experiments/08-stream.md)
- [跨语言稳定性、远场归属与队列](experiments/09-coverage.md)
- [重叠定位、弱发言与翻译复核](experiments/10-overlap.md)
- [静音、内存与长文件耗时](experiments/11-file.md)
- [编码复用、重试与性能对照](experiments/12-encoder.md)
- [原稿、模型尺寸、分窗和整句遗漏](experiments/13-windows.md)
- [阵列辅助与普通话切窗](experiments/14-array.md)
- [历史上下文、近讲与全场对照](experiments/15-context.md)
- [强制对齐、归属与插话顺序](experiments/16-alignment.md)
- [短语回听与空间分离](experiments/17-separation.md)
- [单声道参考、商务电话、金融视频与术语](experiments/18-mono.md)
- [低音量听写、单声道会议与双语复核](experiments/19-dictation.md)
- [跨语言遗漏、局部复核和连续语音](experiments/20-omission.md)
- [开发集审计、停顿与双语听写](experiments/21-streaming.md)
- [第二路发言、整场归属和事实分歧](experiments/22-meetings.md)
- [听写显示、去混响与模型精度](experiments/23-enhancement.md)
- [静音、双路恢复、交付候选与金额核听](experiments/24-final.md)
- [普通话数字写法、跨场景选型和断句消融](experiments/25-scenario-ablation.md)
- [实时预览、稳定文字与定稿](experiments/26-stable-delivery.md)
- [单声道会议核听与可信交付](experiments/27-trusted.md)
