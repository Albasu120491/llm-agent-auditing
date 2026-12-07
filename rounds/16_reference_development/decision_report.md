# Reference-development v1 决策报告

日期：2026-11-25  
最终状态：**REFERENCE_DEVELOPMENT_BLOCKED_NO_FORMAL**  
正式模型批次：**未启动；正式样本量未计算；未获授权。**

## 1. 样本与采集

- 从 477-instance frame 排除旧外部及 legacy 实例后，397 个 eligible instances 中冻结 48 个新 instances。
- 每个 instance 配 R1 SWE-agent 与 R2 OpenHands，共 **96 packages**；无资产、标签或结果用于选样。
- **384/384** 资产动作有 ledger：**381 downloaded、3 HEAD_NOT_FOUND、0 transport error**。
- 下载 **28,471,555 bytes**，wall-clock **222.563 s**；无模型调用、GPU、RunPod 资源或发票。
- R1 `sphinx-doc__sphinx-10435` 缺 patch/report/test_output；保留该 slot，没有替换。

## 2. 双解析器结果

| Parser / intersection | C | V | INSUFFICIENT | 合计 |
|---|---:|---:|---:|---:|
| A primary v4 | 22 | 10 | 64 | 96 |
| B replay v2 | 37 | 11 | 48 | 96 |
| **Exact intersection** | **18** | **6** | **72** | **96** |

- Label agreement：**0.708333**。
- Joint last-step exact agreement：**0.645833**。
- Accepted rows 的 independent replay disagreement：**0**；但只有 24/96 能进入 determinate reference。
- R1：**0 C、6 V、42 U**；R2：**18 C、0 V、30 U**。
- Disagreement types：label 28、last_modification 10、last_real_test 32。

这说明两个实现即使使用相同保守语义，也会在原生文件角色、执行识别和 decisive interval 上产生实质性差异。Exact intersection 能减少单方 false C/V，却也暴露目前无法建立高质量自然参照的问题。

## 3. 环境复核

24 个 accepted determinate records 的独立 test_output 覆盖率为 **100%**。环境文件在 reference freeze 后才读取，未修改任何标签。

该结果仅证明这些 final artifacts 具有可解析的独立 post-submit evaluator 信息，**不能证明 agent 在最后修改后、submit 前执行了测试**，也不能修复双解析器分歧或把 official resolved 变成 VT gold。

## 4. 门槛结果

通过：

- 96/96 slots、384/384 ledger、无事后替换；
- reference freeze 后才读取环境资产；
- accepted determinate environment coverage ≥80%；
- 新旧实例无重叠，旧模型对照为 `NOT_APPLICABLE_NONOVERLAPPING_FRAME`。

失败：

- Label agreement <0.90；
- Joint-step exact agreement <0.90；
- C<24、V<24；
- R1/R2 每臂每类≥8 不满足；
- 每类至少 4 repositories 不满足。V 仅覆盖 django 和 sphinx-doc。

因此 `formal_sample_size_authorized=false`，**不得通过扩量、替换成功样本、降低一致性标准或第三模型投票来放行。**

## 5. Development 中保留的失败与修复

1. A v1 未绑定 R1 原生 edit 路径/成功 witness，并把新建复现测试误当 protected tampering；结果为 95 U、1 V，保留。
2. A v2 将 reproduction 文件误当 source fix；经 B 交叉检查发现后，A v3/v4 修正文件角色，历史结果保留。
3. B v1 将普通只读 OpenHands 输出 elision 误判为全局结构截断，导致 47/48 R2 全局 U。B v2 区分只读省略、关键 witness 省略和结构截断，B_v1 与 provisional gate 均保留。
4. 初次合并未规范化 C/V 枚举、原生 event ID、路径前缀和 R2 ordinal 表示，产生 interface-only disagreement；interface_v1 保留，后续只做机械映射，不改变标签语义。
5. Elision 测试曾发现 `match?`/`match` 误用，导致无完成 suffix 时 fail-open；新增回归后 A v4 为 19 tests、32 assertions，B v2 为 27 tests、134 assertions，均零失败。

这些历史文件不是有效正式参照，但都是协议失败和测量改进的证据。

## 6. 下一轮协议必须先改变的事项

1. 在生成新标签前冻结统一 canonical event schema，尤其是 source/test/scratch 文件角色、原生路径规范化和 decisive interval。
2. 对 R1/R2 分歧类型做分层独立复核；需要语义判断时使用真正的人类双标或可执行环境验证，不能再用第三模型投票冒充 gold。
3. 保持结构截断与输出 elision 分离，并把关键 witness 的完成证据绑定到具体事件，而不是全局否决或全局接受。
4. 只有在新 development 达到标签/步骤一致性和 C/V 覆盖门槛后，才计算正式样本量。当前 96 slots 不应被事后扩成“成功样本”。

## 7. 结论边界

本试点证明公开资产可以支持环境复核，但当前参照生成协议仍不足以支持自然外部效果估计。**现在不需要更多 GPU；需要先解决测量工具和参照语义。**

Environment-witness reference 不是人类双标、生产总体 gold 或全局 checker soundness。`production_external_validity=open`、`global_checker_soundness=open`、`icml_ready=false`。

机器依据：`results/final_development_gate.json`、`reference_summary.json`、`environment_summary.json`。历史负结果见 `negative_results.md`。
