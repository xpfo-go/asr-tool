# asr-tool 文档

[中文首页](../README.zh-CN.md) · [English](../README.md) · [3.9.0 版本说明](releases/v3.9.0.md) · [当前进度](08-progress/current.md) · [产品迭代](08-progress/product.md)

## 第一次来

[安装与升级](05-usage/install.md) · [English guide · CLI, MCP and HTTP](05-usage/start.md)

- **接入 Agent**　[Codex 与 Claude Code 的 Skill 和 MCP](05-usage/agents.md) · [后台进程与模型占用](05-usage/agents.md#模型什么时候占用内存)
- **转写录音或听写**　[本机 CLI](05-usage/cli.md) · [查稿与批处理](05-usage/library.md) · [跨机器转写与 HTTP](05-usage/http.md) · [Linux 服务与 Windows 听写预览](05-usage/platforms.md) · [macOS 操作](05-usage/macOS.md)
- **了解识别效果**　[运行对照实验](04-testing/benchmark/quickstart.md) · [Benchmark 结果](04-testing/results.md)列出样本、模型对比和复现方法。
- **参与开发**　先读[项目导览](02-architecture/project.md)，再按[贡献指南](09-contributing/CONTRIBUTING.md)和[构建步骤](04-testing/development.md)运行测试。提交前参照[代码审查与 CI 排障](09-contributing/code-review.md)。

## 按任务查找

| 模块 | 阅读入口 |
| --- | --- |
| 产品需求 | [用户与场景](01-requirements/01-product-scope.md) · [产品目标与硬指标](01-requirements/02-product-goals.md) · [CLI 约束](01-requirements/03-cli.md) |
| 项目架构 | [当前模块与依赖](02-architecture/04-domain-map.md) · [目标架构](02-architecture/03-target-architecture.md) |
| 运行设计 | [已实现的入口与数据契约](03-design/01-runtime-contracts.md) · [目标契约](03-design/02-target-runtime-contracts.md) · [目标处理链](03-design/03-target-processing-pipelines.md) |
| 桌面设计 | [macOS 菜单栏听写与光标输入](03-design/macos/Index.md) |
| 测试与验收 | [验收标准](04-testing/01-acceptance-criteria.md) · [用例](04-testing/02-test-cases.md) · [评测方案](04-testing/04-benchmark.md) · [普通录音评测](04-testing/05-mono-research.md) · [验收记录](04-testing/03-acceptance-records.md) |
| 使用 | [Skill 与 MCP](05-usage/agents.md) · [CLI](05-usage/cli.md) · [HTTP](05-usage/http.md) · [macOS](05-usage/macOS.md) |
| 许可 | [主项目许可证](../LICENSE) · [第三方组件](06-licensing/components.md) · [分发声明](06-licensing/THIRD_PARTY_NOTICES.txt) |
| 研究 | [单声道模型选型](07-research/model-selection.md) · [冻结方案与停止条件](07-research/convergence.md) · [实验记录](07-research/experiments.md) · [Windows 与 NVIDIA 实测](07-research/experiments/windows-nvidia.md) · [论文与实现取舍](07-research/literature.md) · [独立实验脚本](07-research/local-scripts.md) |
| 进度与版本 | [当前状态](08-progress/current.md) · [历次进度](08-progress/history.md) · [版本说明](releases) |

## 历史资料

[产品方向](01-requirements/history) · [架构评审与迁移计划](02-architecture/history) · [早期设计](03-design/history) · [现场验证](04-testing/meeting-validation.md) · [会议准确率跟进](07-research/meeting-accuracy.md)
