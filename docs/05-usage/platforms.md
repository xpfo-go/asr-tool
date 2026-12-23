# Windows 和 Linux

[3.10.0 下载](https://github.com/xpfo-go/asr-tool/releases/tag/v3.10.0) · [命令行](cli.md) · [Agent 接入](agents.md) · [HTTP API](http.md)

## 各平台支持范围

Windows 和 Linux 与 Mac 共用文件任务、字幕导出、MCP 和 HTTP 接口。x86-64 用户可以下载对应的 ZIP 包，解压后保留同目录的动态库和 `asr-resources`。准备 Python 3.11 或更高版本、[uv](https://docs.astral.sh/uv/getting-started/installation/) 和 FFmpeg。Linux ARM64 可从源码构建或[用 Docker 部署](#docker-部署)。

## Windows 安装和升级

从 3.4.3 起，Windows 安装脚本把 CLI、托盘程序、DLL 和资源安装到用户主目录下的 `.local/share/asr-tool/cli`。升级时保留原有的 Hugging Face 模型缓存。

在 PowerShell 里运行下面的命令。脚本会自动安装 CLI 和检测到的 Agent 所需的 Skill。

```powershell
irm https://github.com/xpfo-go/asr-tool/releases/latest/download/install.ps1 | iex
```

只需要 CLI 时，下载 [install.ps1](https://github.com/xpfo-go/asr-tool/releases/latest/download/install.ps1)，运行 `.\install.ps1 -Client CLI`。Git Bash 用户可用 [Bash 安装脚本](install.md#使用-3100-安装脚本)。

重开终端和 Agent 后，用 PowerShell 核对实际运行的程序。

```powershell
Get-Command asr-tool -All
where.exe asr-tool
asr-tool --version
asr-tool models path
asr-tool hardware
asr-tool models plan portable
```

Git Bash 用 `type -a asr-tool`。旧版 3.4.1、3.4.2 放在用户主目录下 `.local/bin` 的文件原样保留。若仍命中旧程序，检查别名、其他 PATH 项及 MCP 的固定路径。不要按通配符删除共享目录中的 DLL。

更新独立安装时，脚本先在同一磁盘的临时目录验证包内容、版本和 CPU 后端，再切换目录。如果 Windows 提示文件被占用，请退出 CLI 和托盘程序后重试。上一版保存在同级的 `previous-*` 目录。确认新版可用后，可按安装日志清理旧备份。需要回滚时，先退出程序，把当前目录改名，再将选定备份改名为 `cli`。

卸载时只处理确认由安装器创建且含 `.asr-tool-release` 的私有目录和对应备份，移除用户 PATH 和用户主目录内 `.bashrc` 中该目录的条目。其他应用、旧共享目录和 Hugging Face 模型缓存不随之删除。

## 模型和硬件加速

先看当前机器适合哪个模型，再决定是否提前下载。直接转写时，程序也会自动准备缺少的依赖和权重。

```bash
asr-tool models plan portable
asr-tool models download portable
asr-tool task run datasets/meeting.wav --qwen -l zh --progress
```

[Transformers 适配器](../../src/adapters/recognition/qwen/transformers_task.py)加载 Qwen 官方的 [0.6B](https://huggingface.co/Qwen/Qwen3-ASR-0.6B-hf) 或 [1.7B](https://huggingface.co/Qwen/Qwen3-ASR-1.7B-hf) 权重。它与 MLX 共用 60 秒分窗、静音跳过、生成超限后拆窗重试和中英混说复核。普通话默认用中文提示，英文为主用 `-l auto`，需要核对中英混说用 `-l zh-en`。

下表是[自动选择的内存预算](../../src/domains/models/portable.py)。按从上到下的顺序选择满足条件的一行。主存和单张显卡的显存都取当时的可用量。数字用于决定是否尝试加载，实际峰值还取决于录音、驱动和运行时。

| 设备 | 模型 | 可用主存 | 单卡可用显存 |
| --- | --- | --- | --- |
| NVIDIA CUDA | 1.7B | 5 GiB | 6 GiB |
| NVIDIA CUDA | 0.6B | 3 GiB | 3 GiB |
| CPU | 1.7B | 12 GiB | — |
| CPU | 0.6B | 6 GiB | — |

- 默认转写在 Qwen 不满足条件时选 Whisper。明确指定 `--qwen` 后，如果无法加载，命令会报告错误。`--whisper` 直接使用 Whisper，默认分析说话人，`--no-speakers` 关闭分析。
- 设置 `ASR_QWEN_DEVICE=cpu` 或 `cuda` 固定设备，`ASR_QWEN_SIZE=0.6b` 或 `1.7b` 固定模型。两项默认都是 `auto`。在 Mac 上做 CPU 对照时，另设 `ASR_QWEN_RUNTIME=transformers`。Mac 的会议模式和事实复核仍使用 MLX。
- NVIDIA 需要能运行 PyTorch CUDA 12.8 的驱动和 `nvidia-smi`。Qwen 的加速由 PyTorch 提供。要给 Whisper 启用 CUDA，安装 CUDA Toolkit，在新的构建目录使用 `-DASR_ENABLE_CUDA=ON`，再用 `asr-tool hardware` 查看设备。
- `models plan portable` 显示选中的权重大小，不含 Python 环境。模型放在[共享缓存](cli.md#模型)。离线前运行 `models download portable`，中英复核另需 `models download stream`。离线运行时设置 `ASR_OFFLINE=1`。
- Transformers 输出的段落时间取自识别窗口，回听以整窗为单位。Mac 的词级对齐、`--qwen-meeting` 和 `--review` 依赖 MLX。

### Windows 上的 Whisper CUDA 构建

Windows 发行包随附 MSVC 运行库。Qwen 通过 PyTorch 使用 CUDA，Whisper 默认用 CPU。若要让 Whisper 使用 NVIDIA 显卡，请从源码构建 CUDA 版。

准备 Visual Studio 2022 的 C++ 桌面工具、Windows SDK 和 CUDA Toolkit，在 x64 开发者 PowerShell 里运行。以下命令使用本机显卡的计算能力，换显卡时应重新选择目标架构。

```powershell
cmake -S . -B build/cache/windows-cuda -G "Visual Studio 17 2022" -A x64 -DASR_ENABLE_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=native
cmake --build build/cache/windows-cuda --config Release --parallel 4
python tools/packaging/package-cli.py build/cache/windows-cuda build/releases/cuda
Expand-Archive build/releases/cuda/asr-tool-windows-x86_64.zip build/releases/whisper-test
$asr = (Resolve-Path build/releases/whisper-test/asr-tool.exe).Path
& $asr hardware
& $asr .\meeting.wav --whisper --no-speakers --whisper-device cuda -o .\cuda.json
```

完整解压并保留 `ggml-cuda.dll`、cudart、cuBLAS 和 cuBLASLt。驱动由操作系统提供。检查日志中的 `whisper_backend_init_gpu: using CUDA0 backend` 和 JSON 的 `decoding_settings.selected_backend`。没有可用 GPU 时用 `--whisper-device auto` 回退 CPU。强制选择 CUDA 时会报告失败。Qwen 使用独立的 PyTorch 环境。

## Linux 服务

Ubuntu 24.04 上安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)，再构建 CPU 版本。需要 Python 3.12、SQLite 3.38 以上和 OpenSSL。

```bash
sudo apt-get update
sudo apt-get install -y build-essential git cmake ninja-build libsqlite3-dev libssl-dev openssl python3 python3-venv ffmpeg curl
cmake -S . -B build/cache/linux -G Ninja -DCMAKE_BUILD_TYPE=Release -DASR_ENABLE_CUDA=OFF
cmake --build build/cache/linux --parallel 4
export PATH="$PWD/build/cache/linux:$PATH"
asr-tool hardware
asr-tool models plan portable
asr-tool mcp --help
```

```bash
audio="$PWD/datasets/meeting.wav"
asr-tool task run "$audio" --no-speakers
asr-tool task list
asr-tool serve --audio "$audio"
```

服务监听本机 8765 端口。另开终端按 [HTTP 调用](http.md#从请求到结果)提交和取稿。也可以直接把 `asr-tool mcp --audio "$audio"` 注册为 [stdio 服务](agents.md#注册本机-mcp)。HTTP 用 `qwen` 指定 Qwen 原稿，`native` 指定 Whisper 原稿，`native-meeting` 增加说话人分析。

开发构建的任务保存在 `build/user-data/tasks`。安装后的程序默认使用 XDG 数据目录下的 `asr-tool`，未配置时使用用户目录下的 `.local/share/asr-tool`。设置 `ASR_TASK_DIRECTORY` 可以指定独立的私有目录，权限应为 0700。同一任务库一次执行一项转写。部署容器时让应用用户拥有该目录，并单独挂载共享模型缓存。

## Docker 部署

先安装 [Docker](https://docs.docker.com/get-started/get-docker/) 和 Compose v2。使用 NVIDIA 显卡还需要宿主机驱动和 NVIDIA Container Toolkit。启动脚本会检查这些条件，不安装宿主机软件。

从仓库根目录任选一条命令。加 `--download-models` 会在容器里准备默认模型，验证离线转写，再以离线模式启动服务。模型和推理环境保存在同一个命名卷中。

```bash
bash tools/deployment/start.sh
bash tools/deployment/start.sh --download-models
bash tools/deployment/start.sh --nvidia --download-models
```

也可以直接使用 [Compose 配置](../../tools/deployment/compose.yaml)。

```bash
docker compose -f tools/deployment/compose.yaml --profile cpu up -d --build
curl -fsS http://127.0.0.1:8765/v1/health
```

有 NVIDIA Container Toolkit 的 Linux x86-64 主机可将 `cpu` 换为 `nvidia`。该配置让 Qwen 使用 CUDA，Whisper 使用 CPU。首次识别按需安装对应的 PyTorch 环境。启动前可设置 `ASR_QUALITY=fast`、`ASR_KEEP_ALIVE=10m` 或 `ASR_PORT`。用同一 profile 执行 `down` 停止服务并保留命名卷。

也可以直接构建自动选型镜像。容器以普通用户运行，默认接收上传，不需要映射录音目录。命名卷 `asr-cache` 保存模型和运行环境，`asr-data` 保存上传内容和任务。镜像不含模型。

```bash
docker build -f tools/deployment/Dockerfile -t asr-tool:local .
docker run --rm --name asr-local -p 127.0.0.1:8765:8765 \
  -v asr-cache:/cache -v asr-data:/data asr-tool:local
```

使用 NVIDIA Container Toolkit 时，在 `docker run` 的镜像名之前加 `--gpus all`。要单独验证 CPU，加入 `-e ASR_QWEN_DEVICE=cpu`。容器内的 HTTP 服务监听所有网卡，示例只向宿主机回环地址发布端口。请使用可信的容器网络。

在另一终端检查选型，或直接[上传录音](http.md#上传文件)。

```bash
docker exec asr-local asr-tool models plan portable
ASR_SERVER=http://127.0.0.1:8765 asr-tool task list
```

想共享已有的服务器目录时，在镜像名前加 `-v "$PWD/datasets/inbox:/inbox:ro"`，镜像名后加 `serve --inbox /inbox`。该模式会关闭上传。

[镜像构建工作流](../../.github/workflows/container.yml)按需构建 Linux x86-64 和 ARM64 镜像，手动勾选 `publish` 才推送到 GHCR。自动版标签为 `sha-` 加完整提交号，CPU 和 NVIDIA 版分别追加 `-cpu` 和 `-nvidia`。

## Windows 听写预览

解压 `asr-tool-windows-x86_64.zip`，双击 `asr_windows_dictation.exe` 启动听写。要使用下方的 Agent 示例，在解压目录打开 PowerShell，先运行 `$asr = (Resolve-Path .\asr-tool.exe).Path`。

从源码构建时，另需 Visual Studio 2022 的 C++ 桌面工具、Git 和 CMake。在仓库根目录运行以下命令。

```powershell
cmake -S . -B build/cache/windows -G "Visual Studio 17 2022" -A x64 -DASR_ENABLE_CUDA=OFF
cmake --build build/cache/windows --config Release
$bin = (Resolve-Path .\build\cache\windows\Release).Path
$asr = Join-Path $bin 'asr-tool.exe'
& $asr models plan portable
& "$bin\asr_windows_dictation.exe"
```

托盘程序启动时加载 X-ASR。把光标放进标准 Windows 文本框，按 Ctrl + Alt + 空格开始听写，再按一次定稿。右键托盘图标可以关闭自动写入。密码框、只读框、已有选区、焦点或光标变化时只保留预览。浏览器和自绘编辑器可从小窗选中复制。关闭小窗会停止采音，退出托盘程序会释放模型。

### PowerShell 远程转写

在工作站[启动上传服务](http.md#上传文件)，建立 SSH 隧道后，在 Windows 上运行下面的命令。服务端启用鉴权时，请先[配置访问令牌](http.md#可选的访问令牌)。

```powershell
& $asr .\meeting.mp4 --server http://127.0.0.1:8765 -o .\meeting.srt
```

### PowerShell 接入 Agent

用安装脚本安装后，先运行 `$asr = (Get-Command asr-tool.exe).Source`。手动解压的用户在解压目录运行 `$asr = (Resolve-Path .\asr-tool.exe).Path`。把录音名换成自己的文件。选择一个客户端注册 MCP。要单独启动 HTTP 服务，使用最后一行。

```powershell
$audio = (Resolve-Path .\datasets\meeting.wav).Path
& $asr task run $audio --qwen --progress
codex mcp add asr -- $asr mcp --audio $audio
claude mcp add --scope local --transport stdio asr -- $asr mcp --audio $audio
& $asr serve --audio $audio
```

开发构建的任务保存在 `build/user-data/tasks`，安装后的任务保存在当前用户的 LocalAppData 下。CLI、MCP 和 HTTP 都可以通过任务 ID 取稿。关闭任务进程会终止它启动的推理进程。

## 复现验证

使用一段有清晰语音的开发录音。先准备 Qwen，再运行 `asr-tool mcp --help` 缓存服务依赖。测试使用临时任务库和本机端口，检查未授权访问、取消、重试、录音指纹和不同入口返回的稿件。

```bash
asr-tool models download portable
asr-tool mcp --help
python3 tests/integration/server_roundtrip.py "$(command -v asr-tool)" datasets/meeting.wav qwen
```
