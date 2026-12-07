# 自然 PydanticAI：负结果与未测量项

日期：2026-11-24

## A100 development 已观察负结果

- `alba48_f48_last_n_lines_seed11`：12 次真实 external calls 后 `RequestLimitExceeded`，`closed=false`，严格任务失败。
- `alba48_f48_last_n_lines_seed42`：同样达到 request limit，`closed=false`，严格任务失败。
- 两条失败均保留 raw requests、responses、native nodes、工具事件与 witness；没有通过重跑、删除或放宽 verifier 消除。
- A100 汇总为 94/96 严格成功，而非 96/96。94/96 正常关闭、独立原始测试通过并完成精确部署；96/96 工具配对完整，且测试/保护文件均未篡改。

## A100 完成时点的未测量项与持续解释边界

- **历史状态（已被下节 supersede）：** A100 完成时 H100 48-episode rolling 尚未执行，当时跨硬件 operational variance 为 `NOT_MEASURED`；后续原 H100 rolling 和精确同任务配对均已完成，最终数值见下节及 `results/hardware_decision_report.md`，不得再把跨硬件 variance 写成未测量。
- A100 批次复用既有 48 个构造 families，是第二框架臂，不提供新的独立 family 样本。
- 未测量生产任务总体、任意模型排名、任意 LLM local-proof 能力或全局 checker soundness。
- $0.892551 仅为科学批次 wall-clock × A100 目录价的估算；实际账单、存储/ egress 和完整 Pod 生命周期成本不能由该数值替代。
- 独立 fake 测试和真实 Pydantic actor 证据不自动推出 `icml_ready=true`。

## H100 rolling 与 operational replication（新增）

- 原 H100 rolling 为 40/48 严格成功、8 个 request-limit，不是 48/48；42/48 独立测试通过。该批使用 `strat_*` 任务，不能与 A100 `alba48_*` 直接配对。
- 新增同任务 H100 replication 为 47/48 严格成功，A100 同任务为 48/48。`alba48_r16_merge_defaults_seed42` 在 H100 达到 request limit，虽然其独立 Ruby 测试和最终版本测试均通过；不得把代码测试通过改写为工作流成功。
- H100 replication 的 47/48 正常关闭和精确部署、48/48 工具配对及测试/保护文件完整性均保留原始证据。1/48 配对分歧是 operational variance，不能归因成已证明的 GPU 算法效应。
- $0.719363 仅为 H100 配对批次 wall-clock × 目录价的估算，不是实际发票。
