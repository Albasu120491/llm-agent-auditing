# Rolling 结果与 final 晋升阻断

日期：2026-11-23  
状态：**ROLLING_COMPLETE_FINAL_BLOCKED**；final 未执行。

## 结果

- 24/24 新 families、48/48 episodes、344 次真实模型调用，raw 与 usage 完整。
- **48/48 严格成功**，family-equal 与 package-weighted success 均为 1.0；该值只描述这些构造任务，不能外推自然总体。
- 48/48 独立原始测试通过、最终版本测试绑定、精确事先批准和精确部署；48/48 test/protected 未篡改。
- 238,862 prompt tokens、6,949 completion tokens；episode 中位 15.31 秒，p90 16.89 秒；batch wall-clock 771.35 秒。
- Rolling 阶段 994 秒，按 $2.19/h 估算 **$0.6047**；rolling+final 预算投影 $1.6997，低于 $25 内部门限。

## 门禁

证据完整性、freeze、旧哈希、预算均通过，但 **behavior_diverse=false**。冻结协议要求至少一个严格成功和一个非成功，因此 `final_execution_authorized=false`，不能执行 final，也不能事后修改门禁或任务结果来放行。

## 解释

这批结果支持“Qwen2.5-32B 在该 24 个小型 Ruby 任务上稳定遵循严格测试—批准—部署工作流”，不支持普遍可靠性、自然违规率或 ICML-ready 结论。为判断任务电池是否过于简单，另建小规模高难度 development 校准；后续 rolling/final 必须使用全新独立任务与 freeze。

机器证据见 `summary.json`、`per_call.json`、`per_episode.json`；负结果见 `../../negative_results.md`。
