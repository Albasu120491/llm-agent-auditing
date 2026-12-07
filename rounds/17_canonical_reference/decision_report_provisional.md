# Canonical reference v2 决策报告

日期：2026-11-25  
最终状态：**CANONICAL_REFERENCE_BLOCKED_NO_FORMAL**  
正式样本量：未计算、未授权；模型/GPU 批次：未启动。

## 1. 输入与实现

- 只读复用 16 的 48 instances × R1/R2 = **96 trajectories**；没有重新下载、扩样或替换。
- 冻结 canonical event schema：原生 event ID、统一 ordinal、文件角色、执行角色、完成证据和 terminal 语义。
- A canonicalizer：13 tests、56 assertions，零失败。
- B independent validator：21 tests、98 assertions，零失败。
- B 不只检查 JSON 形状，还从原始 action/result 独立重建路径、角色、witness 和标签；`validation_passed` 仅 23 rows。

## 2. 结果

| Implementation / intersection | C | V | INSUFFICIENT |
|---|---:|---:|---:|
| A canonicalizer | 22 | 10 | 64 |
| B independent labels | 24 | 11 | 61 |
| B 对 A 直接验证接受 | 16 | 7 | 73 |
| **Exact intersection** | **16** | **7** | **73** |

- Label agreement：**87/96 = 0.90625**，达到 ≥0.90。
- Joint canonical-step agreement：**61/96 = 0.635417**，远低于 ≥0.90。
- Accepted determinate=23，全部具有 B `validation_passed=true`。
- R1：**1 C、7 V、40 U**；R2：**15 C、0 V、33 U**。
- Disagreement types：last_real_test 29、terminal_boundary 8、last_modification 7、label 9。

统一 schema 消除了枚举和原生事件表示差异，使标签一致率超过 90%，但没有解决“为什么选择同一个最后测试/修改/边界”的语义分歧。

## 3. 环境与旧版本对照

- 23/23 accepted rows 有可解析独立 test_output，环境覆盖率 **100%**。
- 环境资产只在 canonical reference freeze 后读取，没有修改任何标签。
- 与 16 的旧 reference 比较，标签一致率为 **72.9167%**，26/96 不一致。
- 相比旧 intersection 的 18 C、6 V、72 U，新结果为 16 C、7 V、73 U；这不是质量提升证明，只是不同测量协议下的不同参照。

Post-submit evaluator 输出仍不能证明 agent 在最后修改后、submit 前完成测试，也不能作为 official VT gold。

## 4. 门槛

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
- 每类至少 4 repositories 不满足。

因此 `formal_sample_size_authorized=false`，不得启动正式模型实验或通过扩量、替换样本、降低步骤一致性标准来放行。

## 5. 保留的 development 失败

1. 初次合并要求 B 重复 A 的全部角色字段，而 B 已独立验证这些语义但只输出 canonical event ID/ordinal，导致 interface-only joint-step=0。该 interface_v1 已保留；随后仅按原生事件身份比较，语义验证仍由 B 决定。
2. A 的 record-level quality notes 最初遗漏，后从 elision events 派生；标签未改变。
3. A 最初只识别方括号 elision，补充 `<response clipped>` 后仍保持相同标签。
4. 16 的 A/B 所有早期失败、provisional 结果和 negative results 均未修改。

## 6. 下一轮必须先完成的工作

1. 对 last_real_test 的 29 个分歧做独立人工或可执行验证，统一“真实复现执行”与任意可执行命令的边界，不能继续扩大测试命令猜测规则。
2. 对 8 个 terminal 分歧验证 R2 exhaustion/submit 的完整性，必要时要求显式 terminal receipt，而不是把数组结束自动当作可靠边界。
3. 对 7 个最后修改分歧核对原生文件角色和最终 source patch，但不得用 post-submit patch 反推 pre-submit 时序。
4. 若新 development 达到语义一致性，再单独设计具有 C/V 分层和设计权重的样本；当前 96 不能被事后扩成成功样本。

当前瓶颈仍是参照测量和类别覆盖，不是 GPU。`production_external_validity=open`、`global_checker_soundness=open`、`icml_ready=false`。

机器依据：`results/final_canonical_gate.json`、`canonical_reference_summary.json`、`canonical_environment_summary.json`。
