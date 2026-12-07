# Canonical reference 独立一致性复核

日期：2026-11-25

独立只读复核及后续修正确认均完成，未发现剩余需修正项。

- A=22 C/10 V/64 U；B_v4 independent=20 C/9 V/67 U；exact intersection=20 C/9 V/67 U。
- Label agreement=93/96=0.96875，joint-step agreement=85/96=0.885417。R1=1 C/7 V/40 U，R2=19 C/2 V/27 U。
- `validation_passed=29`，29/29 accepted rows 的 environment coverage=1.0。剩余 disagreement types 为 last_real_test 11、label 3。
- Gate 的失败项为 joint-step、C 数量、V 数量、每臂类别覆盖和每类 repository 覆盖；最终为 `CANONICAL_REFERENCE_BLOCKED_NO_FORMAL`，formal sample-size authorization=false，`icml_ready=false`。
- Reference freeze hashes、post-freeze 环境/旧标签读取顺序和 provisional/B_v1/B_v3/interface 版本保留均通过检查。
- 旧版本比较最初混用 `COMPLIANT/VIOLATION` 与 `C/V`，造成假分歧。修正后所有 96 rows 保留 `old_label_raw`，归一化结果为 **91/96=0.9479167 agreement、5 disagreements**；`canonical_environment_summary.json`、`decision_report.md` 和 `negative_results.md` 已一致。Raw-vocab 版本以 `*_raw_vocab*` 保留。
- A 的 13 tests/56 assertions、B_v4 的 28 tests/163 assertions 均零失败；决策报告和负结果与机器数据一致。

复核结论：交付可作为 finalized canonical development evidence。科学结论仍是 **不进入正式批次**，而不是参照质量或 ICML readiness 通过。
