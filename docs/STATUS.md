# 当前进度

2026-12-16 · CLI 发布基线为 `v2.0.0-rc.2`。macOS 候选已跑通公开音频的 CLI 文件输出、桌面保存和实时 helper 回放。CLI 与桌面共用会议段落，公开英文音频逐段一致。 [CLI 发布说明](releases/v2.0.0-rc.2.md) · [候选验收记录](04-testing/03-acceptance-records.md)

| 工作项 | 当前进度与证据 | 尚待完成 |
| --- | --- | --- |
| CLI 文件转写与转写 Skill | 候选在禁网环境通过 S1 的四种输出。新构建默认 Metal，ASCEND 独立混说 7/7 组与旧 Metal 基线逐段一致，加权 CER 为 14.84%，目标 ≤10%，最差组为 53.82%。开发集 Whisper Metal 为 23.96%，Core ML 为 35.91%。历史 FireRed AED gap 为 13.65%，当前候选首组已复现，后续组重复遇 macOS 内存压力中止 | 降低 FireRed 峰值内存，复现开发集并用独立验收组确认收益 |
| CLI 会议归属 | `1144819` 包含离线识别和归属改进。历史 RC 的保留会议样本中，普通话加权 CER 为 60.98%，归属后 DER 为 65.03%。改进版另有短公开回归、部分声纹阶段复测及真实会议对照。真实会议参考稿未人工核定，最终完整公开运行曾受内存压力中止 | 当前候选与 rc.2 跑同条件完整会议基线。对关键句复核数字、否定和发言归属。 [历史 RC 评测](EVALUATION.md#rc-meeting-acceptance-2026-10-16) · [改进版验证](ACCURACY-2026-10-16.md) |
| CLI 麦克风实时模式 | 入口和 JSONL 已存在，有公开混合音频回放记录 | 当前候选用真实麦克风和 `Ctrl-C` 执行 `LIVE-01`。 [历史实时回放](EVALUATION.md#rc-live-replay-with-matching-review-policy) |
| macOS 桌面 App | 桌面 JSON 可在重启后重新打开。公开音频用例已验证搬迁、Agent 截取与原音指纹 | 实测多人会议的发言归属与段落回听，继续执行真实设备听写用例。 [桌面使用](../macos/README.md) · [原音契约](03-design/01-runtime-contracts.md#按段落截取原音) |
| Agent 与 MCP | 只读 stdio 入口可按显式授权读取桌面、CLI 稿件。禁网核对 12 段一致，原音引用已实截。原生任务库通过事务竞争、重启恢复和稿件持久化测试 | 接入共享引擎与 CLI/MCP 的提交、查询、取消和重试，再验证十项 Agent 场景。 [MCP 使用](03-design/01-runtime-contracts.md#mcp-读取稿件) · [任务库验证](04-testing/03-acceptance-records.md#macos-文件任务存储) |
| CLI 文件任务 | macOS 可用独立进程查询、取消、重试及读取同一任务，结果保存在私有任务库。FFmpeg 和暂存清理已验证 | 接入常驻引擎与桌面、MCP；测量长文件的阶段取消时延。 [任务命令](03-design/01-runtime-contracts.md#macos-文件任务) |
| 桌面纠错与 helper | 音频复核超时保留原稿，混说回放的停录到出稿约 1 秒。复用流式模型后，出稿到下一轮就绪的五轮中位为 446 毫秒。Gemma 3 4B 的误改被保护规则拦截，听写纠错净收益为 0% | 测量真实松键延迟及冷暖启动。用更大样本计算净收益及误改率 |
| 持续验证与分发 | CI 增加 `macos/**` 触发，macOS 构建步骤执行 Swift 测试、桌面组装和签名校验 | 核对远程 CI 结果。当前包用于本机验收。 [CI](../.github/workflows/ci-build-all.yml) |

## 下一轮顺序

1. 冻结代表性会议音频与人工参考稿。用当前候选测正文、时间和发言归属，作为新引擎的对照。
2. 用同一份多人会议稿核对发言归属、时间范围与段落回听。
3. 用真实麦克风验证听写和本地纠错，再做实时双语字幕。对照首段、定稿、质量和故障回退指标。

[产品目标](01-requirements/02-product-goals.md) · [目标架构](02-architecture/03-target-architecture.md) · [验收标准](04-testing/01-acceptance-criteria.md) · [Benchmark](04-testing/04-benchmark.md) · [现有实现重构方案](02-architecture/02-refactoring-plan.md)
