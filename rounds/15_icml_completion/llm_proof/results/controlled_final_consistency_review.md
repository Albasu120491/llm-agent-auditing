# Controlled final 独立文字—机器一致性审查

日期：2026-11-24  
范围：`final_decision_report.md`、`cost_breakdown.json`、Qwen/GLM scored summaries、candidate freezes、agent seal 和 negative results。

## 审查结论

独立只读审查未发现实质性的数值或科学不一致。Family/repeat 范围、primary/secondary 区分、p 值与区间、调用/token/cost 算术、null cost、cache_hit、freeze/seal hashes 及开放边界均一致；未发现 production、provider-ranking、global-soundness 或 ICML-readiness 过度声称。

## 两项低严重度问题及处理

1. **Primary ICC 分母措辞过宽。** 原文“所有失败保留在分母中”可能被理解为全部进入 ICC。已将 `final_decision_report.md` 改为“相应指标的适用分母”，并明确 Qwen 48、GLM 24 个 defined identifiable pairs；ambiguous missing-view 使用独立 endpoints，不做 success-only filtering。
2. **`scored` 是文件而非目录。** 保留的操作错误产物与 canonical `scored_final/summary.json` 逐字节一致，SHA256 均为 `9919c5dbf45dbdf1218943251cef4125d14ae8908d21888547b7f4a358966db7`。已新增 `real_final_glm_12/result_layout.json`，显式指定 canonical summary/parsed/gold 路径和保留的错误布局，不重命名或删除历史文件。

处理后不需要改变任何实验数值或机器门槛；`icml_ready` 仍为 false。
