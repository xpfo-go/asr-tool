# Linux 服务和 Windows 听写预览

[3.2.1 下载](https://github.com/xpfo-go/asr-tool/releases/tag/v3.2.1) · [命令行](cli.md) · [Agent 接入](agents.md)

## 各平台支持范围

Windows 和 Linux 的文件转写都用 Whisper。x86-64 发布包提供 CPU 版本，Linux ARM64 需要从源码构建。下面的构建命令都在仓库根目录执行。模型在第一次转写时下载，多个版本共用缓存。

| 功能 | Windows x86-64 | Linux x86-64 和 ARM64 |
| --- | --- | --- |
| 转写本地文件、导出字幕 | `asr-tool.exe` | `asr-tool` |
| Codex 和 Claude Code Skill | 调用本机 CLI | 调用本机 CLI |
| 保存任务、取消和重试 | 不支持 | `asr-tool task` |
| 启动本机 MCP 或 HTTP 服务 | 不支持 | `asr-tool mcp` 和 `asr-tool serve` |
| 桌面应用 | 需单独编译托盘听写原型 | 无 |

想在 Windows 上使用 MCP 或 HTTP，可以让 Mac 或 Linux 主机运行服务，再从 Windows [通过 SSH 隧道连接](http.md#从另一台电脑访问)。录音需要放在服务端并授权，接口不接收客户端的本地路径。

### 模型和硬件加速

asr-tool 目前通过 [MLX 和 mlx-audio](../../src/modelctl.py) 运行 Qwen3-ASR，支持 Apple Silicon。[Qwen3-ASR 官方](https://github.com/QwenLM/Qwen3-ASR)还提供 Transformers 和 vLLM 后端，3.2.1 的 CLI 尚未接入这两种实现。

在 NVIDIA 机器上使用 Whisper 时，先安装 CUDA Toolkit。把下面对应平台的 CMake 命令改为 `-DASR_ENABLE_CUDA=ON`，指定新的构建目录，后续编译和运行命令也用这个目录。用 `asr-tool hardware` 检查可用设备，转写时加 `--whisper-device cuda` 指定 GPU。

## Linux 服务

Ubuntu 24.04 上安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)，再构建 CPU 版本。需要 Python 3.12、SQLite 3.38 以上和 OpenSSL。

```bash
sudo apt-get update
sudo apt-get install -y build-essential cmake ninja-build libsqlite3-dev libssl-dev openssl python3 python3-venv ffmpeg curl
cmake -S . -B build/cache/linux -G Ninja -DCMAKE_BUILD_TYPE=Release -DASR_ENABLE_CUDA=OFF
cmake --build build/cache/linux --parallel 4
export PATH="$PWD/build/cache/linux:$PATH"
asr-tool hardware
asr-tool models download native
asr-tool mcp --help
```

```bash
audio="$PWD/datasets/meeting.wav"
asr-tool task run "$audio" --no-speakers
asr-tool task list
export ASR_HTTP_TOKEN="$(openssl rand -hex 32)"
asr-tool serve --audio "$audio"
```

服务监听本机 8765 端口。另开终端使用相同的令牌，按 [HTTP 调用](http.md#从请求到结果)提交和取稿。也可以直接把 `asr-tool mcp --audio "$audio"` 注册为 [stdio 服务](agents.md#注册本机-mcp)。Linux 使用 Whisper，HTTP 的 `native` 只转文字，`native-meeting` 另做说话人分析。省略模式时默认分析说话人。

开发构建的任务保存在 `build/user-data/tasks`。安装后的程序默认使用 XDG 数据目录下的 `asr-tool`，未配置时使用用户目录下的 `.local/share/asr-tool`。设置 `ASR_TASK_DIRECTORY` 可以指定独立的私有目录，权限应为 0700。同一任务库一次执行一项转写。部署容器时让应用用户拥有该目录，并单独挂载共享模型缓存。

### 验证

我们在 Ubuntu 24.04 ARM64 容器里用 CPU 测过任务提交、取消和重试，并通过 CLI、MCP 和 HTTP 读取了同一份稿件。

用一段至少数秒、有清晰语音的开发录音。先按上方命令准备模型和 MCP 环境，再运行以下测试。测试新建临时任务库，在回环地址启动服务，检查无令牌和未授权文件的访问限制，随后取消、重试，并通过 CLI、HTTP 和新建的 MCP 会话比对稿件。

```bash
ctest --test-dir build/cache/linux --output-on-failure
python3 tests/integration/server_roundtrip.py "$(command -v asr-tool)" "$audio"
```

## Windows 听写预览

Windows 发布包只含命令行程序和运行所需的库与资源。托盘原型使用 X-ASR，和 Mac 的文件转写、听写应用分开开发。

在 x64 Windows 上准备 Visual Studio 2022 的 C++ 桌面工具、CMake 和可通过 `python` 启动的 Python 3.11 以上版本。在 PowerShell 中执行以下命令。

```powershell
cmake -S . -B build/cache/windows -G "Visual Studio 17 2022" -A x64 -DASR_ENABLE_CUDA=OFF
cmake --build build/cache/windows --config Release --target asr_tool asr_windows_dictation
& .\build\cache\windows\Release\asr-tool.exe models download x-asr
& .\build\cache\windows\Release\asr_windows_dictation.exe
```

托盘程序加载 X-ASR 后，按 Ctrl + Alt + 空格开始听写，再按一次停止。快捷键冲突时可用窗口按钮。文字在小窗中实时更新，可选中复制。关闭窗口会停止采音并隐藏窗口，右键托盘图标退出进程并释放模型。

托盘原型已在 macOS 上交叉编译为 x86-64 程序。
