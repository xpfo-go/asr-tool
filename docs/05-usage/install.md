# 安装与升级

## 使用 3.10.0 安装脚本

在项目根目录执行 `bash install.sh`。脚本下载当前发布版，自动识别已有的 Agent 配置目录。没有检测到 Agent 时只装 CLI。Windows 可以使用 Git Bash。PowerShell 脚本由打包工具生成。

| 用途 | Bash | PowerShell |
| --- | --- | --- |
| 首次本机转写时再下载模型 | `bash install.sh` | `.\install.ps1` |
| 提前准备离线转写 | `bash install.sh --download-models` | `.\install.ps1 -DownloadModels` |
| 使用远程服务器 | `bash install.sh --remote-only` | `.\install.ps1 -RemoteOnly` |
| 只安装 CLI | `bash install.sh --cli-only` | `.\install.ps1 -Client CLI` |

安装器会复用已有的 Python 3.11+、uv 和 FFmpeg，缺少时下载到用户目录。已有 `ASR_SERVER` 时默认按远程客户端安装，跳过本机模型和 FFmpeg。远程模式会提前准备 CLI 和 MCP 的文件上传依赖。

提前准备会下载默认文件转写所需的模型和推理环境，准备 MCP 和 HTTP 依赖，再用临时生成的两秒音频跑一次离线推理。安装器检查结果文件和推理设备，不读取用户录音。选择 CUDA 后验证失败会返回非零状态。检查驱动和显存后重试，或显式设置 `ASR_QWEN_DEVICE=cpu`。翻译、其他识别模型等可选功能在使用时单独准备。

## 使用 3.9.0 发布包

安装包只带程序和运行脚本，模型放在共享缓存。从 [GitHub Releases](https://github.com/xpfo-go/asr-tool/releases/latest) 下载对应平台的文件。

| 使用环境 | 安装方式 |
| --- | --- |
| macOS 桌面 | 打开 `asr-desktop-macos-arm64.dmg`，将需要的应用拖入 Applications。菜单里的「检查更新」按需查询 GitHub，下载后退出应用再替换。 |
| Bash | 下载 `install.sh`，运行 `bash install.sh --both` 安装 CLI 和两个 Skill。仅安装命令行用 `--cli-only`。 |
| Windows PowerShell | 安装 Python 3.11 或更高版本、FFmpeg 和 uv，运行 `.\install.ps1 -Client Both`。只装 CLI 时省略参数。 |
| winget | 下载 `xpfo-go.asr-tool.yaml`，用 `winget install --manifest .\\xpfo-go.asr-tool.yaml` 安装。需要启用本地清单支持。 |
| Homebrew | 见 [Homebrew](#homebrew)。 |
| uv 或 pipx | 下载对应系统和架构的 wheel。在下载目录运行 `uv tool install ./asr_tool-3.9.0-py3-none-macosx_15_0_arm64.whl`，或将 `uv tool install` 替换成 `pipx install`。 |

## 安装时下载模型

3.9.0 的 Bash 和 PowerShell 脚本在首次交互安装时检查本机缓存。还缺模型时，终端会列出名称和下载量。输入 `y` 立即下载，直接回车就等到第一次转写。模型和运行环境已经齐全时会跳过这一步。想更换缓存位置，请在安装前[设置缓存目录](../../README.md#1-安装-skill)。

| 选择 | Bash | Windows PowerShell |
| --- | --- | --- |
| 现在下载 | `bash install.sh --both --download-models` | `.\install.ps1 -Client Both -DownloadModels` |
| 稍后下载 | `bash install.sh --both --skip-models` | `.\install.ps1 -Client Both -SkipModels` |

这两组选项也适用于只装 CLI 或只选一个 Skill。升级和无人值守安装默认跳过下载。选了立即下载，脚本会调用新安装的 `asr-tool setup`，按本机配置准备文件转写所需的模型和运行环境。模型大小不含 Python 依赖。

下载失败时脚本返回非零状态，已经装好的 CLI 和 Skill 可以继续用。解决问题后运行 `asr-tool setup` 即可重试。要提前准备会议或听写模型，见[首次准备](cli.md#首次准备)。首次安装 Skill 后重启 Agent 会话。

升级时运行新版脚本。Bash 脚本可迁移未修改的 Git 版 Skill。PowerShell 只替换带受管标记的 Skill，旧仓库可先移到客户端技能目录外保留。卸载前先[移除 MCP 注册](agents.md#一条命令注册-mcp)，随后运行 `bash install.sh --uninstall` 或 `.\install.ps1 -Uninstall`。包管理器安装的程序通过原包管理器卸载。

## Homebrew

Apple Silicon Mac 需要 macOS 15 或更新版本。项目提供配方文件。要用 Homebrew 安装 CLI，可以先创建自己的本地 Tap，再把配方放进去。

```bash
brew tap-new --no-git local/asr-tools
curl -fsSL https://github.com/xpfo-go/asr-tool/releases/latest/download/asr-tool.rb -o "$(brew --repo local/asr-tools)/Formula/asr-tool.rb"
```

```bash
brew install local/asr-tools/asr-tool
```

Homebrew 安装 CLI、Python、uv 和 FFmpeg。运行 `asr-tool setup` 可提前准备默认模型。需要 Skill 时使用上面的脚本安装方式。

## 生成渠道文件

从仓库根目录执行，示例使用 macOS 发布构建。

```bash
tools/dev build
out=build/releases/v3.10.0
python3 tools/packaging/package-cli.py "$(tools/dev path)" "$out"
python3 tools/packaging/package-skill.py "$out"
python3 tools/packaging/channels.py "$out" v3.10.0 --tap build/releases/homebrew-tap
tools/dev package --output "$out/desktop"
bash tools/packaging/dmg.sh "$out/desktop" "$out/asr-desktop-macos-arm64.dmg"
```

渠道生成器读取目录中的各平台 CLI 压缩包。macOS 包生成 Homebrew 配方，Windows 包生成 PowerShell 脚本和 winget 清单，每个平台都生成 CLI wheel。独立的 [Python 客户端](http.md#模型预热和-python-客户端)可在各平台使用。清单引用相应版本的 GitHub 附件，测试公开安装前需先发布同一批压缩包。

正式签名时，打包和生成 DMG 的进程都要设置 `ASR_CODESIGN_IDENTITY` 为 Developer ID Application 证书名。另将 `ASR_NOTARY_PROFILE` 指向用 `xcrun notarytool store-credentials` 配好的钥匙串配置。脚本对磁盘映像签名、等待公证并验证票据。本地测试使用 `ASR_CODESIGN_IDENTITY=-`，不设置公证配置。
