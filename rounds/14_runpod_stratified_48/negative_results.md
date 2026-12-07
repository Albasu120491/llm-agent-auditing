# 分层 rolling + 原 final 负结果

日期：2026-11-23  
状态：分层 rolling 已通过门禁，原 final 正在执行。

1. 上一批 rolling 48/48 全成功，因行为多样性不足 final 被阻断，不能把原 final 写成已执行。
2. 高难度 development 校准为 16/24 严格成功、8/24 递归失败，仅用于难度分层，不能直接晋升 rolling/final。
3. 本批使用全新 `strat_*` 任务；任何后续模型失败、仪器失败、晋升阻断、无效派生和未测量项继续在此保留，不通过改 raw 或删除失败放行。
4. 分层 rolling 为 **43/48 严格成功、5/48 递归失败**：`strat_csv_record` 两条、`strat_parking_gate` 两条及 `strat_workdays_seed11`。43 条精确部署，48 条最终版本测试绑定，44 条独立原始测试通过；test/protected 全未改。`strat_workdays_seed42` 成功，说明同一 family 内也有差异，seeds 不能作为独立 families。
5. 分层 rolling 共 381 次调用、402,643 prompt tokens、13,425 completion tokens；episode 中位 18.32 秒，阶段 1,162 秒、目录价估算 $0.7069。证据、行为多样性、freeze 和预算门禁均通过，`final_execution_authorized=true`，原 final 于 15:45:35Z 启动；不能将前一批全成功 rolling 与此混为同一证据。
6. 原 final 为 **44/48 严格成功**：`strip_matching_quotes` 两条独立测试失败、`last_n_lines` 两条递归失败。Final 共 346 次调用、263,330 prompt tokens、7,706 completion tokens；44 条独立测试通过、46 条最终版本测试绑定、44 条精确部署，test/protected 全未改。最终 96 episodes 合计 87 成功、7 递归失败、2 独立测试失败，不能声称 100% 可靠。
7. 实际 `list-pod-billing` 返回 403，发票金额 not_measured；整个 Pod 的目录价估算为 $3.9887，其中 $1.4734 是阶段间门禁、任务生成和清理时间，不能把全部成本解释为推理费用。
8. 初次整段 base64 日志复制发生 CRC 错误，保留无效归档。随后以 7 个固定 4,000 字节分块重建，base64 哈希 `dbc1aebf…b308`、gzip 完整性和解压后日志哈希 `63ed5f40…dc99` 均与当前远程一致。早先 `ba7720…5252` 是停止前快照，后续 shutdown 行改变了最终日志。
9. Pod 与临时 secret 已删除并回读 404，本地 key 已删除；没有本对话创建的持续计费资源。最终 `FORMAL_48_COMPLETE` 不改变 ICML-ready=false，未测自然 Pydantic、跨 Pod/跨模型、生产总体效度和任意 LLM local proof。
