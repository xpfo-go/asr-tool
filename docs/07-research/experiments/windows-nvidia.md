# Windows 与 NVIDIA 实机记录

2026-12-23，在一台 Windows 11 企业版 LTSC x64（26100）上进行。基线为 94395b7，开发期间合入 46e360b 的缓存迁移。以下均为公开开发集结果，保留官方参考稿和基础 ASR 原稿。没有经过润色，也没有使用独立验收集调参。

## 机器和发布包

- i7-13700F，16 核 24 线程，内存 15.76 GiB，开始时可用约 6.76 GiB，磁盘可用约 250 GiB。初始 Hugging Face 缓存无所需权重，后续从同一缓存复用。
- RTX 3060，12288 MiB，初始占用 1097 MiB。576.88 驱动支持 CUDA 12.9。Whisper 用 Toolkit 12.8.93 编译，PyTorch 2.10.0+cu128 使用自己的 CUDA 12.8 运行时，另备 CPU 环境。Transformers 5.27.1。
- Python 3.12.16、uv 0.14、FFmpeg/ffprobe 9.1、CMake 3.31.6、VS 2022 MSVC 14.44、SDK 10.0.26100、Ninja Release，计算能力 86。未依赖系统安装的 Toolkit。
- 正式 Windows ZIP 校验通过。3.4.1 SHA-256 为 `5ca1d1b59b6328f5c4944e1026d708d5f99ff63ce5bbc2f02048f820bee87861`，3.4.2 为 `36eaa2e6034c003734c0e04cd6e3d8e9491825bf16a1484bd12d691c4f43c4f0`。两者的 hardware 都只列出 Whisper CPU。3.4.1 的 Qwen 0.6B 已能用 CUDA 解码。
- 3.4.1 在本机 VC 14.34 下连 `--version` 都退出 0xc0000142。单独加载 ONNX Runtime 报 1114，应用目录配套 VC 14.44 后通过。后来系统运行库升至 14.52，旧包也能启动。58e5f0a 用 CMake 的 InstallRequiredSystemLibraries 随包部署，并修复 GBK 环境下 MSVC 编译测试源码的问题。
- 原包强制 Whisper CUDA 退出 4。58e5f0a 让可选构建携带动态后端及 cudart、cuBLAS、cuBLASLt，保留 CPU 默认。新包解压到含中文和空格的目录，PATH 仅含 System32 时验证版本和硬件。CPU ZIP 9,810,716 字节，CUDA ZIP 614,621,886 字节。体积差距大，暂不在常规 CI 下载 Toolkit。安装步骤见[平台指南](../../05-usage/platforms.md)。

## 对照结果

9f1603b 复用产品 CLI，按模型注册表校验权重与版本。Qwen 使用 zh、60 秒固定窗，Whisper 使用原生自动语言及分段，均关闭说话人。设备对照保持同模型相同配置。跨模型比较包含语言和分段策略差异。下表为 FLEURS 的 fleurs-cmn-00-replay-dev（308.2 秒），每项一轮。端到端包含进程和模型加载，不含下载。RTF 为端到端秒数除以音频秒数，RSS 为约 50 ms 间隔采样的进程树峰值，可能重复计算共享内存。

|模型与设备|CER %|端到端秒|RTF|RSS GiB|加载 / 解码秒|
|---|---:|---:|---:|---:|---:|
|Whisper turbo CPU|4.878|487.641|1.582|1.200|未拆分|
|Whisper turbo CUDA|4.750|10.657|0.035|0.445|未拆分|
|Qwen 0.6B CPU|5.263|127.609|0.414|4.422|2.922 / 115.781|
|Qwen 0.6B CUDA|5.263|29.109|0.094|2.269|2.235 / 16.312|
|Qwen 1.7B CUDA|5.520|35.250|0.114|4.628|5.484 / 18.406|

注册表权重分别为 0.815、1.457、3.796 GiB。Qwen 1.7B CPU 未满足 12 GiB 可用内存门槛，强制配置被拒绝。早期与编译并发的 0.6B CUDA 单次耗时达 67.78 秒，不和顺序对照合并。部分早期 Windows 报告仅有单调时钟，缺少第二时钟核对，耗时只作观察值。后续对照墙钟与单调时钟，保留原偏差限值。

ASCEND 的 ascend-spk12-ses1-mixed-dev（58.46 秒），每项一轮。

|模型与设备|混说 CER %|英文词 WER %|端到端秒|
|---|---:|---:|---:|
|Whisper CPU|16.279|27.692|106.672|
|Whisper CUDA|18.605|32.308|4.157|
|Qwen 0.6B CPU|11.628|26.154|44.937|
|Qwen 0.6B CUDA|11.628|27.692|18.922|
|Qwen 1.7B CUDA|12.920|23.077|26.047|

Whisper 在这条混说上切到 GPU 后 CER 增加 2.326 个百分点。Qwen 0.6B 两种设备的总错误相同，漏字、插字、替换分别从 11/13/21 变成 12/14/19。1.7B 英文词更好但整体 CER 更高。样本不足以修改默认模型、显存预算或断句阈值。

### 批量与长录音

|开发集|配置|条数 / 音频秒|主要错误率|端到端秒 / RTF|
|---|---|---:|---|---:|
|FLEURS|Whisper CUDA|18 / 5003.0|CER 7.855%|187.926 / 0.038|
|ASCEND|Whisper CUDA|11 / 1163.1|CER 26.474%，英文词 WER 47.676%|68.892 / 0.059|
|AliMeeting 单声道|Whisper CUDA|6 / 10830.7|CER 36.632%|468.022 / 0.043|
|AMI ES2004b|Qwen 0.6B CUDA，en|1 / 2345.5|WER 21.529%|255.422 / 0.109|

每组一轮，按参考长度汇总。AliMeeting 漏字 17974、插字 475、替换 4244，R8007_M8010_MS803 最差 CER 55.426%。不建议把这类会议原稿直接当纪要。AMI 加载 2.468 秒、解码 241.610 秒。四条无语音控制样本上 Whisper CPU、CUDA 和 Qwen 0.6B CUDA 均零插字。未对数字、金额、日期、否定词和术语单独建立可靠分母。未测说话人归属，不能据此报告 DER 或 cpCER。

### 12 秒短音频重复测试

取同一 FLEURS 首条前 12 秒，已缓存模型，每次新进程。3.4.1 Whisper CPU 单次 23.00 秒，auto 25.18 秒。新构建交替运行三次，CPU 中位 24.018 秒（23.58–24.57），CUDA 2.344 秒（2.29–2.40），约 10.25 倍。auto 单次 2.352 秒选择 CUDA。日志显示 CUDA0 加载 873.62 MB 并用于推理。平均 CPU 时间占 24 个逻辑核的约 30–31% 和 4%。200 ms 采样整卡占用从约 1.3 GiB 到 2455–2538 MiB，利用率峰值 82%，CPU 对照期间整卡也曾达到 82%，不能把整卡利用率归给单个进程。隐藏 GPU 时 auto 完成 CPU 转写，强制 cuda 退出 4 并提示检查驱动、可见设备和 DLL。

4ab5e30 在生成前后检查模型、输入张量和输出 token 的设备，报告成功生成次数和 PyTorch 分配器峰值。合入 3.4.2 后重复三次。

|配置|端到端中位及范围（秒）|加载 / 解码中位秒|CUDA 分配 / 预留峰值 MiB|
|---|---|---:|---:|
|0.6B CPU|13.734（13.656–14.625）|2.531 / 3.375|无|
|0.6B CUDA|13.531（13.407–15.343）|2.203 / 0.937|1589 / 1654|
|1.7B CUDA|16.766（16.031–19.907）|5.250 / 0.984|3982 / 4044|

GPU 两组均为 cuda:0、BF16，各组分配峰值三次不变，进程结束后整卡回到 1219–1425 MiB。短文件中进程准备成本抵消了部分解码收益。没有连续常驻数小时的泄漏结论。自动配置在显存充足时使用 1.7B CUDA。没有可靠的首次下载计时，未制造真实显存耗尽。

## 任务、远程服务与听写

- d56820a 补齐本地任务 TXT 标准输出。用实际任务 ID 取消、resume、retry，核对列表和状态。UTF-8 的 JSON、TXT、SRT、VTT 均可读，12 秒样本字幕覆盖 0–12 秒，Qwen 为窗口级时间，未验证逐词定位。FFmpeg 转成 MP3、M4A 和带画面的 MP4 后均能转写，MP3 出现同音字差异。
- a88b948 为 Windows CI 准备 ffprobe 并运行无模型远程测试。缺失时上传探测曾返回 503。本机独立进程和任务目录、127.0.0.1 回环实测 stdio、REST、Streamable HTTP MCP、OpenAI 转写、WebSocket PCM 回放、分片续传及 SHA-256、多令牌隔离、排队取消、重启和过期。MP4 经 `--server` 和 `ASR_SERVER` 两种入口均返回 cuda:0 稿件和一致的源文件摘要。没有跨物理机测试。Skill 只核对调用约定和底层 CLI，未做两个 Agent 宿主的端到端验收。
- X-ASR CPU 按原速回放上述 ASCEND 样本，连续模式、1600 ms 端点、不复核。10 个参考片段都有首轮变化及定稿，CER 14.987%，峰值 267.7 MiB。首字 P50/P95 为 0.496/1.107 秒，结束至定稿 6.122/9.883 秒。仅 2 段在 2 秒内断句，断句后等待 P95 为 0.216 秒。优先研究端点等待，需同时防止误切。
- 托盘程序两轮离线加载、快捷键注册、关闭隐藏及菜单退出通过。专用双进程 Unicode EDIT 测试限制目标为自建控件并模拟前台归属，密码、只读、选区和光标变化均阻止写入，普通控件写入中英混合文本。未向用户窗口输入。真实前台切换、实际热键录音、麦克风权限和断开、IME、高 DPI、多屏仍需交互验证。
- 隐藏 CUDA 设备后默认转写实际使用 0.6B CPU。未在物理无显卡主机、其他 GPU、Debug 构建上验证。MSVC Release CPU 与 CUDA 各通过 24 项 CTest。

## 合并前回归

沿用同一台机器、模型缓存和 ASCEND 的 ascend-spk12-ses1-mixed-dev。下表对比初测和修复后的进程端到端秒数，未计入环境清单探测和模型准备。两轮的 CER 和英文词 WER 分别相同。

|配置|初测秒|回归秒|CER %|英文词 WER %|
|---|---:|---:|---:|---:|
|Whisper CPU|106.672|110.499|16.279|27.692|
|Whisper CUDA|4.157|4.243|18.605|32.308|
|Qwen 0.6B CPU|44.937|46.257|11.628|26.154|
|Qwen 0.6B CUDA|18.922|18.925|11.628|27.692|
|Qwen 1.7B CUDA|26.047|23.242|12.920|23.077|

表中为单次观察。Qwen 0.6B CUDA 另跑三轮，中位 18.662 秒（18.39–19.50），另一轮为 21.052 秒。Whisper CUDA 另三轮中位 4.430 秒（4.42–4.61），期间也有入口验证。Whisper CPU 与其他负载重叠时曾达 124.909 秒。多次测量有波动，无法排除小幅速度变化。运行环境清单在测量前读取，增加了整轮准备时间。未调整硬件预算、解码参数或评分口径。

自动选择的 Qwen 0.6B 使用 CUDA，隐藏显卡后改用 CPU。将这两份真实结果作为重复轮次输入报告，分别计数一次，CER 11.628%，合并耗时和 RTF 为空。强制 CUDA 时两个引擎均报错。隐藏显卡也会阻止续跑原 CUDA 实验。

将 CPU 包按 Visual Studio 的 Release 布局摆放，保留上一级资源。在第一条控制录音保存后中断。改变 worker 内容、替换或清空资源指纹均不能续跑。还原后只补齐其余三条，完整续跑不重新推理。另从保存的 CPU、CUDA 结果重新生成对照表。

两种 Release 构建各通过 24 项 CTest。两种包都在中文空格路径下验证了安装、重复安装、错误版本拒绝及升级。Git Bash、PowerShell、cmd 和子进程均命中私有 CLI。用 3.4.2 旧包填充公共目录后，原 DLL 哈希保持不变。Codex、Claude Code、Hermes 的 Skill 目录分别调用同一 CLI 和缓存，未启动三个宿主执行对话。未修改实际用户 PATH。

## 复现

先按[平台指南](../../05-usage/platforms.md)准备两个独立构建目录。实测使用 x64 MSVC 开发环境和 Ninja，以下省略已配置的依赖缓存路径。首次需联网准备数据和模型，之后可追加 `--offline`。对照命令和版本回归见[评测入口](../../04-testing/benchmark/quickstart.md)。每轮的 plan、逐条报告、原始结果和比较表保存在本机 datasets/reports，发布时不附录音、模型或用户路径。

```powershell
cmake -S . -B build/cache/windows-cuda -G Ninja -DCMAKE_BUILD_TYPE=Release -DASR_ENABLE_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=86
cmake --build build/cache/windows-cuda --parallel 4
ctest --test-dir build/cache/windows-cuda -C Release --output-on-failure
$env:ASR_BENCH_BINARY = (Resolve-Path build/cache/windows-cuda/asr-tool.exe).Path
python tools/dev bench run --suite fleurs --case fleurs-cmn-00-replay-dev --model whisper-turbo --devices cuda,cpu
python tools/dev bench run --suite mixed --case ascend-spk12-ses1-mixed-dev --model qwen-0.6b --devices cuda,cpu
python tools/dev bench run --suite ami --case ami-ES2004b-full-dev --model qwen-0.6b --language en --devices cuda
python tools/dev bench run --suite alimeeting --model whisper-turbo --devices cuda
cmake -S . -B build/cache/windows-cpu -G Ninja -DCMAKE_BUILD_TYPE=Release -DASR_ENABLE_CUDA=OFF
cmake --build build/cache/windows-cpu --parallel 4
cmake --build build/cache/windows-cpu --target live_replay_candidate --parallel 4
$env:ASR_BENCH_BINARY = (Resolve-Path build/cache/windows-cpu/asr-tool.exe).Path
python tools/dev bench live --suite mixed --case ascend-spk12-ses1-mixed-dev --models x-asr --review none
```
