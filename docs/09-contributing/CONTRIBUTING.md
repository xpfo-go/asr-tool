# 贡献指南

[项目导览](../02-architecture/project.md) · [文档索引](../Index.md) · [代码审查与 CI 排障](code-review.md) · [构建与评测](../04-testing/development.md)

欢迎提交可复现的问题、文档修正和代码改动。第一次参与，可以先找一个具体场景，比如「导出的字幕丢了一句」，用最短的公开或合成录音复现。

## 准备环境

在 Apple Silicon Mac 上准备 Xcode 命令行工具、Git、Python 3、CMake、FFmpeg 和 uv。桌面版需要 macOS 15 或更新版本。进入仓库根目录，先检查环境，再运行测试。

```bash
tools/dev doctor
tools/dev check
```

首次检查会用 uv 准备 Python 依赖。只改文档时，用下面的命令检查链接、章节和目录，无需模型或录音。

```bash
python3 -B tests/integration/check_layout.py
```

## 修改和验证

修改 Windows 安装逻辑后，在 Git Bash 中传入本机生成的 ZIP 和对应的 CMake 构建目录。下面以 [CUDA 包](../05-usage/platforms.md#windows-上的-whisper-cuda-构建)为例，常规 Windows CI 使用 CPU 包。

```bash
bash tests/integration/windows_install.sh build/releases/cuda/asr-tool-windows-x86_64.zip build/cache/windows-cuda
```

脚本在 `build/cache/` 下创建临时用户目录，检查重复安装、错误版本、升级和第三方 DLL 的哈希，不写用户注册表。成功后自动删除本轮目录，失败时保留现场。日志首行的 `Isolated installer fixture` 给出目录路径。原始 ZIP 和构建目录始终保留。

研究模型从[本地推理适配器](../04-testing/benchmark/quickstart.md#接入研究模型)开始。提交实验结果请附上模型修订号、运行参数及逐条退化，保留原始评分。设备对照与续跑规则见[评测指南](../04-testing/benchmark/quickstart.md#同一模型对比设备)。

先 [Fork 仓库](https://github.com/xpfo-go/asr-tool/fork)，从最新的 `main` 创建分支。用测试或一组操作重现问题，再修改对应模块。把分支推到自己的 Fork，向 `xpfo-go/asr-tool` 的 `main` 提交 PR。一次 PR 尽量解决一个问题。

| 改动 | 建议验证 |
| --- | --- |
| 文档 | 运行上面的链接检查，在 GitHub 预览表格，按示例走一遍 |
| Python 计分或数据准备 | 在 [tests/evaluation](../../tests/evaluation) 补用例，运行 `tools/dev check` |
| 原生引擎、CLI、Swift | 运行 `tools/dev test`，包含检查、编译、CTest 和 macOS Swift 测试 |
| App 或打包脚本 | 运行 `tools/dev package --output build/releases/review`，用新目录里的两款 App 和命令行核验 |
| 模型或分窗 | 用同一录音、同一参考稿比较原始识别结果，按 [Benchmark](../04-testing/results.md) 记录收益和退化 |

只编译 CLI 可运行 `tools/dev build`，然后用 `"$(tools/dev path)/asr-tool" --version` 核对产物。需要录音时，先用 `tools/dev eval --dataset controls --prepare-only` 生成非语音样本。更多数据按[评测步骤](../04-testing/development.md#在新机器上复现公开评测)下载。

## 文件放在哪里

- [模块地图](../02-architecture/04-domain-map.md)按用户动作列出了实现和测试入口。产品代码放在 `src/`，实验和评测放在 `lab/`。
- 说明文档放进 `docs/` 下对应模块，新页面从 [Index.md](../Index.md) 或所属模块的目录页链接。仓库内文件使用相对链接，外部论文、项目和数据来源使用公开 HTTPS 地址。
- 录音和评测报告留在 `datasets/`，Python 环境留在 `.venv/`，构建和开发任务留在 `build/`。模型登记来源、修订号、许可与校验值，权重由运行程序按需下载。

## 提交 Issue 或 Pull Request

涉及录音泄露、访问权限或凭据的安全问题请按[安全报告指南](../../.github/SECURITY.md)私下提交。

**报告问题**时写明系统、芯片、版本、操作步骤、期望结果和实际结果。涉及识别时，补充语言设置、音频格式和出错时间段。使用公开样本的来源与片段范围，或提供合成步骤。日志和截图先移除个人路径、会议正文、账号和凭据。

**提交 PR** 时说明用户会看到什么变化、如何复现、跑过哪些测试。性能和准确率改动附前后数据及测试条件。界面改动可附使用示例数据的截图。

外部贡献者的工作流由维护者批准运行。等 [PR ready 检查](../04-testing/development.md#版本发布)通过、讨论解决并获得代码所有者批准后，使用 Squash Merge 合并。推送新的代码改动后需要重新审核。PR 提交信息里不要加 `[skip ci]`，否则 GitHub 会一直等待检查结果。

```bash
git status --short
git diff --check
git diff --cached --stat
```

提交前核对暂存文件，只保留与本次改动有关的源码、测试和文档。引入新依赖时同步更新[第三方组件清单](../06-licensing/components.md)。
