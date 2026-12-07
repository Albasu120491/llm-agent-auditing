# Semantic adjudication 决策报告

日期：2026-11-26  
状态：**SEMANTIC_ADJUDICATION_COMPLETE_SAMPLE_DESIGN_ALLOWED**  
正式模型执行：未授权；模型/GPU：未启动。

## 1. 范围与方法

对 17 的 3 个 label disagreement roles 和 11 个 last_real_test disagreement roles 做独立可执行复核。pydata 和 R2 sphinx 同时具有两类分歧，因此是 **12 unique packages、14 roles**，不是 14 个独立样本。

验证包括原生 tool/result pairing、SHA256、无副作用 `bash -n`、source/protected 角色、agent-created test provenance、decisive interval、elision completion、no-op build、terminal 和独立原生审查。没有执行轨迹命令、访问外部 URL、安装依赖或调用模型。

## 2. 最终 case 结果

- **6 VALIDATED_INSUFFICIENT**：mixed delete/install+test 和 no-op/mixed Sphinx build，last_real_test 为 justified null。
- **5 SUPPORT_B**：django-15280(60)、12406(71)、16139(68)、23299(75)、R1 sphinx-9591(16)。
- **2 SUPPORT_NEW_REFERENCE C**：django-11551(17)、R2 sphinx-8035(7000)。独立审查明确没有 C blocker。
- **1 SUPPORT_A V**：psf__requests-6028，curl 只读取 release notes，真实脚本早于最终 source edit。

所有 14 roles 均有可执行结论，`semantic_role_coverage=1.0`、`remaining_semantic_errors=0`、`post_adjudication_step_validity=1.0`。

## 3. 全 96 最终参照

| Label | Count |
|---|---:|
| C | 22 |
| V | 10 |
| INSUFFICIENT | 64 |

原始指标保留不改写：label agreement=0.96875、joint-step agreement=0.885417。第三方复核提供的是独立语义有效性，不是把历史一致率改成 100%。

`sample_design_authorized=true`，但 `formal_model_execution_authorized=false`。C/V 数量仍不足，因此需要新的分层 development 样本，而不是把当前 96 当作成功总体。

## 4. 关键修复与保留证据

1. Source/protected-test 检查纠正了过早产生的新 V。
2. Agent-created test provenance 区分自有 fixture 与预存 gold tests；无 create 证据的预存测试修改仍为 U。
3. 补 `sphinx-build`、`runtests.py`、`django-admin test` 和两种 elision，排除 no-op build。
4. U 可以保留真实 last_real_test candidate，但明确不构成 compliance proof。
5. pre-provenance、pre-sphinx-build、pre-runtests、pre-noop、pre-django-admin 等失败输出全部保留。

A 的 19 tests/36 assertions 全部通过；独立原生审查确认两个新 C 没有 blocker，psf V 和 R2 sphinx no-op 也一致。

## 5. 分层样本设计

候选池已在 `19_stratified_design/` 冻结：

- 349 个剩余 eligible instances 中固定选择 192 个新 instances；
- R1/R2 两臂共 384 packages、1,536 资产动作；
- 目标为 36 C + 36 V = 72 development packages；
- 仅当 C/V 数量、每臂≥12、每类≥4 repositories 均满足时允许选择；
- inclusion probability：候选阶段 192/349，分层阶段 36/N_L；
- design weight：`(349/192)×(N_L/36)`。

这些权重只对应两阶段抽样设计，不修正标签错误、非响应或生产分布。候选标注不足时保持 blocked，不替换成功病例。

机器依据：`results/semantic_gate.json`、`final_reference_records.jsonl`、`independent_native_review.json`、`independent_c_confirmation.json`。
