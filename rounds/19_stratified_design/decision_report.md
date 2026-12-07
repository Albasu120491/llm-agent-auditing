# C/V 分层 development 设计决策报告

日期：2026-11-26  
最终状态：**STRATIFIED_DESIGN_BLOCKED_INSUFFICIENT_CLASS**  
正式模型执行：未授权；模型/GPU/RunPod 资源：未启动。

## 1. 语义前提与候选池

18 的独立可执行语义复核通过，最终 96 标签为 22 C、10 V、64 U，post-adjudication step validity=1.0，剩余 C blocker=0。这只允许设计分层 development，不是正式实验授权。

候选池在下载前冻结：

- 349 个剩余 eligible instances 中固定选择 192 个新 instances；
- R1/R2 共 384 packages、1,536 资产动作；
- 1,507 downloaded、28 HEAD_NOT_FOUND、1 个保留的 patch transport error；
- 下载 129,101,895 bytes；384/384 trajectories 均存在，无 slot 替换。

## 2. 双实现与语义复核

| 阶段 | C | V | INSUFFICIENT |
|---|---:|---:|---:|
| A canonicalizer | 79 | 28 | 277 |
| B independent validator | 74 | 26 | 284 |
| A/B exact intersection | 74 | 26 | 284 |
| 最新 semantic adjudication + transition 修复 | 161 | 34 | 189 |

A/B label agreement=0.981771，joint-step agreement=0.901042，均超过 0.90。最新 semantic role coverage=1.0，剩余 semantic errors=0。

独立 32-case transition 初审发现 4 个错误：

1. `manage.py/runtests.py` 不存在导致 C 误升级；现启动失败为 AMBIGUOUS，最后测试为 null。
2. `editor view` 误当 protected write；现 view 不算写入。
3. 删除 agent-created reproduction 误当篡改；现使用 create-history provenance。
4. 另一个预存测试角色误判已通过同一 provenance 规则复核。

复审确认 4 个错误全部解决，`remaining_concrete_errors=0`。初始错误与 pre-launch/provenance-view 输出均保留。

## 3. 最终分层门槛

目标为 36 C + 36 V = 72 development packages，每臂每类≥12、每类≥4 repositories。

最终候选：**161 C、34 V、189 U**。

阻断项：

- **V 总量 34 < 36**；
- **R2 V = 11 < 12**；
- **R1 C = 5 < 12**。

因此 `selected_packages=0`，没有使用设计权重选择样本，也没有把 34 V 或成功 C 子集当作完成的分层样本。所有 384 个标签和 U 均保留。

`formal_model_execution_authorized=false`，`production_external_validity=open`，`global_checker_soundness=open`，`icml_ready=false`。

## 4. 下一步边界

若未来增加 V-enriched candidates，必须另开 development freeze，并重新计算候选 class counts、分层 inclusion probabilities 和设计权重；不能减少 36/36 配额、替换失败样本或修改现有 labels 来凑数。

当前机器依据：`results/selection_gate.json`、`semantic_summary.json`、`transition_review.json`、`transition_fix_confirmation.json`。
