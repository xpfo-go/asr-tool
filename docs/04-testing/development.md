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

- `doctor` 报告工具、剩余空间和外部目录。构建后还会显示模型缓存。用 `tools/dev path` 取得当前构建路径。
- `check` 检查文档、版本控制中的资源、安装脚本和评测单测。无需下载识别模型。`test` 另做原生构建、CTest 和 macOS Swift 测试。
- `package` 在 macOS 上运行原生和 Swift 测试，签名并交付两套 App 和命令行入口。默认输出 `~/Developer/asr-tool-releases/v3.0.0`，已有目录会拒绝覆盖。可传 `--output "/absolute/new/path"`。构建不读取开发录音或复制模型。
- 首次构建联网获取第三方源码和库。已有本机依赖时按[离线构建说明](../05-usage/macOS.md#构建)设置来源。SwiftPM 需另有 TOMLDecoder 缓存。Linux 和 Windows 仍可使用[原生构建脚本](../../tools/build)，Windows 下以 `python tools/dev` 调用。

## 在新机器上复现公开评测

```bash
tools/dev eval --dataset controls --prepare-only
tools/dev eval --dataset ascend --prepare-only
tools/dev eval --dataset ascend
tools/dev eval --dataset ascend --offline
```

第一条生成合成对照。第二条首次下载 ASCEND 并校验源文件。第三条构建本机 CLI，补齐所需 Whisper 等模型，运行开发回归并打印报告目录。最后一条要求构建依赖、环境、模型和数据都已就绪。macOS 在识别子进程额外禁网。每轮写入新标签，保留原评分和版本指纹。

[数据清单](../../lab/datasets/manifests)包括 `controls`、`ascend`、`fleurs`、`alimeeting` 和 `ami`。只准备指定数据集，部分公开源含多个划分。请先确认许可与磁盘空间。保留分片以便续传，文件 SHA-256 不符时不生成样本。开发命令只选择开发案例。独立验证和验收沿用[来源隔离与原始计分要求](04-benchmark.md)，需显式提供先前来源记录。

## 数据位置和清理

| 内容 | 默认位置及规则 |
| --- | --- |
| 产品源码与运行脚本 | `src/`。仓库保留模型登记表和数据来源指纹 |
| 构建、SwiftPM | Mac 上的 `~/Library/Caches/asr-tool/builds/`，按源码绝对路径、系统和架构区分。编译器可复用 ccache |
| 评测依赖 | `~/Library/Caches/asr-tool/envs/`，按依赖清单摘要隔离。可用 `ASR_LAB_PYTHON` 指定现有解释器 |
| 评测数据和运行报告 | `~/.cache/asr-tool/datasets/`，支持 `ASR_LAB_HOME`。公开源存于 `sources/`，样本存于 `cases/`。报告可能含文字和本机路径 |
| 模型 | [共享缓存与离线说明](../05-usage/cli.md#模型)。安装和构建不清理用户权重 |
| 文件任务与稿件 | Mac 默认任务库在 `~/Library/Application Support/asr-tool/`，桌面稿件默认在原音旁。两者都属于用户数据 |

`tools/dev clean --build --dry-run` 显示拟清理的构建目录。去掉 `--dry-run` 只删除当前构建目录。历史开发数据与旧版本交付保留原位。复查历史实验时可用 `ASR_LAB_HOME="$PWD/.cache/evaluation"` 指向旧数据。旧记录中的本机路径不要求在新机器重建。

## 额外验收

```bash
bash tests/integration/check_install_binary_name.sh "$(tools/dev path)"
python3 -B tests/integration/test_extract_paragraph.py
uv run --with mcp==1.26.0 python -B tests/integration/mcp_stdio_test.py
```

[文件版回放](../05-usage/macOS.md#构建本机文件版)使用公开录音和独立任务目录。[GitHub 构建](../../.github/workflows/ci-build-all.yml)分别准备三平台 CLI 压缩包和 macOS 桌面压缩包。对应版本的 main 构建通过后，[发布流程](../../.github/workflows/release-from-artifacts.yml)只准备草稿和校验清单。公开发布前核对平台实测、签名、公证、许可证及随包说明。
