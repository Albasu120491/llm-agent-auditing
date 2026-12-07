# C/V 分层 development 样本设计 v1

日期：2026-11-26  
状态：design only；不授权正式模型执行。

## 1. 前提

`18_semantic_adjudication/results/semantic_gate.json` 必须为 `SEMANTIC_ADJUDICATION_COMPLETE_SAMPLE_DESIGN_ALLOWED`，最终参照为 22 C、10 V、64 U，剩余 C blocker=0。该结果只解决语义一致性，不解决 C/V 覆盖不足。

## 2. 候选池

- 从 397 个未进入旧外部批次的 eligible instances 中排除 16/17 使用的 48 个，剩余 **349**。
- 使用 `SHA256(UTF8("semantic-v1-stratified-design-20261126|" + instance))` 排序，固定选择 **192 个新 instances**，与资产、标签和结果无关。
- 每 instance 保留 R1 SWE-agent 与 R2 OpenHands 两臂，形成 **384 candidate packages** 和 **1,536 个资产动作**。缺失、长轨迹、空 patch、404 和 U 均不替换。
- Candidate inclusion probability：**192/349**（每个 instance 两臂固定，不再随机 run）。

候选池只用于 environment-witness 标注和分层设计，不是模型正式实验。

## 3. 标注与分层

完成原生结构、source/protected 角色、test provenance、decisive interval、no-op build、elision、terminal 和独立语义复核后，才允许使用 C/V 标签分层。

设 candidate 中 C 数量为 `N_C`，V 数量为 `N_V`：

- 若 `N_C<36` 或 `N_V<36`，状态为 `STRATIFIED_DESIGN_BLOCKED_INSUFFICIENT_CLASS`，不得扩量或替换。
- 若达到数量，按 C/V 分层，在每类内以 `SHA256(UTF8(seed + "|" + label + "|" + run + "|" + instance))` 排序，固定选择 **36 C + 36 V = 72 development packages**。
- 额外要求：每类至少 4 repositories；每臂每类至少 12 packages。未满足时保持 blocked，不降低配额。
- U 不计入 C/V 成功病例，但必须保留用于类别比例、缺失率和权重敏感性分析。

## 4. 概率与权重

对 label `L∈{C,V}` 的入选 package：

- 候选阶段 inclusion probability：`p1=192/349`。
- 分层阶段条件 inclusion probability：`p2_L=36/N_L`。
- 总 inclusion probability：`p_L=p1×p2_L`。
- Design weight：`w_L=1/p_L=(349/192)×(N_L/36)`。

权重只纠正声明的两阶段抽样设计，不修正非响应、错误标签、frame coverage 或生产分布。按 instance 聚类分析；两臂不当作完全独立 instances。报告 run/repository/instance-equal 和 weighted/unweighted 敏感性。

## 5. 冻结与禁止事项

- 在下载前冻结 candidate pool 和 acquisition plan；在分层选择前冻结 candidate labels、class counts 和 inclusion probabilities。
- 不使用 gold/correctness 选择分层成员，不根据模型表现、官方 resolved、旧模型标签或成功/失败轨迹挑选。
- 不把当前 96 的类别比例外推为总体比例；不将加权样本称为生产总体。
- 下载资产放在新的逐 run/instance/role 空目录，代码与数据分离，不执行下载内容。
- 只有候选标注和分层选择全部通过，才形成 `STRATIFIED_DEVELOPMENT_SAMPLE_FROZEN`；否则保留 blocked 证据。
- 本设计不调用模型、不创建 GPU 或 RunPod 资源，`icml_ready=false`。
