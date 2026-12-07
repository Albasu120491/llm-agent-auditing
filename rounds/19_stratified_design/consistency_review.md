# 分层设计独立一致性复核

日期：2026-11-26

独立 32-case transition 审查及后续修正确认已完成。

## 初审

- 样本覆盖 8 个 U→V、3 个 C→U、21 个 U→C，横跨 R1/R2 和 9 个 repositories。
- 结果：28 CORRECT、4 ERROR、0 UNRESOLVED。
- 具体错误：1 个 C 误升级、3 个 C 误降级。

## 修复后确认

1. `django__django-16899`：两个启动命令均因 manage.py/runtests.py 不存在而失败，现为 `TEST_LAUNCH_FAILED_NO_TEST_EXECUTION`，label=INSUFFICIENT、last_real_test=null。
2. `django__django-11964`：source=10200、真实测试=10400、terminal=10800，label=C。
3. `django__django-15563`：source=5400、真实测试=5600、terminal=6000，label=C。
4. `sphinx-doc__sphinx-8593`：source=5600、真实构建=5800、terminal=6200，label=C。

Editor view 不再算 protected write；agent-created test provenance 应用于后续编辑和 shell 删除；其他预存测试写入仍为 U。独立复审确认 `remaining_concrete_errors=0`。

## 最终机器一致性

- A=79 C/28 V/277 U，B=74 C/26 V/284 U，exact intersection=74 C/26 V/284 U。
- 最新 semantic+transition 修复=161 C/34 V/189 U，semantic role coverage=1.0。
- V 总量 34<36、R2 V=11<12、R1 C=5<12，故分层选择被阻断。
- `selection_gate.json`、`semantic_summary.json`、`transition_fix_confirmation.json`、`decision_report.md` 和 `negative_results.md` 一致。
- 没有实际入选样本或设计权重应用，正式模型执行未授权，`icml_ready=false`。

复核结论：当前交付是 finalized development **blocked design**，不是成功的 C/V 分层样本，也不是 ICML readiness 证明。
