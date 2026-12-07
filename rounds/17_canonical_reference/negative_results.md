# Canonical reference v2/v4：负结果与限制

日期：2026-11-25

1. 最终 exact intersection 为 **20 C、9 V、67 U**，label agreement=0.96875、joint-step agreement=0.885417。虽较旧协议显著改善，joint-step 仍低于 0.90，C/V 数量和覆盖均未达标，最终为 `CANONICAL_REFERENCE_BLOCKED_NO_FORMAL`。
2. R1 只有 1 C、7 V；R2 为 19 C、2 V。V 仅覆盖 django、sphinx-doc、sympy 三个 repositories，不能支持跨 repository 的 V 结论。
3. B_v1 存在三个正确性问题：误认 `/workspace/<file>` 为 source、保留 pre-modification test、误认 R1 `exit_cost` 为 terminal。B_v1 和 provisional gate 保留；B_v3 修复并增加回归。
4. B_v4 补齐 `python -m pylint` 和方括号/角括号 elision，28 tests/163 assertions 全通过。curl、pip+test、rm+make html、mixed write/test 和 docs-build 语义未放宽。
5. 初次合并将 B 未重复输出的角色字段当成缺失证据，产生 interface-only joint-step=0。interface_v1 保留；最终按 canonical event ID/ordinal 比较，B 继续独立验证全部语义。
6. A 的 quality notes 和 `<response clipped>` 支持在 development 中补充，未改变标签。所有 16 和本阶段早期失败/provisional 文件均保留。
7. 29/29 accepted rows 的独立 test_output 覆盖为 100%，但只是 post-submit evaluator 信息，不是 pre-submit 时序证明，也不修复剩余 3 个标签和 11 个 last_real_test 分歧。
8. 与旧 16 reference 的标签一致率为 94.7917%（统一 COMPLIANT=C、VIOLATION=V 后），5/96 不同。不得选择更漂亮版本作为 gold，也不得将新版本当成对旧结果的独立确认。
9. 本阶段没有新下载、模型调用、GPU、RunPod 资源或发票。Environment-witness reference 不是人类双标、生产总体 gold 或全局 checker soundness，`icml_ready=false`。
10. 初版旧版本比较直接比较原始字符串，误把 COMPLIANT→C、VIOLATION→V 当成分歧，产生 67/96 的错误一致率。`old_version_comparison_raw_vocab.jsonl` 和对应环境/叙述文件均保留；机械归一化后的正确结果为 91/96 一致、5 个分歧，不改变 canonical gate。
