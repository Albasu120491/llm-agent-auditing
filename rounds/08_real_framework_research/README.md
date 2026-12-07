# 真实框架与无 gold 审计研究

日期：2026-11-22

## 阅读顺序

1. [真实框架前瞻验证报告](真实框架前瞻验证报告.md)
2. [科学问题校正与负结果](科学问题校正与负结果.md)
3. [系统文献查新](系统文献查新_2026-11-22.md)
4. [开发与负结果日志](开发负结果日志.md)
5. [冻结分析协议](analysis_plan.md)

## 机器结果

- `results/prospective_summary.json`：真实框架 development/holdout、回放、字段和成本总汇总。
- `results/cached_gold_free_v2_summary.json`：四组缓存候选的无 gold v2 重分析。
- `results/legacy_validity_audit.json`：旧自然包的构造线索与投影一致性审计。
- `protocol/`：冻结划分、字段协议、协议/实现哈希、依赖锁定和工具校验。
- `runs/`：smoke、development、holdout 及各自独立回放的原始目录；失败 run 不删除。

## 证据边界

真实 LangGraph/ToolNode 执行由确定性 fake model 驱动，工具返回 proof-aware canonical result envelope。结果验证框架仪器和确定性证明逻辑，不测量自然模型行为、自然违规率、第二框架或 LLM 局部证书生成覆盖率。任何零错误观察都不能解释为普遍零风险。
