# 对比模型与文件转写流程

[开发环境](../development.md) · [已有结果](../results.md) · [评分和来源隔离](../04-benchmark.md)

从仓库根目录运行。首次运行需要 uv、Python 3.12、FFmpeg 和[构建工具](../development.md)。命令会按需准备评测环境、公开数据和模型。已有模型从共享缓存复用，准备好后加 `--offline` 可离线运行。

## 先跑一条录音

```bash
tools/dev bench models
tools/dev bench suites
tools/dev bench compare --models qwen-1.7b-q8,whisper-turbo \
  --suite mixed --case ascend-spk12-ses1-mixed-dev
```

第一项是基线。加 `--dry-run` 预览模型和参数，跳过构建、数据准备和推理。指定 `--case` 只限制推理范围，首次仍需获取该数据集的源文件。去掉它即可跑完整开发组。

| 套件 | 输入 | 适合检查 |
| --- | --- | --- |
| `smoke` 或 `controls` | 4 段合成静音、音调和噪声 | 无语音时多写了几个字 |
| `mandarin` 或 `fleurs` | FLEURS 中文 | 普通话原稿 |
| `mixed` 或 `ascend` | ASCEND | 中英混说和英文词错误 |
| `office` | FLEURS 和 ASCEND | 两组分别出表，真实办公录音仍需另验 |
| `meeting` | AliMeeting 和 AMI | 单路会议，可用 `alimeeting` 或 `ami` 单独跑 |
| `full` | 上述五组 | 模型开发回归，下载量较大 |

套件只使用开发数据。独立验证和验收继续使用[来源台账](../04-benchmark.md#独立验证前检查来源)。实时回放有独立的[评测程序](../../../lab/benchmarks/live_evaluate.py)。

## 比模型或比产品

```bash
tools/dev bench run --model qwen-1.7b-q8 --suite mixed --repeat 3
tools/dev bench run --model qwen-0.6b-q8 --suite mandarin
tools/dev bench run --model whisper-turbo --suite smoke
tools/dev bench run --pipeline transcription --suite mixed
tools/dev bench run --pipeline meeting --suite alimeeting
tools/dev bench regression --baseline v3.0.0 --suite mixed
```

- `--model` 评原始转写，关闭说话人分析。默认用 Qwen 1.7B 8-bit、中文提示和 60 秒固定窗。两个 Qwen 模型都可指定 `--language zh|auto|en` 和 `--window-seconds 20|60|120`。英文录音建议显式选 `en` 或 `auto`。Whisper 保留原生自动语言和分段。两者的差异包含推理策略。
- `--pipeline` 通过 CLI 提交任务，再取回稿件，计入对齐、存储和取稿。英文会议选自动语言，其余选中文。任务库隔离在本轮目录。文件流程要求有文字的录音，会议流程还需要说话人标注。Qwen 和文件流程需要 Apple Silicon Mac。
- `regression` 检查本机 `build/releases/v3.0.0` 文件清单和版本，用同一批音频依次跑基线包与当前源码。可用 `ASR_RELEASE_HOME` 指定发布目录。任一组可比较的汇总错误率升高时，写出报告并返回非零状态。性能仅报告，单条退化另列。产品硬指标见[验收标准](../01-acceptance-criteria.md)。

## 改变一个或多个参数

修改[实验配置示例](../../../lab/experiments/recognition/window-ablation.toml)，或直接运行下面的命令。模型、窗口和语言取所有组合，第一组为基线。重复多轮时轮换首个模型，串行执行。遇到不支持的选项会在推理前停止。

```bash
tools/dev bench run --experiment lab/experiments/recognition/window-ablation.toml --dry-run
tools/dev bench run --experiment lab/experiments/recognition/window-ablation.toml
```

## 阅读结果和复用旧报告

每次在 `datasets/reports/bench-*` 下新建目录。`plan.json` 记录配置与设备，`comparison.md` 给出对照表，`comparison.json` 提供指标和逐条字符错误差值。各子目录保留原始结果、日志与评分。发生内存压力时任务停止，可检查已完成的单条记录。

字错率和词错率按参考单位数加权。负差值表示错误减少。静音没有字符分母，只报告插字数。RTF 为耗时除以录音时长。P50 和 P95 按每轮总耗时计算，只有一轮时两者相同。每条录音启动新进程，模型报告的加载和解码时间单列。采样 RSS 是进程树的内存估计，未覆盖全部 GPU 分配。

已有两份完整的模型评测目录时，可直接重建对照表。把下列路径替换为包含 `manifest.json` 和 `report.json` 的子目录。

```bash
tools/dev bench report datasets/reports/run-a datasets/reports/run-b
```

命令核对评分版本、录音、参考稿、逐条结果和日志指纹。样本缺失或版本不一致时停止。历史报告保留原来的运行时间，比较速度前请核对设备和运行条件。

## 接入研究模型

已有推理程序可用一层薄适配器接入，无需先改产品。只运行自己信任的本地程序。下面的名称和路径为占位示例。

```bash
tools/dev bench compare --suite mixed --models qwen-1.7b-q8,trial \
  --adapter trial build/trial-asr build/trial-weights
```

框架以 `trial-asr AUDIO -m WEIGHTS -f json -o OUTPUT --no-speakers` 调用可执行文件。权重目录须含可校验的模型文件。程序将以下结构写入 OUTPUT，时间单位为秒，分段文字拼接后须等于原稿。请在 `decoding_settings` 写明实际运行时和解码选项。

```json
{
  "model": "trial",
  "duration": 2.5,
  "language": "zh",
  "text": "会议开始",
  "segments": [{"start": 0.1, "end": 2.3, "speaker": null, "text": "会议开始"}],
  "decoding_settings": {"backend": "example"}
}
```

模型名须与登记名一致。音频时长来自实际输入。程序只接收推理参数，参考稿由评分程序读取。通用适配器只评原始文字，会议归属和端到端交付另测。
