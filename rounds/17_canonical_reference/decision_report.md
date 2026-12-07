# Canonical reference v2/v4 决策报告

日期：2026-11-25  
最终状态：**CANONICAL_REFERENCE_BLOCKED_NO_FORMAL**  
正式样本量：未计算、未授权；模型/GPU 批次：未启动。

## 1. 输入与独立实现

- 只读复用 16 的 48 instances × R1/R2 = **96 trajectories**；没有重新下载、扩样或替换。
- 冻结 canonical event schema：原生 event ID、统一 ordinal、路径/文件角色、执行角色、witness 完成证据和 terminal 语义。
- A canonicalizer：13 tests、56 assertions，零失败。
- B independent validator v4：28 tests、163 assertions，零失败。
- B 从原始 action/result 独立重建路径、角色、执行 witness 和标签；`validation_passed=29`，全部用于最终 intersection。

## 2. 最终结果

| Implementation / intersection | C | V | INSUFFICIENT |
|---|---:|---:|---:|
| A canonicalizer | 22 | 10 | 64 |
| B independent validator v4 | 20 | 9 | 67 |
| **Exact intersection** | **20** | **9** | **67** |

- Label agreement：**93/96 = 0.96875**。
- Joint canonical-step agreement：**85/96 = 0.885417**。
- R1：**1 C、7 V、40 U**；R2：**19 C、2 V、27 U**。
- 剩余 disagreement types：last_real_test 11、label 3；last_modification 和 terminal_boundary 均为 0。

统一 schema 和具体正确性修复显著提高了标签和步骤一致性，但 joint-step 仍未达到 ≥0.90，C/V 覆盖也未达标。

## 3. 保留的正确性修复

B_v1 的三个问题已修复并保留历史：

1. `/workspace/<file>` 误当 source；现正确区分 SCRATCH、NEW_TEST、EXISTING_TEST 和 repository source。
2. `last_real_test` 错留 pre-modification test；现严格要求 modification < real test < terminal。
3. R1 `exit_cost` 误当 terminal；现只接受唯一最终显式 submit。

B_v4 进一步补齐冻结协议已规定的 `python -m pylint` 和两种 elision marker；未改变 curl、pip+test、rm+make html、mixed write/test 或 docs-build 语义。

B_v1、B_v3、provisional gate、interface_v1 和早期报告全部保留，未通过删除失败或调参追求通过率。

## 4. 环境与旧版本对照

- 29/29 accepted rows 有可解析独立 test_output，环境覆盖率 **100%**。
- 环境资产只在 canonical reference freeze 后读取，没有修改任何标签。
- 与 16 的旧 reference 比较，统一 `COMPLIANT=C`、`VIOLATION=V` 后标签一致率为 **94.7917%**，5/96 不一致。

Post-submit evaluator 输出不能证明 agent 在最后修改后、submit 前完成测试，也不能作为 official VT gold。新协议不是对旧结果的“确认”，只是更严格验证后的参照。

## 5. 门槛结果

通过：

- 96/96 输入与原始 hash 完整；
- Label agreement ≥0.90；
- 所有 accepted rows 均通过 B 独立验证；
- 环境覆盖≥80%；
- 环境及旧标签只在 freeze 后读取。

失败：

- Joint canonical-step agreement <0.90；
- C<24、V<24；
- R1/R2 每臂每类≥8 不满足；
- 每类至少 4 repositories 不满足。V 仅覆盖 django、sphinx-doc、sympy。

因此 `formal_sample_size_authorized=false`，不得启动正式模型实验或通过扩量、替换样本、降低一致性标准来放行。

## 6. 下一轮必须先完成的工作

1. 对剩余 3 个标签分歧做独立语义复核：curl 的 read-only/ambiguous、pip install+test 的混合写入、rm+make html 的混合写测。
2. 对 11 个 last_real_test 分歧做独立人工或可执行验证；其中 9 个双方都已是 U，不能为减少分歧而改成 C/V。
3. 保持 v4 的文件角色、decisive interval、lint 和 elision 修复，不再通过增加命令猜测规则追求一致率。
4. 只有语义一致性达标后，才设计具有 C/V 分层和设计权重的新 development 样本；当前 96 不能被事后扩成成功样本。

当前瓶颈是剩余参照语义与类别覆盖，不是 GPU。`production_external_validity=open`、`global_checker_soundness=open`、`icml_ready=false`。

机器依据：`results/final_canonical_gate.json`、`canonical_reference_summary.json`、`canonical_environment_summary.json`。
