# asr-tool 需求与实现约束

本文定义 CLI 与转写 Skill 的现有约束。桌面端场景和共同验收入口见 [用户场景与产品边界](01-product-scope.md)。

CLI 和 Skill 支持普通录音、视频音轨和多人会议。macOS 和 Linux 还支持保存任务、重试以及通过 MCP 和 HTTP 取稿。

## 使用与隐私

- `asr-tool meeting.mp4` 在原文件旁输出文本。Apple Silicon 默认使用 Qwen，不分析说话人。中文会议加 `--meeting` 可生成匿名编号。Linux 和 Windows 默认使用 Whisper 并分析说话人，加 `--no-speakers` 可跳过。
- 程序自动选定结果并直接交付稿件，不增加人工矫正、挑选候选或填写算法参数等使用步骤。
  识别质量问题通过程序内部改进解决，不转嫁给用户。
- 识别在本机完成。使用 Agent 时，客户端可取得获授权的文字和音频，详见[接入指南](../05-usage/agents.md)。
- 首次使用按功能准备模型。已校验文件跨安装复用。显式离线时禁止下载，缺失时报告所需文件。仅需原生文字时可传 `--no-speakers`。

- 文件转写提供术语提示 `-p/--prompt` 时自动选用 Whisper。提示最多使用末尾 160 tokens。
- macOS 实时模式使用 `asr-tool --live` 和默认麦克风，输出 JSONL；用户只需可选 `-p`，按 `Ctrl-C` 结束。
- Qwen 默认使用中文提示，英文或语言未知时用 `-l auto`。Whisper 默认逐窗口检测语言。
- 输出支持 `text/json/srt/vtt`，保留 `-o/-m/-v`；`--no-speakers` 可跳过说话人分析。
- 默认输出在原文件旁；`-o` 扩展名自动选择格式，`-f` 优先。路径错误和覆盖原音频提前拒绝。
- 普通会议文本按连续发言整理段落，保留时间位置、说话人及未知/重叠状态。
  内部复核标记、精确原因与原文变更由 JSON 保存，不作为正文中的人工任务。

[安装与快速开始](../../README.zh-CN.md#快速开始) · [CLI 参数与模型](../05-usage/cli.md)

## 本地处理链路

### Apple Silicon 默认文件转写

Qwen3-ASR 1.7B 8-bit 通过 MLX 运行，按 60 秒独立分窗识别，再对齐文字与原音。文件任务会保存可复用的识别进度。详见[文件选项](../../src/domains/transcription/file_options.hpp)与[命令示例](../05-usage/cli.md)。

### Whisper 文件转写

1. FFmpeg 仅允许本地文件/管道协议，转换为 16kHz 单声道 float32 WAV，读取全录音 PCM。
   文件转写自动平滑音量，最大增益 10 倍、目标峰值 0.95，用于 VAD 和 ASR；
   VAD 合并原始音频与增强音频检测到的语音区间，保留两路检测结果的覆盖范围。
   说话人分析仍读取未增强的 PCM。两路样本数必须相同，不改变时间轴。
   实时采集和本地实时复核不使用该文件预处理，也不增加用户参数。
2. Silero VAD 检测语音，优先在停顿处划分不超过 26 秒的窗口。窗口不重叠，
   避免不可靠的词级时间戳在边界造成漏字。保留最多 64 tokens 的已接受文本作为上下文，
   长停顿或低置信度窗口后清空。
3. sherpa-onnx 对整场录音分段、提取 ERes2Net 声纹并聚类，自动估计人数；编号按首次出现排列。
   保留旧 WeSpeaker 缓存的离线兼容，阈值随模型在内部选择。
   不识别真实姓名，不跨文件保存声纹，不做声源分离。
4. whisper.cpp 使用本地 large-v3 模型转写，默认 large-v3-turbo q8。低分或明显重复的
   窗口用 beam search 重解码；候选需提高 token 分数、保留数字和否定词、不增加重复，
   忽略大小写和常见标点后的字符编辑比例不超过 25%。
   文件初稿完成后，对局部连续低分窗口追加自动重解码，比较改动区域的分数。
   追加复核不参与后续初稿的上下文和随机状态；实时路径保留原有流式/本地复核机制。
   这些规则只能保守筛选，不能证明语义正确。
5. 默认按声学时间对齐文字和说话人；对齐失效时保留整句，标记近似时间。
   只有全句说话人证据一致时才分配标签，否则整句未知，禁止按文字插值推断换人位置。
   `--no-speakers` 跳过说话人分析和额外声学对齐。
6. 写出结果。JSON 提供 `speaker`、`overlap`、`needs_review`、`confidence`、
   `review_reasons`、`speaker_turns`、`speaker_model`、`corrections`、`decoding_stats` 和 `warnings`。
   时间对齐风险与文字低分分开标记；token 分数不是识别正确率。

### macOS 实时转写

实时模式由 AVAudioEngine 采集并重采样到单声道 16 kHz；采集队列有界，先输出流式 provisional，默认用本地 Turbo 模型复核并输出 revision/final。可选 `--x-asr` 自动识别中英混说，直接交付带标点原稿。采集或输出失败以失败状态结束；单句复核失败保留原文并在 final 中记录 `review_failed`，继续处理后续语音。
队列满时明确记录未复核状态，不能静默丢音频。

## 资源与平台

- Apple Silicon 上的 Whisper 默认优先使用 Metal。Core ML 构建用于开发对照。
  说话人分析目前使用 CPU，两个推理线程。
- Linux/Windows 的 ASR 通过动态后端加载 CUDA，不能加载时使用 CPU。
  运行 `asr-tool hardware` 查看本机可用的后端。
- Whisper 文件转写的原始与增强 PCM 合计约每小时 440 MiB，临时 WAV 约每小时 220 MiB，此外还有模型、中间张量及聚类内存。
  内存随录音长度增长；临时文件在读取结束或异常时清理。
- 音视频解码需要 FFmpeg。准备模型需要 Python 3 和 curl，从 Hugging Face 下载权重需要 uv 或 huggingface_hub。MLX 环境和 MCP 服务使用 uv。
- `--live` 需要 macOS 麦克风权限；默认流式模型由 `--prepare-models` 准备，X-ASR 可用 `models download x-asr` 预热。
- 模型和测试录音不提交到 Git。依赖和许可见 [第三方组件](../06-licensing/components.md)。

## 验收边界

- 禁止网络的系统环境中完成真实录音转写。
- 无人工参考稿的会议和短录音用于集成验证，不报告 CER/WER 提升。
- 公开会议评测固定来源、区间、校验值；未知说话人计为漏判、包含重叠区间，报告 DER/JER。
  逐字稿只来自人工参考标注；开发评测工具不成为产品运行依赖，见 [实验记录](../07-research/experiments.md)。
- 单元测试覆盖分段所有权、时间戳退化、UTF-8/英文词拼接、重复词保留、
  不确定/重叠说话人、数字与否定保护、四种输出和写入失败。
- 远场、短插话、同声发言及中英文术语仍可能错误，保留复核标记和纠错前后文本。

退出码：`0` 成功，`1` 参数/输入错误，`2` FFmpeg 缺失，`3` 模型加载失败，
`4` 转写或输出失败，`130` 文件任务被取消。
