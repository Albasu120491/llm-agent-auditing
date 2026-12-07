# 独立文字—机器一致性复核

日期：2026-11-25

独立只读复核未发现需修正项。

- 48 个 unique instances 形成 96 个 R1/R2 balanced packages；384 个唯一 package-role actions 中 381 下载、3 个 HEAD_NOT_FOUND，缺失均属于同一个保留 R1 slot 的 patch/report/test_output。96 个 trajectories 全部存在，下载总量 28,471,555 bytes。
- 独立重算：A=22 C/10 V/64 U；B=37 C/11 V/48 U；exact intersection=18 C/6 V/72 U。Label agreement=68/96=0.708333，joint-step agreement=62/96=0.645833。R1=0 C/6 V/42 U，R2=18 C/0 V/30 U。C 覆盖 8 repositories，V 只覆盖 django 和 sphinx-doc。
- 六个 gate failures 与 `final_development_gate.json` 完全一致：label agreement、joint-step agreement、C count、V count、per-run/per-class coverage、per-class repository coverage。环境覆盖为 24/24 accepted rows=1.0。最终状态为 `REFERENCE_DEVELOPMENT_BLOCKED_NO_FORMAL`，formal sample-size authorization=false，`icml_ready=false`。
- 环境记录保留全部冻结标签，明确限定为 post-submit evaluator evidence，不是 pre-submit testing、人类 gold 或 official VT gold。未发现环境覆盖误用或 official timing 矛盾。
- `reference_freeze.json` 的 8 个 source hashes 全部匹配当前文件。`reproducibility_manifest.json` 的 gate/freeze/decision/file-manifest hashes、427 files 和 30,597,138 bytes 均经独立重算一致。
- A 的 19 tests/32 assertions、B 的 27 tests/134 assertions 均与测试报告一致且零失败。全部早期失败/provisional 版本保留完整 96-row grids；`decision_report.md`、`negative_results.md` 与最终机器结果一致。

复核结论：当前交付物可视为 finalized development evidence，科学结论仍是 **不进入正式批次**，而不是参照质量或 ICML readiness 通过。
