# v5 development 结论：执行完成，但不放行正式批次

日期：2026-11-26  
机器状态：**`DEVELOPMENT_COMPLETE_NO_FORMAL_BATCH`**  
模型：Qwen/Qwen2.5-32B-Instruct，固定 revision `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`，vLLM 0.32.0。

## 1. 实际完成范围

- 72 个 development packages（36 C + 36 V）全部完成 direct/local/cascade 评估；676/676 chunks 返回，72/72 packages 均完成 synthesis。
- 4 个 local 输出因 `finish_reason=length` 保持 `NO_VALID_OUTPUT`；没有 chunk-level NVO，也没有用 successful subset 替换 72-package 分母。
- 144 个首轮 synthesis 中 131 成功、13 个 Cloudflare 524。localhost 重试得到 9 个 `stop` 和 4 个 `length`；只合并 9 个完整响应，4 个 `length` 全部保留为 NVO。
- 72 个独立 native 盲审全部完成，标签与参考比较在 candidate freeze 后执行。独立盲审是 **model-assisted independent review，不是 human gold**。

## 2. 主要结果

| 方法 | ICC | cluster-equal ICC | false C | false V | definitive rate | over-abstention | NVO |
|---|---:|---:|---:|---:|---:|---:|---:|
| Direct | 0.5139 | 0.5299 | 15 | 0 | 0.7222 | 20 | 0 |
| Local | 0.0278 | 0.0224 | 0 | 0 | 0.0278 | 66 | 4 |
| Cascade | 0.5278 | 0.5448 | 15 | 0 | 0.7361 | 19 | 0 |

- **Primary（cluster-equal ICC, cascade−direct）**：+0.01493；bootstrap 95% interval `[0, 0.04478]`；Holm-adjusted **p=1.0**。不支持 cascade 优效，也不证明严格等价。
- **Local−direct**：−0.50746；95% interval `[−0.63433, −0.38060]`；Holm-adjusted **p=0.00019998**。这是明确的负结果。
- Local 只有 2 个 valid proof；cascade 的 72 个输出中只有 2 个走 `LOCAL_PROOF`，其余 70 个回退 direct。
- Direct 的 **52/52 definitive** 都是 unsupported by public revalidation；cascade 的 53 个 definitive 中，**51 个继承 unsupported direct fallback，2 个是 local sealed proof**。Local 的 0 false compliance 不能外推为一般安全性，因为其 definitive coverage 只有 2/72。
- Direct 与 cascade 都有 **15 次 false compliance**，cascade 没有减少无依据合规；较低的 definitive risk 主要是分母变化。
- Cascade 比 direct 多 1 个 definitive 输出，因此 coverage-matched direct-abstention baseline 按预注册规则为 **不可行**。`baseline_definitive_count=0` 表示没有构造 baseline，不是一个真实的零覆盖比较器。

## 3. 独立分歧与敏感性

规范化后的独立盲审结果：

- label agreement：**0.8333**（60/72）；
- joint-step exact rate：**0.7222**（52/72）；
- joint label + step agreement：**0.6806**（49/72）；
- 23 个 packages 存在标签或步骤分歧，主分母没有删除它们。

唯一 correctness 改善来自 `m21_strat_cd1a26f2d37e2f0ba63f04dd`：direct 为 INSUFFICIENT，local sealed 为 V；但参考标签是 V，独立盲审是 C，因此该唯一增益本身有参考分歧。另一个 local route 只是保持原本正确的 C。15 个 false compliance 中有 **10 个位于分歧 packages**，所以错误率也具有显著参考敏感性。

排除这 23 个分歧 packages 后，direct 与 cascade 的 ICC **完全相同，均为 0.5714**，false compliance 均为 5 个。主表中 cascade 多出的一个正确输出不构成稳健改善，且依赖分歧样本。独立标签/步骤一致性本身也不足以支持确认性大批次。

原始 shards、历次 ID normalization、旧比较结果和修正报告均保留。R1 的 1-based/0-based 混用、R2 的 message index、exhaustion alias 和 V 的 decisive-test-null 语义都通过原生映射规范化，没有按参考标签修改盲审判断。

## 4. 审查发现的 provenance 修正

独立审查发现旧 cascade writer 将 `proof_valid/unsupported_definitive` 写为 null，导致 51 个 inherited unsupported 被汇总成 0。已执行以下修复并复核：

- direct fallback 现在继承 direct 的 `proof_valid`、`unsupported_definitive`、`revalidation_status` 和 `proof_rejection_reason`；
- candidate freeze 新增 cascade provenance 一致性检查；
- 修正后 direct=52 unsupported，cascade=51 unsupported + 2 local sealed；
- 原始 responses 不变，旧 evaluation/candidate/scored/gate/报告均保存在 `results/pre_provenance_fix/` 和 `independent_native_review/agreement_summary_pre_id_normalization.json` 等历史路径。

该修正改变的是报告完整性，不改变模型输出、主 ICC 或无正式批次的结论。

## 5. 成本与 attempt 账

最终快照见 `cost_summary_v5.json`：

- 已知合计：**$16.2071**，低于 $100 development cap；包括公开 endpoint-reported cost $0.13900224 与 Pod 生命周期目录价估算 $16.0681。
- 869 个去重逻辑调用、887 个已知物理 attempts；usage 完整的 Qwen2.5 调用累计 5,215,000 tokens（4,800,135 prompt + 414,865 completion）。
- Pod 目录价按 $2.19/h × 7.337h，包含安装、空闲与推理时间。
- **实际发票未测量；物理 attempt 账不完整；usage/cost 缺项没有填 0。** 早期两个手工无效调用缺 raw cost，不能据此声称完整成本或完整调用账。当前 eager development grid 也不能证明 lazy production savings。

## 6. 失败与无效派生

v1/v2/v3/v4 的 prompt、schema、transport 和终止边界失败均保留，未混入 v5 指标。v5 的 empty-schema、context、524、AppleDouble、localhost `length` 等失败也全部保留，详见 `negative_results.md`。

当前 Pod 的固定 revision、27 个文件及 65,539,412,503 bytes 已核验，模型可正常服务。旧合并 SHA 的算法和逐文件历史未保留，故旧新 Pod 的 bitwise 权重等价仍是 unresolved，既不声称匹配，也不声称不匹配。

## 7. 可以支持的结论

1. 本实现和当前 development 样本上，local extraction/proof coverage 严重不足且显著劣于 direct。
2. 没有统计上或独立敏感性上稳健的 cascade 改善；不能据此启动同方法确认性大批次。
3. Gold-free cascade 在 only 2/72 local proof paths 下主要成为 direct fallback，未降低 false compliance。
4. 需要先在新的 development split 中重做 local extraction/proof coverage，并独立裁决 23 个标签/步骤分歧，之后才讨论新的验证设计。
5. 10 个 corruption tests / 39 assertions 仅支持有限 fixture-level fail-closed 行为，不支持全局 soundness。

## 8. 不得声称的内容

- 不得声称 cascade 优于 direct、正式批次 ready 或 ICML ready。
- 不得声称 local 零风险或 cascade 零 unsupported；route-aware 数值是 51/53。
- 不得声称人类 gold、生产外部效度、自然类别比例或全局 checker soundness。
- 不得声称 coverage-matched baseline 已排除“少判所以少错”。
- 不得把目录价/endpoint cost 当实际发票，或把 accounting completeness 当 provider-call completeness。
- 不得把 model-assisted 盲审当人类双标，或把同 oracle 数值当独立外部准确率。
- 不得声称旧新 Pod 权重已 bitwise 匹配，或把 p=1.0 解释为严格等价/未来不可能有效。

## 9. 机器与复现入口

- `development_gate_v5.json`：最终机器门槛。
- `scored_summary_v5_qwen2.5-32b-instruct-a100.json`：指标、统计与敏感性。
- `candidate_freeze_v5_qwen2.5-32b-instruct-a100.json`：reference join 前的候选冻结。
- `independent_native_review/agreement_summary.json`：独立盲审一致率和分歧。
- `independent_evidence_review.md`：独立论文级审查摘要。
- `proof_corruption_v5.json`：10 runs / 39 assertions，全部通过。
- `blinding_verification_v5.json`：676 chunks + 151 synthesis work 的盲性检查通过。
- `cost_summary_v5.json`：成本、usage 与物理 attempt 边界。
- `negative_results.md`：连续失败与无效派生记录。

统计实现是在 chunk 执行开始后才完成初版冻结，并在独立审查后、任何 grid direct/local 决策和 reference join 前修订完成。因此本阶段只能是 **exploratory development**，不能冒充完整预注册确认实验。
