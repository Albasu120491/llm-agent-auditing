# C/V 分层设计：负结果与限制

日期：2026-11-26

1. 候选 384 标签最终为 161 C、34 V、189 U。V 总量不足 36，R2 V=11 不足 12，R1 C=5 不足 12，故 `STRATIFIED_DESIGN_BLOCKED_INSUFFICIENT_CLASS`，没有实际选择 72 packages。
2. A/B label agreement=0.981771、joint-step agreement=0.901042 和 semantic role coverage=1.0 不表示 C/V 类别覆盖合格，也不表示生产外部效度。
3. 独立 32-case transition 初审为 28 CORRECT、4 ERROR、0 UNRESOLVED。启动失败误升 C、editor view 误判写入、agent-created reproduction 删除和另一个 provenance 误降 C 均已修复，复审为 0 remaining concrete errors。初始错误文件保留。
4. `pre_transition_review`、`pre_launch_fix`、`pre_provenance_view_fix` 等中间输出和错误 gate 均保留，没有删除失败或用后续修正覆盖历史。
5. 1,536 资产动作中 1,507 下载、28 个 404、1 个 patch transport error。所有 384 trajectories 存在；缺失非轨迹资产不用于伪造标签，也不替换 slot。
6. 设计权重公式 `(349/192)×(N_L/36)` 仅适用于实际入选样本；当前没有入选样本，因此没有实际权重或加权总体估计。U 保留全部 189 个，不当作 C/V 成功病例。
7. 下一步若增加 V-enriched candidates，必须另开 development freeze 并重算 class counts、概率和权重，不能减少配额、修改现有标签或挑选成功样本。
8. 本阶段无模型调用、GPU、RunPod 资源或发票。公开 R1/R2 environment-witness reference 不是人类 gold、生产总体或全局 soundness，`icml_ready=false`。
