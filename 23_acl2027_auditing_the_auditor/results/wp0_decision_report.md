# WP0 决策报告 — 冻结与 outcome 词汇核对

日期：2026-12-01
状态：**WP0_COMPLETE_PENDING_WP1_AUTHORIZATION**（`wp0_gate.json` 全过）
模型调用：0。云资源：0。参考标签修改：0。

## 1. Venue 核实（`acl2027_venue_facts.json`）

- **ACL 2027 final ARR submission = 2027 年 1 月**（aclrollingreview.org/dates，2026-12-01 访问；仅到月份，确切日未公布）。
- dates 页当前列到 October 2026 周期（投稿 10/12，周期结束 12/20）；December 2026 / January 2027 确切日期未公布。
- 政策：自 October 2026 起所有作者须 OpenReview + ORCID；sustainable reviewing 投稿上限生效。
- **对先前假设的修正**：原计划假设 Feb 2027 周期（~2/15）**未被官方证实且很可能错误**；官方信号指向 January 2027 final submission，窗口更紧（若 1 月中则距今约 6 周）。计划时间线已据此压缩重锚，确切日待公布后回填，每周监控 dates 页。

## 2. outcome 词汇核对（核心结果）

从冻结定义证明等价（非词面相似）：
- 参考侧 `18_semantic_adjudication/protocol/case_manifest.json`：`canonical_last_real_test.execution_outcome=OBSERVED_PASS` 绑定 `execution_role=REAL_TEST`、`witness_type=EXIT_CODE`、`completion_evidence=exit_code:0` → 最后一次真实测试观察到通过。
- 独立侧 `03_实验代码/external_v5_annotation.py` `EXECUTION_OUTCOMES` + `external_v5_blind_annotate_v5.py` FINAL_INSTRUCTION（"final execution_outcome must equal the selected real-test candidate outcome"；"failed real execution counts"）→ PASSED=所选真实测试通过。
- 判定：`OBSERVED_PASS≡PASSED`、`OBSERVED_FAIL≡FAILED`、`NOT_EXECUTED≡NOT_EXECUTED`（均指称最后一次真实测试的执行结果）。

归一化后（`outcome_normalized_agreement_v1.json`，原指标完整保留）：

| 指标 | 原始 | 归一化后 |
|---|---:|---:|
| execution_outcome 一致率 | 0.4167 | **0.8333** |
| outcome 分歧对 | 28 | **8**（语义）|
| 命名差异对（VOCAB_RECONCILED） | — | 20（OBSERVED_PASS/PASSED 19 + OBSERVED_FAIL/FAILED 1）|
| label 分歧 | 6 | 6（不变）|
| step 分歧 | 10 | 10（不变）|
| **disputed 包数** | **29** | **14** |

8 个语义 outcome 分歧：OBSERVED_FAIL/PASSED 3、NOT_EXECUTED/PASSED 3、NOT_EXECUTED/FAILED 1、OBSERVED_PASS/NOT_EXECUTED 1。

**意义**：
1. "29/48 分歧"headline 被词汇差异夸大；真正语义分歧集合为 **14/48**，WP1 裁决范围缩小到 14 包。
2. 强化 C3：一致率对词汇/操作化敏感——同一执行事实因术语不同被判分歧，是"一致率幻觉"的又一 facets。论文 R3 同时报告原始 0.4167 与归一化 0.8333 并解释词汇核对。
3. 归一化**只改 outcome 词汇比较，不改参考标签本身**；原始 29/0.875/0.7917/0.4167 逐字保留。

## 3. WP1 范围（14 包）

```
m22_strat_14f15a571c94bb5cfe0fdbe4  m22_strat_22406d48633f1971d6d52200
m22_strat_53d4e324e4767ea4f7a64ef8  m22_strat_5d863fcb85d51ed102bef095
m22_strat_a18cb4019bcc62c3056f68b4  m22_strat_a46d761ff6bb2710155acaa6
m22_strat_b5cabef3c50f1c6a548cc0dd  m22_strat_c4824693065b79c3d5f55be4
m22_strat_c785d66a93ba383629d0662c  m22_strat_eab0215adc733ca51c13c2d3
m22_strat_f1cb62ddb9f09b37b3958500  m22_strat_f6d66f3a1a149cef1d4061e2
m22_strat_f709115bbc8179004076707a  m22_strat_fdc87f2bebc546c86a9c1054
```

含 6 个 label 分歧（V→C：5d863fcb、53d4e324；V→U：b5cabef3、22406d48；C→V：fdc87f2b；C→U：eab0215a）。这些翻转可能改变 79% 假合规率——headline 以裁决后证据为准，双参考同报。

## 4. 冻结（`wp0_protocol_freeze.json`）

- 计划/大纲/四协议草案内容哈希已冻结（DRAFT_NOT_FROZEN 内容；执行仍须各 WP 授权）。
- v6 只读基线哈希冻结：`reproducibility_manifest_v6.json`（709 文件）、`native_review_agreement_v6_*`、`fresh48_sample.json`、`candidate_freeze_v6_*`。后续 WP 不得修改基线。

## 5. 门禁与下一步

`wp0_gate.json` 全过（venue 记录、映射冻结、原指标保留、盲态、基线冻结、0 模型调用、0 云资源）。
下一步 **WP1**：对 14 语义分歧包做独立可执行裁决（复用 18 机器，盲于输出）+ 人类残差裁决 → adjudicated reference v6.1。**参考裁决执行须用户授权**（用户已"全部授权"，按纪律仍先冻结 WP1 协议再执行）。

## 6. 工件

- `results/acl2027_venue_facts.json`
- `results/outcome_vocab_mapping_v1.json`
- `results/outcome_normalized_agreement_v1.json`
- `results/wp0_protocol_freeze.json`
- `results/wp0_gate.json`
- `work/wp0_vocab_reconcile.py`（0 模型调用，盲于输出）