# Linux 服务和 Windows 听写预览

以下命令用于 3.2.1 源码，从仓库根目录执行。模型首次使用时按需下载，构建目录不包含权重。

Linux 和 Windows 的 x86-64 预编译包使用 CPU。要为 Whisper 启用 NVIDIA 加速，请安装 CUDA Toolkit，在下方对应平台的 CMake 命令中将 `-DASR_ENABLE_CUDA=OFF` 改为 `-DASR_ENABLE_CUDA=ON`，并使用新的构建目录。运行 `asr-tool hardware` 检查可用设备，用 `--whisper-device cuda` 指定 GPU。Linux ARM64 已实测 CPU 推理。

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

用一段至少数秒、有清晰语音的开发录音。先按上方命令准备模型和 MCP 环境，再运行以下测试。测试新建临时任务库，在回环地址启动服务，检查无令牌和未授权文件的访问限制，随后取消、重试，并通过 CLI、HTTP 和新建的 MCP 会话比对稿件。

```bash
ctest --test-dir build/cache/linux --output-on-failure
python3 tests/integration/server_roundtrip.py "$(command -v asr-tool)" "$audio"
```

## Windows 听写预览

在 x64 Windows 上准备 Visual Studio 2022 的 C++ 桌面工具、CMake 和可通过 `python` 启动的 Python 3.11 以上版本。在 PowerShell 中执行以下命令。

```powershell
cmake -S . -B build/cache/windows -G "Visual Studio 17 2022" -A x64 -DASR_ENABLE_CUDA=OFF
cmake --build build/cache/windows --config Release --target asr_tool asr_windows_dictation
& .\build\cache\windows\Release\asr-tool.exe models download x-asr
& .\build\cache\windows\Release\asr_windows_dictation.exe
```

托盘程序加载 X-ASR 后，按 Ctrl + Alt + 空格开始听写，再按一次停止。快捷键冲突时可用窗口按钮。文字在小窗中实时更新，可选中复制。关闭窗口会停止采音并隐藏窗口，右键托盘图标退出进程并释放模型。

托盘原型是独立构建目标，已在 macOS 上交叉编译为 x86-64 程序。
