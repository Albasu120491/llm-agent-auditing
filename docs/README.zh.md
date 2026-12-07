# 不完整执行记录下的 AI Agent 审计

> **导航见 [INDEX.md](INDEX.md)**（2026-12-05 整理：8.0G→3.0G，只删可再生基础设施，科学记录全保留）。

这个文件夹保存 Alba residency research proposal 的原始材料，以及按 ICML 主会标准整理的研究评估与执行方案。

- `01_原始材料/Alba_residency_research_proposal.docx`：原研究计划的未修改副本。
- `02_研究评估/ICML主会标准_研究评估与执行方案.md`：对现有设计的判断、需要补齐的科学问题、实验与统计方案，以及十周执行安排。

当前建议是保留固定轨迹、可信外部记录和三值审计输出，把论文主线调整为“证据可识别性与选择性审计”。进入大规模实验前，应先完成威胁模型、约束形式语义和证据状态真值。

## 当前主线（2026-12-01 更新）：ACL 2027 主会

论文工作标题（P0-A 后升级）：**Confidence Outpaces Competence: Unsupported Compliance Peaks at Intermediate Capability in LLM Agent Auditing**（原 *Auditing the Auditor…*；非单调"自信先于胜任"headline，见 `23_/paper/frame_a_skeleton.md`）。

基于 v5/v6 两轮负结果与受控证据，论文极性反转为 **analysis / evaluation-methodology paper**：主角是"LLM 审计员无依据合规"安全发现 + "标签一致 ≠ 证据一致"评测方法学发现 + 证据可识别性框架；cascade 降级为探索性机制示例（不显著，不做优越性主张）。

- 详细计划：`23_acl2027_auditing_the_auditor/研究计划.md`（WP0–WP4、时间线、门禁、风险）。
- 论文大纲与逐节证据映射：`23_acl2027_auditing_the_auditor/论文大纲与证据映射.md`。
- 预注册草案（DRAFT_NOT_FROZEN，未授权执行）：`23_acl2027_auditing_the_auditor/protocol/wp0…wp3`。

质量门槛沿用 ICML 主会或更高标准；`icml_ready=false`、`formal_confirmation_authorized=false`、`production_external_validity=open`、`global_checker_soundness=open` 不变。所有模型执行/参考裁决/云资源须用户显式授权。新会话先读 `研究交接与后续计划.md` 顶部"第八轮"节。
