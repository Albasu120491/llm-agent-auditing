# 独立论文级证据审查

日期：2026-11-26  
方式：独立 read-only 审查，不修改原始实验文件，不运行模型调用。

## 审查结论

**不批准正式更大确认性批次、cascade 优效声称或 ICML-ready 声称。** 当前合适的交付是透明的 negative/limited-feasibility development 结果。

## 主要阻塞

1. **Primary effect 不稳健。** Direct 37/72 correct，cascade 38/72；cluster-equal difference +1/67，Holm-adjusted p=1.0。唯一改善来自一个参考分歧 package；排除 23 个分歧 packages 后 direct 与 cascade 完全一致。
2. **False compliance 没有改善。** 两种方法均为 15/36 V；其中 10/15 位于分歧 packages。错误率本身也具有参考敏感性。
3. **Local proof coverage 太低。** 只有 2/72 definitive，66 INSUFFICIENT，4 NVO。0 false compliance 不能解释为一般安全性。
4. **Cascade provenance 曾错误写为 null。** 51/53 definitive 实际继承 unsupported direct fallback，2 个是 local sealed proof；52/52 direct definitive 均 unsupported。该报告缺陷已在后续派生结果中修复，并保留旧版本。
5. **参考有效性与循环风险未完全解决。** 独立盲审为 model-assisted，不是 human gold；23/72 disputed，12 个 label mismatch。结果只能称 supplied-reference agreement，不能称 human-validated accuracy。
6. **没有 coverage-matched baseline 或完整成本案例。** Baseline 因 53 vs 52 不可行；abstention/coverage 替代解释仍未检验。成本不是发票，usage/attempt 有缺项，eager development grid 不能证明 lazy production savings。

## 支持的有限结论

- Direct 在 supplied references 下频繁产生 false compliance：15/36 V。
- Cascade 与 direct 几乎相同：70 direct fallbacks、2 local-proof routes、仅一个 correctness change，且该 change 有参考分歧。
- Local 在本批次显著降低 correctness coverage，属于开发阶段负结果。
- Candidate-freeze/reference-join 顺序、NVO 分离、baseline infeasible 处理和失败 lineage 保存是一致的。
- 10 个 corruption fixtures / 39 assertions 通过，仅支持有限 fixture-level fail-closed 行为。
- 已知记录成本低于指定 known-cost cap。

## 不得声称

- cascade 提升 ICC、降低 false compliance/violation/unsupported，或零 unsupported；
- local 安全、零 false-compliance 风险或普遍验证 cascade；
- 敏感性分析支持 cascade 稳健性；
- supplied references 是 human gold、生产真值或自然 prevalence；
- blinding 检查完全排除泄漏、循环性或 shared-oracle bias；
- coverage-matched baseline 通过，或排除 abstention 解释；
- 成本/latency/token 证明生产效率或 lazy savings；
- 当前实验是 confirmatory、production-valid 或 ICML-ready；
- p=1.0 证明严格等价或未来研究不可能有效。

## 建议后续门槛

1. 修复 cascade provenance，保持 direct fallback 与 local proof 的 decision、usage、latency、unsupported 归属可追踪；已完成。
2. 对分歧 references 进行独立、合格裁决并记录 annotation reliability，不以同一 oracle 代替独立真值。
3. 在主结果旁报告唯一增益和 10/15 false compliance 都来自分歧区域的敏感性。
4. 建立可行的 public coverage-matched comparator 或预注册 risk–coverage 分析。
5. 在新 development split 中先提高并独立测量 local-proof coverage 与 NVO 行为，再考虑优效假设。
6. 冻结新的 protocol、sample、implementation、endpoints 和基于 paired instance-cluster discordance 的 power analysis，不以单个争议增益估计效应。
7. 完成成本/attempt 账和独立实现 replay。

若目标是 ICML 主会 efficacy/safety claim，后续还需要 held-out data、多 seeds/repeats、可行 coverage-matched baselines、可信参考标注和至少第二模型评估；更广泛的生产或通用方法主张还需要自然外部验证。
