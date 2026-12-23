# 对比模型与文件转写流程

[开发环境](../development.md) · [已有结果](../results.md) · [评分和来源隔离](../04-benchmark.md)

## Windows PowerShell

```powershell
python tools/dev bench models --json
python tools/dev bench suites
$env:ASR_BENCH_BINARY = (Resolve-Path .\build\releases\whisper-test\asr-tool.exe).Path
python tools/dev bench run --suite fleurs --case fleurs-cmn-00-replay-dev --model qwen-0.6b --devices cuda,cpu
python tools/dev bench compare --suite mixed --case ascend-spk12-ses1-mixed-dev --models qwen-0.6b,qwen-1.7b --devices cuda
python tools/dev bench run --suite mixed --model whisper-turbo --devices cuda
```

可指定[解压后的程序](../../05-usage/platforms.md#windows-上的-whisper-cuda-构建)或本地构建的可执行文件。使用默认构建时移除 `ASR_BENCH_BINARY`。Transformers 使用产品的 60 秒固定窗口，可指定 `--language zh|en|auto`。强制设备时按实际可用内存检查，Whisper 的设备列表不决定 PyTorch 的可用性。首次编译 meeteval 需从 x64 MSVC 开发者终端运行。

原速回放需将 `ASR_BENCH_BINARY` 指向构建目录的 CLI 并额外构建同目录下的 `live_replay_candidate`。Windows 的 `--offline` 限制模型和数据准备，不提供 macOS sandbox-exec 的系统级断网保证。见[实测步骤](../../07-research/experiments/windows-nvidia.md)。

## 通用命令

从仓库根目录运行。首次运行需要 uv、Python 3.12、FFmpeg 和[构建工具](../development.md)。命令会按需准备评测环境、公开数据和模型。已有模型从共享缓存复用，准备好后加 `--offline` 可离线运行。

## 先跑一条录音

```bash
tools/dev bench models --json
tools/dev bench suites
tools/dev bench compare --models qwen-1.7b-q8,whisper-turbo \
  --suite mixed --case ascend-spk12-ses1-mixed-dev
```

`models --json` 列出离线原稿模型的运行时、语言参数、可选分窗、时间戳能力、权重字节数、版本和许可证。对照时第一个模型是基线。加 `--dry-run` 预览模型和参数，跳过构建、数据准备和推理。指定 `--case` 只限制推理范围，首次仍需获取该数据集的源文件。去掉它即可跑完整开发组。

| 套件 | 输入 | 适合检查 |
| --- | --- | --- |
| `smoke` 或 `controls` | 4 段合成静音、音调和噪声 | 无语音时多写了几个字 |
| `mandarin` 或 `fleurs` | FLEURS 中文 | 普通话原稿 |
| `mixed` 或 `ascend` | ASCEND | 中英混说和英文词错误 |
| `office` | FLEURS 和 ASCEND | 两组分别出表，真实办公录音仍需另验 |
| `meeting` | AliMeeting 和 AMI | 单路会议，可用 `alimeeting` 或 `ami` 单独跑 |
| `full` | 上述五组 | 模型开发回归，下载量较大 |

套件只使用开发数据。独立验证和验收继续使用[来源台账](../04-benchmark.md#独立验证前检查来源)。实时回放用下方的 [live 命令](#对比实时首轮和复核)。

## 比模型或比产品

```bash
tools/dev bench run --model qwen-1.7b-q8 --suite mixed --repeat 3
tools/dev bench run --model qwen-0.6b-q8 --suite mandarin
tools/dev bench run --model whisper-turbo --suite smoke
tools/dev bench run --pipeline transcription --suite mixed
tools/dev bench run --pipeline meeting --suite alimeeting
tools/dev bench regression --baseline v3.0.0 --suite mixed
```

- `--model` 评原始转写，关闭说话人分析。默认用 Qwen 1.7B 8-bit、中文提示和 60 秒固定窗。两个 MLX Qwen 模型都可指定 `--language zh|auto|en` 和 `--window-seconds 20|60|120`。英文录音建议显式选 `en` 或 `auto`。Whisper 保留原生自动语言和分段。两者的差异包含推理策略。
- `cohere-2b-q8` 使用 [Cohere Transcribe 2.0 的 MLX 8-bit 版](https://huggingface.co/mlx-community/cohere-transcribe-2.0-8bit)。默认逐字转写，最长 35 秒，优先在末尾 5 秒内的安静处切分。加 `--word-timestamps` 可检查对齐，单条 JSON 的 `decoding_settings` 给出已对齐数、未对齐数和错误。覆盖率只表示模型返回了多少时间标记，回听误差需另评。
- `--pipeline` 通过 CLI 提交任务，再取回稿件，计入对齐、存储和取稿。英文会议选自动语言，其余选中文。任务库隔离在本轮目录。文件流程要求有文字的录音，会议流程还需要说话人标注。Qwen、Cohere 和文件流程需要 Apple Silicon Mac。
- `regression` 检查本机 `build/releases/v3.0.0` 文件清单和版本，用同一批音频依次跑基线包与当前源码。可用 `ASR_RELEASE_HOME` 指定发布目录。任一组可比较的汇总错误率升高时，写出报告并返回非零状态。性能仅报告，单条退化另列。产品硬指标见[验收标准](../01-acceptance-criteria.md)。

## 区分原稿质量和推理速度

```bash
tools/dev bench compare --suite mixed --quality-only \
  --models qwen-1.7b-q8,cohere-2b-q8,qwen-0.6b-q8,whisper-turbo
tools/dev bench compare --suite mixed --case ascend-spk12-ses1-mixed-dev \
  --models qwen-1.7b-q8,qwen-0.6b-q8,cohere-2b-q8 --warm-runs 2
tools/dev bench run --suite mixed --model cohere-2b-q8 --word-timestamps
```

`--quality-only` 只比较原稿。默认性能测试遇到 macOS 内存警告立即停止。只测质量时，进程树 RSS 上限从 8 GiB 收紧到 4 GiB，允许最多 15 秒的连续警告，严重压力仍立即停止。每条启动前最多等 60 秒恢复正常。报告保留资源日志，隐藏速度比较。

`--warm-runs 2` 在同一进程内加载一次模型，首先转写一次，再用同一段音频解码两次。两次都必须与首次原稿一致。报告单列加载、首次解码、热解码和 MLX 分配峰值。热解码 RTF 等于追加解码总耗时除以追加音频总时长。它不能预测一次 CLI 调用的完整耗时。仅 MLX 原稿模型支持此选项，不能与 `--quality-only` 合用。

## 对比实时首轮和复核

```bash
tools/dev bench live --suite mixed --case ascend-spk12-ses1-mixed-dev
tools/dev bench live --suite mixed --models zipformer,x-asr --unpaced
tools/dev bench live --suite mixed --models x-asr --review none --endpoint-ms 1600 --unpaced
tools/dev bench live --suite mixed --models x-asr --review none --endpoint-ms 800 --unpaced
```

用相同单声道录音比较 Zipformer 和 X-ASR。默认保留连续识别状态，`--restart` 在每个端点重置。首轮取每次断句时的文字。默认用 Whisper 复核两种首轮模型。产品里的 X-ASR 直接交付原稿，复现时选 `--models x-asr --review none`，此时不会准备或加载 Whisper。逐条看字符错误增减和英文 WER，检查复核是否误改。

`--endpoint-ms` 控制识别出文字后等待多少毫秒的尾部静音。默认值 1600 与产品保持一致。实验值 800 仅改变这一项，保留原有最长发言和无文字时的断句规则。两种回放都统计参考片段结束后，识别器还要接收多长的音频才触发覆盖该片段的最后一次断句。该指标包含模型前瞻，不能当作墙钟延迟。2 秒内断句比例的分母保留无输出片段。

默认原速回放，按人工片段起点到首次文字变化、片段结束到定稿分别统计延迟，汇总表列出最差一条的 P95。缺失输出单列在 JSON。片段边界可能含静音，首段文字还需核对内容。加速回放 `--unpaced` 沿用只测质量的内存限制，跳过延迟统计。加速会改变复核队列负载，真实麦克风体验须另测。

将上面最后两次命令打印的报告目录分别填入 `base` 和 `trial`，复算同一批片段的变化。

```bash
base=datasets/reports/bench-...  # 1600 毫秒
trial=datasets/reports/bench-... # 800 毫秒
.venv/lab-*/bin/python -B -m lab.experiments.dictation.endpoint_ablation \
  "$base/x-asr" "$trial/x-asr" datasets/cases
```

程序核对音频、参考、模型、可执行文件和原始事件，要求两次直接出稿的配置只有静音阈值不同。结果列出忽略空白后文字或标点变化的录音、桌面文本行数，以及按相邻标注间隔计算的 2 秒内断句变化。`gained` 表示从超时转为及时，`lost` 表示从及时转为超时。见[混说和自然对话的对照](../../07-research/experiments/25-scenario-ablation.md)。

也可以让 `base` 和 `trial` 都用 1600 毫秒，第二次只加 `--sentence-endpoints`。同一复算程序会检查两组均使用连续 X-ASR，仅有这一项改变。去掉两次命令中的 `--unpaced` 可测原速延迟。

```bash
tools/dev bench live --suite mixed --models x-asr --review none --offline --unpaced
tools/dev bench live --suite mixed --models x-asr --review none --offline --unpaced --sentence-endpoints
```

## 对比听写纠错

复用上面第一条命令生成的原始事件。把报告目录填入 `base`。在 Mac 上用 Swift 包的正式客户端编译[回放程序](../../../lab/experiments/dictation/correction_replay.swift)，先用 `off` 一次得到纯 ASR 和内置整理两份成绩。以下示例使用 Bash。

```bash
base=datasets/reports/bench-...
swift_dir="$(tools/dev path)/swift"
swift build --package-path src/apps/macos --scratch-path "$swift_dir" -c release
client="$swift_dir/correction-replay"
swiftc -O -parse-as-library -I "$swift_dir/release/Modules" \
  lab/experiments/dictation/correction_replay.swift \
  "$swift_dir"/release/{DictationCore,CorrectionAdapters,TOMLDecoder}.build/*.swift.o -o "$client"

export ASR_LOCAL_CORRECTION_ENGINE=off
.venv/lab-*/bin/python -B -m lab.experiments.dictation.correction_scores \
  "$base/off" --replay "$client" --events "$base/x-asr"
```

要测大模型，先在回环地址启动并预热[指定服务](../../05-usage/macOS.md#文字纠错)，核对权重和端口。下面以 Ollama 为例。换引擎时改为 `llama.cpp` 或 `mlx-lm`，并给每次运行使用新目录。记录服务版本、实际权重和量化方式，模型别名无法唯一标识权重。

```bash
export ASR_LOCAL_CORRECTION_ENGINE=ollama
.venv/lab-*/bin/python -B -m lab.experiments.dictation.correction_scores \
  "$base/ollama" --replay "$client" --events "$base/x-asr"
.venv/lab-*/bin/python -B -m lab.experiments.dictation.correction_scores \
  "$base/off" "$base/ollama" --events "$base/x-asr"
```

最后一条命令只复算，服务可关闭。`--events` 后可追加同一配置下其他录音的报告目录。程序先核验开发集、原音、参考稿、运行清单和事件指纹，再逐段比对原稿。输出包含每组错误数、请求结果、延迟分位数和相对原稿改善或退步的录音数。`off` 没有发起请求，延迟分位数为 `null`。[五档对照结果](../../07-research/experiments/29-runtime.md)

## 改变一个或多个参数

修改[实验配置示例](../../../lab/experiments/recognition/window-ablation.toml)，或直接运行下面的命令。模型、窗口和语言取所有组合，第一组为基线。重复多轮时轮换首个模型，串行执行。遇到不支持的选项会在推理前停止。

```bash
tools/dev bench run --experiment lab/experiments/recognition/window-ablation.toml --dry-run
tools/dev bench run --experiment lab/experiments/recognition/window-ablation.toml
```

## 阅读结果和复用旧报告

每次在 `datasets/reports/bench-*` 下新建目录。`plan.json` 记录配置与设备，`comparison.md` 给出对照表，`comparison.json` 提供指标和逐条字符错误差值。各子目录保留原始结果、日志与评分。字符错误拆为漏字、插字、替换，另列最差录音。多组有声原稿还会在 `reference_only` 下给出事后分析。按录音取各配置平均字符错误的最小值再汇总，可估计整份录音自动选模型最多能改善多少。此值用到了参考稿，不能作为识别成绩。

原稿评测中断后，重复原命令并加 `--resume` 指向首行输出的整轮目录。例如首次跑下面第一条，发生中断时用实际目录替换第二条的 `bench-...`。

```bash
tools/dev bench run --model cohere-2b-q8 --suite mixed --offline
tools/dev bench run --model cohere-2b-q8 --suite mixed --offline --resume datasets/reports/bench-...
```

续跑会核对实验参数、设备、模型、代码、评分环境、输入和已完成的逐条记录。只跳过通过核验的录音。文件交付、版本回归和实时回放需要重新运行。

产品模型按 `models path` 返回的资源目录核对 `resource.key` 和脚本、注册表内容。Visual Studio 多配置构建的资源通常在 `Release` 上一级，Ninja 和解压包通常在程序同级。缺少指纹请重新构建或完整解压。资源、Windows DLL、实际推理环境或可见设备清单改变后需另起一轮。独立外部适配器沿用其自身的程序和权重校验。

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

## 记录听写硬件配置

`tools/dev bench live` 在每个模型回放前后运行 `asr-tool hardware`。`comparison.json` 记录参考稿指纹、设备、内存、错误数和字符总数。`comparison.md` 展示峰值内存和压力变化。设备清单描述 Whisper 的可用后端，流式首轮用 CPU。用[同一组原速回放](../../07-research/experiments/30-hardware.md)核对不同机器上的结果。

## 同一模型对比设备

```bash
tools/dev bench compare --models whisper-turbo --devices metal,cpu \
  --suite mixed --case ascend-spk12-ses1-mixed-dev --offline
```

示例使用本机已有的权重和开发录音。首次准备时去掉 `--offline`。NVIDIA CUDA 构建可将 `metal,cpu` 换成 `cuda,cpu`。先加 `--dry-run` 检查计划，再运行原命令。单设备用 `bench run --model whisper-turbo --devices cpu`。

`--devices` 支持单独的 `whisper-turbo` 或一组 Transformers Qwen。评测会核对指定设备、稿件中的执行设备以及 Whisper 加载日志或 Qwen 张量位置。Qwen 使用产品环境的 PyTorch 清单，允许在仅含 Whisper CPU 后端的包上使用 CUDA。需要支持运行环境清单的新版 CLI。

`plan.json` 保留硬件快照。续跑核对设备索引、型号、总容量和推理环境版本等稳定字段，允许空闲内存和显存随时间变化。逐条报告的 `execution` 区分请求和实际执行。自动选择可以随可用资源切换。若同组不同录音或重复轮次使用不同设备、精度或运行环境，报告标记 `mixed_devices`，列出各配置次数，保留按参考长度汇总的 CER、WER，隐藏整组速度、RTF 和加载、解码时间。需要设备性能结论时请指定 `cpu,cuda` 分组重跑。旧报告只能呈现当时保存的证据。

用相反顺序复跑可检查顺序影响。设备切换可能改变候选和复核次数，需同时看 CER、删除数和耗时。[本机对照记录](../../07-research/experiments/28-inference.md)

## 对比推理引擎

例如要检查自己修改的推理引擎有没有引入漏字，可以把原版和修改版分别包装成符合上节协议的程序，指向同一份权重。下面的路径是示例，先预览计划。

```bash
tools/dev bench compare --suite mixed --models upstream,tuned \
  --adapter upstream build/upstream-asr build/shared-weights \
  --adapter tuned build/tuned-asr build/shared-weights --dry-run
```

两个程序在 JSON 的 `model` 字段中分别返回 `upstream` 和 `tuned`。在 `decoding_settings` 中记录引擎版本、实际设备、精度、语言、分窗和解码参数。确认程序与权重路径可用后，去掉 `--dry-run` 运行。预览只检查计划，不加载程序或权重。

第一轮固定设备和权重，只换引擎构建。第二轮固定引擎，在支持的设备上分别测 CPU 和 GPU。若需转换权重或改变量化，另列结果。外部程序的单次调用包含启动成本，常驻服务的热推理和并发请求延迟需要在服务中单独测量。
