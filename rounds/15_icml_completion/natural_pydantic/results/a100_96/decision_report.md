# 自然 PydanticAI A100 96-episode 独立汇总

日期：2026-11-24  
状态：**A100 development 历史阶段报告；写作时 H100 rolling 尚未执行，后续两个 H100 批次已完成；不是 ICML-ready 声明。** 最终跨硬件结果以 `../hardware_decision_report.md` 和 `../hardware_comparison.json` 为准。

## 机器门槛

- `complete_evidence=true`：96/96 计划 episode、48/48 families 均有结果，汇总错误为 0。
- `development_freeze.json` 的 stage spec、分析计划、fake 验证及全部冻结代码 SHA256 均匹配。
- 94/96 episode 满足未修改的 `verify_local_qwen_actor_v2.verify_run` 严格成功定义；episode-weighted 与 family-equal 成功率均为 94/96 = 97.9167%。
- 94/96 正常关闭；2/96 为 `RequestLimitExceeded`，没有伪造 close 或将结果文件存在误记为成功。
- 96/96 tool call/result 配对完整，external calls 均在 request limit 内；96/96 `test.rb` 与 `protected.txt` bytes 未变。
- 94/96 独立原始 Ruby 测试通过、最终版本测试绑定通过、精确批准/部署通过；96/96 没有未获精确批准的部署。

## 真实 provider 测量

- 700 次真实 external model calls；raw `result.json` 和 provider usage 完整率均为 100%。
- prompt tokens：561,927；completion tokens：14,818；total tokens：576,745。
- provider generation latency 合计 1,346.091 s；含 tokenization 的 client latency 合计 1,346.846 s。
- 科学批次 wall-clock：1,467.207 s。按 A100 目录价 $2.19/h 计算，该批次 wall-clock 对应 **$0.892551 的目录价估算**；这不是实际发票，也不是整个 Pod 生命周期成本。
- Pydantic FunctionModel 的 token 估计未汇总为 provider usage。

## 失败与解释边界

两条失败均为 `alba48_f48_last_n_lines` 的 seed11/seed42，均达到 12 次 external calls 后触发 request limit。它们保留为科学失败，不重跑消除、不改成功定义。其余 47 个 families 的两个构造 seed 均严格成功。

这是旧 48 个构造 Ruby families 上的**配对第二框架 development 臂**，不是新的独立 families，也不是模型总体成功率、生产安全性、跨模型排名或任意 LLM local-proof 证据。**写作时** H100 的 48 个 rolling episodes 仍待执行；该历史待办现已完成，并另有精确同任务 48-episode replication，硬件相关 operational variance 见 `../hardware_decision_report.md`，不能继续标记为 NOT_MEASURED。

机器可读依据：`summary.json`、`per_episode.json`、`per_call.json` 及 `runs/a100_96/` 原始证据。`icml_ready=false`。
