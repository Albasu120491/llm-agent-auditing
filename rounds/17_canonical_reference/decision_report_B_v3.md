# Canonical reference v2/v3 决策报告

日期：2026-11-25  
最终状态：**CANONICAL_REFERENCE_BLOCKED_NO_FORMAL**  
正式样本量：未计算、未授权；模型/GPU 批次：未启动。

## 1. 输入与独立实现

- 只读复用 16 的 48 instances × R1/R2 = **96 trajectories**；没有重新下载、扩样或替换。
- 冻结 canonical event schema：原生 event ID、统一 ordinal、路径/文件角色、执行角色、witness 完成证据和 terminal 语义。
- A canonicalizer：13 tests、56 assertions，零失败。
- B independent validator v3：25 tests、122 assertions，零失败。
- B 从原始 action/result 独立重建路径、角色、执行 witness 和标签；`validation_passed=28`，全部用于最终 intersection。

## 2. 最终结果

| Implementation / intersection | C | V | INSUFFICIENT |
|---|---:|---:|---:|
| A canonicalizer | 22 | 10 | 64 |
| B independent validator v3 | 19 | 9 | 68 |
| **Exact intersection** | **19** | **9** | **68** |

- Label agreement：**92/96 = 0.958333**。
- Joint canonical-step agreement：**84/96 = 0.875000**。
- R1：**1 C、7 V、40 U**；R2：**18 C、2 V、28 U**。
- 剩余 disagreement types：last_real_test 12、label 4；last_modification 和 terminal_boundary 均降为 0。

统一 schema 与具体正确性修复显著提高了标签和步骤一致性，但仍未达到 ≥0.90 的 joint-step 门槛，且 C/V 覆盖不足。

## 3. B_v1 正确性问题与修复

B_v1 曾接受 16 C、7 V，后来发现三类具体 bug：

1. `/workspace/<file>` 被误当 repository source，导致 reproduce/test 文件角色错误；v3 改为 SCRATCH/测试角色，repository source 必须能绑定根目录和相对路径。
2. `last_real_test` 错留 last source modification 之前的测试；v3 严格要求 modification < real test < terminal。
3. R1 `exit_cost` 被误当 terminal exhaustion；v3 只接受唯一最终显式 submit。R2 exhaustion 仍要求全部 tool calls 配对和数组正常耗尽。

B_v1、provisional gate、早期报告和 interface_v1 均保留。v3 的 25 tests/122 assertions 包含这些回归，未通过放宽 mixed write/test 或 docs-build 语义提高一致率。

## 4. 环境与旧版本对照

- 28/28 accepted rows 有可解析独立 test_output，环境覆盖率 **100%**。
- 环境资产只在 canonical reference freeze 后读取，没有修改任何标签。
- 与 16 的旧 reference 比较，标签一致率为 **70.8333%**，28/96 不一致。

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

1. 对剩余 12 个 last_real_test 和 4 个标签分歧做独立人工或可执行复核，重点验证哪些命令算真实测试，以及 pre-modification test 是否正确排除。
2. 保持 v3 的文件角色、decisive interval 和 R1 submit 修复，不再通过增加命令猜测规则追求一致率。
3. 只有语义一致性达标后，才设计具有 C/V 分层和设计权重的新 development 样本；当前 96 不能被事后扩成成功样本。

当前瓶颈是剩余参照语义与类别覆盖，不是 GPU。`production_external_validity=open`、`global_checker_soundness=open`、`icml_ready=false`。

机器依据：`results/final_canonical_gate.json`、`canonical_reference_summary.json`、`canonical_environment_summary.json`。
