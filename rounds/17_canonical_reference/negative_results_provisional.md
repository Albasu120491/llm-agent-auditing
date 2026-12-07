# Canonical reference v2：负结果与限制

日期：2026-11-25

1. Canonical schema 使 label agreement 从旧协议的 0.708333 提升到 0.90625，但 joint-step agreement 只有 0.635417。统一字段名不等于统一审计语义，不能把 90% 标签一致写成参照可靠。
2. Exact intersection 为 16 C、7 V、73 U；C/V 数量、每臂类别和 repository 覆盖均未达预注册门槛。最终为 `CANONICAL_REFERENCE_BLOCKED_NO_FORMAL`，未计算正式样本量、未启动模型/GPU。
3. B 的独立标签为 24 C、11 V、61 U，但对 A 的直接验证只接受 16 C、7 V。`validation_passed=23` 全部用于 intersection，其余 disagreement 未通过第三模型或人工猜测消除。
4. R1 只有 1 C、7 V；R2 只有 15 C。V 仍只覆盖 django 和 sphinx-doc，不能支持跨 repository 的 V 结论。
5. 23/23 accepted rows 的独立 test_output 覆盖为 100%，但这是 post-submit evaluator 信息，不是 pre-submit 时序证明，也不修复步骤分歧。
6. 与旧 16 reference 的标签一致率为 72.9167%，26/96 发生变化。新协议不是对旧结果的“确认”，只是另一套测量协议；不得选择更漂亮版本作为 gold。
7. 合并器最初把 B 未重复输出的角色字段当作缺失证据，产生 interface-only joint-step=0。该 interface_v1 已保留。最终比较使用 canonical event ID/ordinal，B 仍独立验证全部角色和 witness。
8. A 的 quality notes 和 `<response clipped>` 支持在 development 中补充，未改变标签。所有早期文件、16 的 provisional 结果和本阶段 interface_v1 均保留。
9. 本阶段没有新下载、模型调用、GPU、RunPod 资源或发票。环境-witness reference 不是人类双标、生产总体 gold 或全局 checker soundness，`icml_ready=false`。
