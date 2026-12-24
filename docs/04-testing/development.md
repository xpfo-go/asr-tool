# 从源码构建和验证

在仓库根目录运行。Apple Silicon Mac 需要 Xcode 命令行工具、Git、CMake、Python 3、FFmpeg 和 uv。开发环境使用 Python 3.12，uv 按[依赖清单](../../lab/requirements.txt)建立独立环境。仅构建 CLI 不需要评测环境。

## 一个开发入口

```bash
tools/dev doctor
tools/dev build
tools/dev check
tools/dev test
tools/dev package
```

- `doctor` 报告工具、剩余空间和各工作目录。构建后还会显示模型缓存。用 `tools/dev path` 取得当前构建路径。
- `check` 检查文档、版本控制中的资源、安装脚本和评测单测。无需下载识别模型。`test` 另做原生构建、CTest 和 macOS Swift 测试。
- `package` 在 macOS 上运行原生和 Swift 测试，签名并交付两套 App 和命令行入口。默认输出 `build/releases/v3.10.0`，已有目录会拒绝覆盖。可传 `--output build/releases/review`。构建不读取开发录音或复制模型。
- 首次构建联网获取第三方源码和库。已有本机依赖时按[离线构建说明](../05-usage/macOS.md#构建)设置来源。SwiftPM 需另有 TOMLDecoder 缓存。Linux 和 Windows 仍可使用[原生构建脚本](../../tools/build)，Windows 下以 `python tools/dev` 调用。

## 在新机器上复现公开评测

模型对比和版本回归使用 [`tools/dev bench`](benchmark/quickstart.md)。下面的 `eval` 命令保留原生 Whisper 评测入口，也能单独准备数据。

```bash
tools/dev eval --dataset controls --prepare-only
tools/dev eval --dataset ascend --prepare-only
tools/dev eval --dataset ascend
tools/dev eval --dataset ascend --offline
```

第一条生成合成对照。第二条首次下载 ASCEND 并校验源文件。第三条构建本机 CLI，补齐所需 Whisper 等模型，运行开发回归并打印报告目录。最后一条要求构建依赖、环境、模型和数据都已就绪。macOS 在识别子进程额外禁网。每轮写入新标签，保留原评分和版本指纹。

[数据清单](../../lab/datasets/manifests)包括 `controls`、`ascend`、`fleurs`、`alimeeting` 和 `ami`。只准备指定数据集，部分公开源含多个划分。请先确认许可与磁盘空间。保留分片以便续传，文件 SHA-256 不符时不生成样本。开发命令只选择开发案例。独立验证和验收沿用[来源隔离与原始计分要求](04-benchmark.md)，需显式提供先前来源记录。

## 数据位置和清理

以下相对路径从项目根目录算起。`build/`、`datasets/`、`.venv/` 由 Git 忽略。新机器按需下载依赖和语料。运行 `tools/dev doctor` 查看当前路径。

| 内容 | 默认位置及规则 |
|---|---|
| 验证集和评测报告 | `datasets/` 中的 `sources/` 存公开源，`cases/` 存样本，`reports/<批次>/` 存文件、实时及 VAD 评测输出。可显式设置 `ASR_LAB_HOME`。报告可能包含文字和本机路径 |
| Python | `.venv/` 下分开放置评测、MLX 和文件版 MCP 环境。可用 `ASR_LAB_PYTHON` 指定已有评测解释器 |
| 编译缓存 | `build/cache/<平台>-<架构>/release/` 存 CMake 和 SwiftPM 产物。`build/cache/deps/` 存本机预备的固定版本依赖，`build/cache/ccache/` 存编译器缓存，`build/cache/views/` 存指向共享模型的链接和运行脚本 |
| 发布包 | `build/releases/v3.10.0/`。可以设置 `ASR_RELEASE_HOME` 或传入 `--output`。只分发交付子目录 |
| 开发数据 | `build/user-data/tasks/` 存 SQLite 任务和工作锁，`build/user-data/uploads/` 存上传文件和对应任务。自动保存的开发稿件放在 `build/user-data/transcripts/`，设置存入 `build/user-data/settings/` |
| 正式安装 | 复制到项目外的程序使用 macOS 应用支持目录 和 macOS 偏好设置。不会复制开发任务或设置 |
| 共享模型 | 两种环境都按[模型缓存规则](../05-usage/cli.md#模型)查找和校验权重。安装和构建不清理权重 |

程序从自身实际位置向上查找项目的 `build/`，通过相邻的 `tools/dev` 确认项目根目录。工作目录不参与选择。在 `build/releases/` 原地试跑发布包仍使用开发数据。正式使用时请复制到项目外，CLI、App、MCP 使用同一侧的程序。显式设置 `ASR_TASK_DIRECTORY` 会覆盖默认任务库。手动另存仍使用用户指定的目录。重开开发稿件后，若回听提示缺少原音，请重新选择原音核对指纹。

先用 `tools/dev clean --build --dry-run` 核对路径。去掉 `--dry-run` 只删除当前平台的构建目录，保留交付、任务、共享权重、Python 环境和数据集。不要整目录删除 `build/`。

## 历史批次

旧实验中的 `.cache/evaluation/` 和 `dist/` 是当时的工作目录。新评测使用 `datasets/reports/`，应用交付到 `build/releases/`。历史日志和录音没有随源码分发。复测时按[评测方案](04-benchmark.md)准备数据和模型，使用新的输出目录，保留原始评分。

## 额外验收

```bash
bash tests/integration/check_install_binary_name.sh "$(tools/dev path)"
python3 -B tests/integration/test_extract_paragraph.py
uv run --with mcp==1.26.0 python -B tests/integration/mcp_stdio_test.py
```

[文件版回放](../05-usage/macOS.md#构建本机文件版)使用公开录音和独立任务目录。

## 版本发布

在 Apple Silicon Mac 上从仓库根目录执行以下命令，生成桌面包和独立 CLI。桌面包优先使用钥匙串中的 Apple Development 证书，找不到证书时使用临时签名。设置 `ASR_CODESIGN_IDENTITY=-` 可使用与 CI 相同的临时签名。替换版本号时同步更新 CMake、应用版本、打包路径和版本说明。

```bash
tools/dev package --output build/releases/v3.10.0
python3 tools/packaging/package-cli.py "$(tools/dev path)" build/releases/v3.10.0-assets
ditto -c -k --keepParent build/releases/v3.10.0 build/releases/v3.10.0-assets/asr-desktop-macos-arm64.zip
```

[GitHub CI](../../.github/workflows/ci-build-all.yml) 对代码 PR、推送到 `main` 的代码和手动运行执行三平台 CTest、macOS Swift 测试、Python 评测测试和集成测试，并检查目录、文档和安装脚本。

只改根目录或 `.github` 直属的 Markdown、`docs` 下的 Markdown 或 `docs/05-usage/assets/` 里的配图时，推送到 `main` 不触发 CI，PR 只检查文档和目录。每个 PR 都用 `PR ready` 汇总结果。代码 PR 要求通用检查和三个平台的构建测试全部通过。

Linux 和 Windows 使用 CPU，macOS 启用 Metal。三平台缓存 CMake 拉取的依赖源码和预编译库。Linux 和 macOS 复用编译缓存，macOS 还缓存 Swift 包。Windows 还会打包 CLI，用生成的 ZIP [验证安装与升级](../09-contributing/CONTRIBUTING.md#修改和验证)。常规 CI 不上传安装包。构建故障示例见[代码审查与 CI 排障](../09-contributing/code-review.md)。

仓库管理员推送 `v*` 标签会触发[发布流程](../../.github/workflows/release-from-artifacts.yml)。标签创建后不能移动或删除，推送前请确认版本与 CMake 一致、提交已合入 `main`，并有对应的版本说明，如 [v3.10.0](../releases/v3.10.0.md)。

工作流对标签提交重新运行 CI，打包三平台 CLI 和 macOS 桌面应用。解压 CLI 检查版本、模型清单和 CPU 后端后，将压缩包、磁盘映像、源码归档、[渠道文件](../05-usage/install.md)、安装脚本、许可声明和 SHA-256 清单放入 GitHub Release 草稿。发布前可以重新运行工作流更新草稿。启用不可变发布后，新版本一经公开就不能替换附件，修复时请发布新版本。

## 验证 Agent 入口

在 macOS 上完成 `tools/dev build` 后，可用 MCP SDK 验证实际构建的命令行程序。测试只在本机临时端口监听，自动关闭服务。默认使用生成的 JSON，覆盖只读 stdio、HTTP MCP、JSON API、令牌校验和收件目录刷新。

```bash
"$(tools/dev path)/asr-tool" mcp --help
uv run --with mcp==1.26.0 python -B tests/integration/agent_transports.py "$(tools/dev path)/asr-tool"
```

已准备 `transcription` 模型后，在第二条命令末尾追加 `--audio datasets/meeting.wav`，换成一段简短、有人声的开发录音。测试会分别通过 REST 和 HTTP MCP 提交转写，关闭 MCP 客户端后继续查询，再读取两份稿件。使用临时任务库和离线模式。

如需验证事实核听，同时追加 `--check-facts`，提前准备 Whisper。脚本会逐页比较 CLI、REST 和 MCP 的段落、全稿提示段号、复核模型和提示总数。没有分歧时，复核也应返回零条提示。验证中文会议同时加 `--check-speakers`，先准备 `meeting native`。带录音时还会检查重复提交、字幕字节、回听 WAV、服务重启后的授权、重试和取消。

### 验证跨机器转写

先运行 `"$(tools/dev path)/asr-tool" mcp --help` 准备依赖。以下测试使用临时端口和合成 WAV，验证无令牌访问、令牌隔离、模型准备报错、续传、取消、重启和过期清理。Linux、macOS 和 Windows CI 都会执行这组测试，无需下载语音模型。Windows 上传测试需要 FFmpeg 提供的 `ffprobe`。

```bash
uv run --with mcp==1.26.0 python -B tests/integration/remote_transcription.py "$(tools/dev path)/asr-tool"
```

在已缓存 Qwen 和 X-ASR 的 Mac 上，追加 `--audio datasets/meeting.wav` 运行真实推理。选用一段有语音的 16 kHz 单声道 PCM16 WAV。测试还会检查四种文件导出、MCP 原音回听、并发排队、兼容接口和 WebSocket 回放。

## 验证中断恢复与缺件交付

使用已有的开发录音和模型缓存，在 Apple Silicon 上执行。以下测试只操作临时任务库。前两项选用至少三分钟的连续语音，最后一项选能识别说话人的短中文会议。

```bash
bin="$(tools/dev path)/asr-tool"
python3 -B tests/integration/resume_task.py "$bin" datasets/long.wav
python3 -B tests/integration/resume_task.py "$bin" datasets/long.wav --crash
python3 -B tests/integration/optional_models.py "$bin" datasets/meeting.wav
```

恢复测试逐项比较原音指纹、文字、窗口、段落和回听索引。缺件测试需要本机已准备 `meeting`，在临时目录引用其中的部分模型，验证缺少主模型时会停止，缺少辅助模型时仍能取得原稿。
