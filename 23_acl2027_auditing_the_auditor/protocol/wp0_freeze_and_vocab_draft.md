# WP0 预注册草案 — 冻结与 outcome 词汇核对

状态：**DRAFT_NOT_FROZEN**（未冻结、未授权执行）
模型调用：0。参考标签修改：0（本 WP 只产出映射与冻结，不改任何标签）。
依赖：无。产出供 WP1/WP2/WP3 冻结引用。

## 1. Venue 事实核实

- 核实 ACL 2027 / ARR 官方 call：合格 ARR 周期、截稿日、commitment 截止、track 列表、页数限制、artifact 政策、匿名期政策。
- 产出 `acl2027_venue_facts.json`：每条事实附来源 URL + 访问日期（2026-12-01 起）。
- 回填 `研究计划.md` §5 时间线的假设截稿日（~2027-02-15）。若合格周期不同，整体平移。

## 2. outcome 词汇核对（核心）

背景：v6 `native_review_agreement_v6_*.json` 的 28 个 execution_outcome 分歧，初步核对 pair 分布：

| reference 词汇 | independent 词汇 | 对数 | 初判 |
|---|---|---:|---|
| OBSERVED_PASS | PASSED | 19 | 疑似命名差异 |
| OBSERVED_FAIL | FAILED | 1 | 疑似命名差异 |
| OBSERVED_FAIL | PASSED | 3 | 语义分歧 |
| NOT_EXECUTED | PASSED | 3 | 语义分歧 |
| NOT_EXECUTED | FAILED | 1 | 语义分歧 |
| OBSERVED_PASS | NOT_EXECUTED | 1 | 语义分歧 |

步骤（**盲于任何模型输出**）：
1. 定位两套词汇的冻结定义：
   - reference 侧：`17_canonical_reference` 规范 schema、`22_indexed_local_proof/protocol/fresh48_sample.json` 的 `execution_outcome` 字段定义。
   - independent 侧：`22_indexed_local_proof/independent_native_review/` 复核 schema 的 `execution_outcome` 取值定义。
2. 逐 pair 判定语义等价：仅当两侧定义可证明指称同一执行事实时判等价；定义缺失/歧义/不等价 → 判语义分歧，进入 WP1。
3. 产出 `outcome_vocab_mapping_v1.json`：每个映射附两侧定义引文 + 等价论证 + 判定（EQUIVALENT / SEMANTIC_DISPUTE）。**不得凭词面相似判等价。**
4. 归一化后重算分歧集合与一致率，产出 `outcome_normalized_agreement_v1.json`：
   - 原始指标（label 0.875 / joint-step 0.7917 / outcome 0.4167 / disputed 29）**保留不改写**。
   - 归一化后指标另行报告；预计语义分歧显著少于 29（以实际为准）。
5. 归一化只用于 WP1 裁决范围界定与论文 R3 报告，**不修改 fresh48 参考标签本身**。

## 3. 协议与基线冻结

- 冻结 WP1/WP2/WP3 草案哈希 → `wp0_protocol_freeze.json`。
- 冻结 v6 只读基线清单（`reproducibility_manifest_v6.json`，709 文件）哈希；任何后续 WP 不得修改基线工件。
- 冻结裁决规则、标注指南、复现协议的版本标识。

## 4. 门禁 `wp0_gate.json`

检查项（全 true 才进入 WP1）：
- `venue_facts_verified`
- `outcome_vocab_mapping_frozen`（每 pair 有定义引文与判定）
- `original_metrics_preserved`（原指标未改写）
- `normalization_blind_to_model_outputs`（未读取 scored_rows/responses/candidate 评分）
- `protocol_drafts_hash_frozen`
- `v6_baseline_manifest_hash_frozen`
- `reference_labels_unchanged=true`
- `model_calls=0`

## 5. 禁止事项

- 不修改任何参考标签。
- 不读取 v6 模型输出/评分来推导词汇映射。
- 不凭词面相似判等价。
- 不执行模型调用、不创建云资源。