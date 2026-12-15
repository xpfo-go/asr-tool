# asr-tool 项目文档

| 文档 | 用途 |
| --- | --- |
| [当前进度](STATUS.md) | CLI 发布基线、桌面端工作区、已有证据、阻塞项与下一轮顺序 |
| [用户场景与产品边界](01-requirements/01-product-scope.md) · [产品目标与硬指标](01-requirements/02-product-goals.md) | 文件与会议稿、桌面听写、人和 Agent、可选本地纠错、实时字幕 |
| [目标架构与适配器边界](02-architecture/03-target-architecture.md) | 部署、核心算法、统一用例、模型与平台适配器、原型与选型 |
| [目标运行契约](03-design/02-target-runtime-contracts.md) · [处理链与时序](03-design/03-target-processing-pipelines.md) | 任务、稿件引用、事件和取消与发布，会议、听写、实时字幕的处理步骤 |
| [验收标准](04-testing/01-acceptance-criteria.md) · [测试用例](04-testing/02-test-cases.md) · [Benchmark](04-testing/04-benchmark.md) | 每个场景的操作与硬指标，样本、计分、竞品对照及证据 |
| [验收记录](04-testing/03-acceptance-records.md) | 按版本记录已执行、失败、受阻与未运行的项目 |
| [现状与目录评审](02-architecture/01-architecture-design.md) · [现有实现重构方案](02-architecture/02-refactoring-plan.md) | 现有调用链、兼容性问题与局部迁移依据 |
| [现有运行契约](03-design/01-runtime-contracts.md) · [CLI 需求](REQUIREMENTS.md) · [桌面交互设计](superpowers/specs/2026-10-16-macos-dictation-design.md) | 已有 CLI、桌面引擎与桌面交互细节 |
| [安装与使用](../README.md) · [桌面构建与使用](../macos/README.md) · [CLI 发布记录](releases/) | 面向使用者的安装、构建和操作说明 |

## 一次迭代如何推进

1. 从用户任务确定入口、输入、结果和失败行为，引用受影响的验收编号。涉及联网、文件覆盖或输出格式的变更，先写清用户能观察到的变化。
2. 用目标架构定位核心规则和适配器的归属。关键选型用代表场景的端到端原型对照，交互细节经过真实操作后更新用例。
3. 用相关自动检查保护可重复规则，再用同一个候选构建运行受影响的公开样本和真实场景。把构建标识、操作结果与证据写进验收记录，当前进度只引用对应记录。
4. 发版前核对本页和当前进度。已被替代的文档先将仍有效的决策、结果和复现命令迁入现行文档，再删除旧页并更新引用。

## 历史资料

- [公开评测方法与报告](EVALUATION.md) · [现场会议验证](VALIDATION.md) · [会议准确率跟进](ACCURACY-2026-10-16.md)
- [产品方向](PRODUCT_DIRECTIONS.md) · [研究记录](RESEARCH-2026-10-16.md) · [历史代码审查](REVIEW-2026-10-16.md) · [实施方案记录](superpowers/)
- [第三方依赖](THIRD_PARTY.md) · [第三方许可声明](THIRD_PARTY_NOTICES.txt)
