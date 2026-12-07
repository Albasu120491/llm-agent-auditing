# V-enriched 扩展与全候选框分层设计 v1

日期：2026-11-26  
状态：development only；不授权正式模型执行。

## 1. 前提与目的

19 的候选为 161 C、34 V、189 U，V 总量、R2 V 和 R1 C 配额均失败。本阶段不是修改旧标签或减少配额，而是把剩余 157 个 instances 补齐，形成 349-instance 全候选框，再按冻结语义和配额重新计算。

## 2. 扩展池与合并

- 从 349 个未进入旧批次的 instances 中取出未进入 19 候选池的 **全部 157 个**，不使用资产、标签或结果筛选。
- 每 instance 保留 R1/R2 两臂：新增 **314 packages、1,256 资产动作**。
- 与 19 的 384 packages 合并后，共 **349 instances、698 packages、2,792 资产动作**。
- 缺失、404、长轨迹和 U 不替换；不因 V 不足而只挑 V-rich 实例。

## 3. 标签与复核

使用与 19 相同的 canonical、独立 validator 和最新 semantic adjudicator，包括 launch-failure、test provenance、editor-view、no-op build、runtests/django-admin、elision 和 terminal 修复。任何新发现的错误必须保留旧输出并修正，不得直接改写历史标签。

独立 transition review 必须覆盖扩展样本及合并后的 class changes；剩余具体错误为 0 才允许选择。

## 4. 概率与权重

合并后是 349-instance 全候选框，候选阶段 inclusion probability 为 **1**，不再使用 19 的 192/349 因子。

设合并候选中 label L 的数量为 `N_L`：

- 若 `N_C<36` 或 `N_V<36`，保持 `STRATIFIED_DESIGN_BLOCKED_INSUFFICIENT_CLASS`，不得减少配额。
- 若满足，则按 C/V 分层，以 `SHA256(UTF8(seed + "|" + label + "|" + run + "|" + instance))` 排序选择 **36 C + 36 V = 72 development packages**。
- 每类至少 4 repositories；每臂每类至少 12 packages，未满足即 blocked。
- 分层条件 inclusion probability：`p_L=36/N_L`；design weight：`w_L=N_L/36`。
- 权重只对应从全候选框到分层 development 的条件抽样，不修正标签错误、非响应、frame coverage 或生产分布。按 instance 聚类并报告 run/repository/instance-equal 敏感性。

## 5. 禁止事项

- 不根据模型表现、official resolved、旧模型标签或成功/失败轨迹挑选实例。
- 不把扩展池称为生产总体，不把 V-enriched 结果称为自然类别比例。
- 不在下载目录执行代码、轨迹命令或构建工具。
- 只有全候选标签、配额和独立复核全部通过，才形成 `STRATIFIED_DEVELOPMENT_SAMPLE_FROZEN`；否则保留 blocked 证据。
- 本设计不调用模型、不创建 GPU 或 RunPod 资源，`icml_ready=false`。
