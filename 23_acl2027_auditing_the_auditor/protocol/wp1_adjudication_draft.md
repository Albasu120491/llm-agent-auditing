# WP1 预注册草案 — 29 分歧独立裁决（adjudicated reference v6.1）

状态：**DRAFT_NOT_FROZEN**（未冻结；参考裁决执行须用户显式授权）
模型调用：0（可执行复核 + 人类裁决，不调用模型）。
依赖：WP0 冻结（词汇映射、规则哈希、只读基线）。
复用机器：`18_semantic_adjudication/`（独立可执行裁决），不重发明。

## 1. 目标与盲态

把模型辅助参考升级为**可辩护参考**（adjudicated reference v6.1），供 C2/C4 重算。
**盲态硬约束**：裁决者不得读取任何 v6 模型输出、`scored_rows_v6_*`、`responses/`、candidate freeze 之后的评分、cascade 路由结果。裁决输入仅限：
- 轨迹（`review_manifest.json` 的 `trajectory_path` + SHA256）
- patch（**仅用于 file role**，`patch_used_only_for_file_role=true`）
- 参考记录（`fresh48_sample.json` 对应包）
- 独立复核记录（`independent_native_review/shard_*.json`）
- WP0 词汇映射

每条裁决记录须含 `model_outputs_read=false`、`reference_labels_read`（仅读参考本身，不读模型评分）、`semantic_adjudicator_read` 盲态字段，沿用 round-18 schema。

## 2. 范围界定

1. 取 `native_review_agreement_v6_*.json` 的 29 个 `disputed_package_ids`。
2. 按 WP0 `outcome_vocab_mapping_v1.json` 归一化 outcome 词汇，重算分歧集合：
   - 仅 outcome 命名差异（EQUIVALENT）的包，若 label/step 均一致 → 移出语义分歧集合（记录为 VOCAB_RECONCILED，不改标签）。
   - 剩余语义分歧（label 6 / step 10 / 语义 outcome 8 的并集，以实际为准）进入逐 role 裁决。
3. 分歧 role 类型：`label`、`last_modification`、`last_real_test`、`terminal`、`execution_outcome`。同一包多 role 分歧按 unique package 计，不按 role 计独立样本（沿用 round-18：12 unique / 14 roles 教训）。

## 3. 可执行复核（优先，无模型调用）

对每个分歧 role 做独立可执行复核，检查项沿用 round-18：
- 原生 tool/result pairing、SHA256 一致性
- 无副作用 `bash -n`（不执行轨迹命令）
- source / protected-test 角色判定
- agent-created test provenance（区分自有 fixture 与预存 gold tests；无 create 证据的预存测试修改仍为 U）
- decisive interval、elision completion
- no-op build 排除（sphinx-build / runtests.py / django-admin test 等）
- terminal 边界、独立原生审查

禁止：执行轨迹命令、访问外部 URL、安装依赖、调用模型。

结论类型（沿用 round-18）：
- `SUPPORT_A`（支持参考）
- `SUPPORT_B`（支持独立复核）
- `SUPPORT_NEW_REFERENCE`（两者皆误，给出新参考 + 可执行证据）
- `VALIDATED_INSUFFICIENT`（确认证据不足，last_real_test 为 justified null）

每条附可执行证据、理由、盲态字段。

## 4. 人类裁决（残差）

可执行复核不能定论的 role → 人类裁决（与 WP3 共享合格标注者池，但任务分离、互不可见）。
- 人类裁决者盲于模型输出与彼此裁决。
- 给出三值/步骤判定 + 理由 + 置信度；分歧由第三名裁决者或预注册规则定论。
- 人类裁决记录 `human_adjudication=true`、标注者 ID（匿名化）、盲态验证。

## 5. 产出

- `adjudicated_reference_v6_1.jsonl`：48 包最终参考（含未分歧包的原始参考），每包附裁决来源（UNCHANGED / VOCAB_RECONCILED / SUPPORT_A/B / NEW_REFERENCE / VALIDATED_INSUFFICIENT / HUMAN）。
- `wp1_adjudication_gate.json`：
  - `semantic_role_coverage=1.0`（所有语义分歧 role 有可执行或人类结论）
  - `remaining_semantic_errors=0`
  - `blindness_verified=true`（无模型输出读取）
  - `original_metrics_preserved=true`
  - `human_adjudication_count`、`vocab_reconciled_count`
  - `denominator_48_unchanged=true`
  - `model_calls=0`
- 裁决报告 `wp1_decision_report.md`：逐包结论 + 证据 + 翻转清单（特别标注 V→C / C→V / →U 翻转）。

## 6. 裁决后重算 v6（无新模型调用）

- 复用冻结 candidate（`candidate_freeze_v6_*.json`，sha 13489399…），用裁决后参考重跑评分。
- **分母 48 不变**；同时报告原参考与裁决后参考两套结果（敏感性）。
- 重算 headline：假合规率（V 包）、无依据确定输出率（证明缺失，标签无关）、cascade−direct（仍 exploratory）。
- **纪律**：headline 服从裁决后证据，翻转方向都接受；绝不反向调参考凑数字。裁决后 v6 仍 exploratory，superiority 仍需新鲜确认批次（WP5，当前不做）。
- 产出 `rescored_v6_adjudicated_summary.json` + 双参考对比表。

## 7. 授权与禁止

- 授权点：参考裁决执行 + 裁决后重算须用户显式批准（草案冻结后）。
- 禁止：看模型输出调参考；修改未分歧包参考去凑效应；重跑旧 final；把裁决后 exploratory 写成确认性；把模型辅助/人类裁决混称为 human gold（人类裁决子集可称 human-adjudicated，整体仍非生产 gold）。