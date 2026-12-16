# 当前进度

2026-12-16 · CLI 发布基线为 `v2.0.0-rc.2`。macOS 候选已跑通公开音频的 CLI 文件输出、桌面保存和实时 helper 回放。CLI 与桌面共用会议段落，公开英文音频逐段一致。 [CLI 发布说明](releases/v2.0.0-rc.2.md) · [候选验收记录](04-testing/03-acceptance-records.md)

| 工作项 | 当前进度与证据 | 尚待完成 |
| --- | --- | --- |
| CLI 文件转写与转写 Skill | 候选在禁网环境通过 S1 的四种输出。ASCEND 混说完成 2/7 组，加权 CER 41.90%，其余受内存压力影响 | 在开发集定位混说漏字，比较转写模型及分段，再复跑独立验收组 |
| CLI 会议归属 | `1144819` 包含离线识别和归属改进。历史 RC 的保留会议样本中，普通话加权 CER 为 60.98%，归属后 DER 为 65.03%。改进版另有短公开回归、部分声纹阶段复测及真实会议对照。真实会议参考稿未人工核定，最终完整公开运行曾受内存压力中止 | 当前候选与 rc.2 跑同条件完整会议基线。对关键句复核数字、否定和发言归属。 [历史 RC 评测](EVALUATION.md#rc-meeting-acceptance-2026-10-16) · [改进版验证](ACCURACY-2026-10-16.md) |
| CLI 麦克风实时模式 | 入口和 JSONL 已存在，有公开混合音频回放记录 | 当前候选用真实麦克风和 `Ctrl-C` 执行 `LIVE-01`。 [历史实时回放](EVALUATION.md#rc-live-replay-with-matching-review-policy) |
| macOS 桌面 App | 桌面与 CLI 共享公开音频的 7 个段落和原音指纹。Agent 可按段落截取并拒绝替换后的文件 | 持久化桌面稿件，实测多人会议的段落回听，继续执行真实设备听写用例。 [桌面使用](../macos/README.md) · [原音契约](03-design/01-runtime-contracts.md#按段落截取原音) |
| 桌面纠错与 helper | 候选通过严格 JSONL 回放和中途停止。金额、否定和大幅改写有回归。Gemma 3 4B 已完成短文本试跑 | 测量冷暖启动和端到端延迟。按 COR-01 计算真实纠错净收益及误改率 |
| 持续验证与分发 | CI 增加 `macos/**` 触发，macOS 构建步骤执行 Swift 测试、桌面组装和签名校验 | 核对远程 CI 结果。当前包用于本机验收。 [CI](../.github/workflows/ci-build-all.yml) |

## 下一轮顺序

1. 冻结代表性会议音频与人工参考稿。用当前候选测正文、时间和发言归属，作为新引擎的对照。
2. 扩展桌面与 Agent 的会议稿到跨重启读取，用同一份多人会议稿核对发言归属与段落回听。
3. 用真实麦克风验证听写和本地纠错，再做实时双语字幕。对照首段、定稿、质量和故障回退指标。

[产品目标](01-requirements/02-product-goals.md) · [目标架构](02-architecture/03-target-architecture.md) · [验收标准](04-testing/01-acceptance-criteria.md) · [Benchmark](04-testing/04-benchmark.md) · [现有实现重构方案](02-architecture/02-refactoring-plan.md)
