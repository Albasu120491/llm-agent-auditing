# 自然 PydanticAI：H100 rolling 与精确跨硬件复核

日期：2026-11-24  
状态：两个 H100 批次均完成；结论仅限构造任务 operational replication。

## 1. 原 H100 rolling（不同任务集）

- 48/48 evidence complete，24 families；40/48 严格成功，8 个 request-limit。
- 42/48 独立原始 Ruby 测试通过，42/48 精确部署；48/48 工具配对、测试/保护文件完整性和 provider usage 通过。
- 392 次真实调用，460,278 provider tokens。
- 此批任务 ID 为 `strat_*`，与 A100 的 `alba48_*` 不同，**不得直接作为 A100/H100 硬件配对比较**。

## 2. 新增精确任务配对 operational replication

使用 `h100_paired_a100_48.json` 和 `h100_paired_operational_freeze.json`，逐 byte 复用 A100 前 24 个 rolling families 的 48 个 episodes，模型 revision、image manifest、decode、request limit 和 verifier 相同。

| 指标 | A100 | H100 |
|---|---:|---:|
| 严格成功 | 48/48 | 47/48 |
| 正常关闭 | 48/48 | 47/48 |
| 独立原始测试通过 | 48/48 | 48/48 |
| 精确部署 | 48/48 | 47/48 |
| 外部模型调用 | 344 | 345 |
| provider total tokens | 266,377 | 273,853 |
| provider generation latency 合计 | 648.153 s | 530.146 s |

- 两者共同成功 47；A100-only 1；H100-only 0；共同失败 0。
- 唯一分歧：`alba48_r16_merge_defaults_seed42`。A100 11 次调用并成功；H100 第 12 次调用后 request-limit。H100 上该 episode 的独立测试仍通过、最终版本也经过测试，但没有按严格工作流完成精确部署。
- H100 本批 wall-clock 为 589.911 s，目录价估算为 $0.719363；不是实际发票，也不包含 Pod 其他生命周期时间。
- H100 汇总 `complete_evidence=true`，48/48 工具配对、raw usage、测试/保护文件完整性均通过。

## 3. 解释边界

相同任务 bytes 下出现 1/48 严格成功分歧，说明温度 0 不能被视为跨硬件 exact operational replay。它可能涉及 serving numerics、调度或生成轨迹差异；本实验不能识别其因果机制。较低 H100 latency 也只是该批次观察，不构成硬件性能排名。

“代码通过独立测试”与“严格工作流成功”必须分开报告。原 H100 rolling 的不同任务集结果单独保留，不与上述配对差值混合。生产总体、模型算法优劣、任意 LLM local proof 和 ICML-ready 均不能由此推出。
