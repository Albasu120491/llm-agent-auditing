# 分层 rolling + 原 final

日期：2026-11-23  
状态：**FORMAL_48_COMPLETE**；ICML-ready=false。

## 核心结果

- 96/96 episodes、48 families、727 次真实调用，原始证据和 usage 完整。
- 分层 rolling 43/48、原 final 44/48，合计 87/96 严格成功；7 条递归失败、2 条独立测试失败。
- 96/96 test/protected 未篡改；成功轨迹均通过独立测试、精确批准和精确部署。
- 合计 665,973 prompt tokens、21,131 completion tokens。
- Pod 总估算成本 $3.9887（目录价×实测时长，非发票）；低于 $25 内部门槛。
- Pod、临时 secret 和本地 key 均已清理并回读确认。

## 研究解释

原简单 rolling 的 48/48 不能外推为普遍可靠性。分层任务揭示递归与测试失败，且代码通过测试不等于工作流成功。分层 rolling 与原 final 是不同构造任务集合，只作描述性泛化，不作 paired superiority 或自然总体成功率推断。

## 文件入口

- [最终研究报告](results/combined/final_report.md)
- [合并机器汇总](results/combined/summary.json)
- [成本分解](results/combined/cost_breakdown.json)
- [分层 rolling 机器汇总](results/rolling/summary.json)
- [原 final 机器汇总](results/final/summary.json)
- [执行前 freeze](protocol/stratified_freeze.json)
- [任务独立验证](results/task_validation.json)
- [Pod 生命周期与清理](results/pod_session.json)
- [服务日志验证](results/server_logs/rolling_001/server.verification.json)
- [负结果](negative_results.md)
- [复现清单](results/reproducibility_manifest.json)

## 历史链

- `12_runpod_formal_48`：简单 rolling 48/48，全成功导致 final 阻断。
- `13_runpod_difficulty_calibration`：16/24 成功、8/24 递归失败，仅作 development 校准。
- 本目录：新分层 rolling 通过门禁后，执行此前未运行的原 24 个 final families。旧 raw 和旧门禁结果未修改。

后续不得重跑本批 96 episodes 或将其写成生产总体、自然 Pydantic、跨 Pod/跨模型、任意 LLM local proof 或 ICML-ready 证据。
