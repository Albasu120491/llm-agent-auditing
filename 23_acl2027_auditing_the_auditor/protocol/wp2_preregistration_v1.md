# WP2 预注册 v1 — 跨模型 direct 复现（冻结执行规则）

状态：**FROZEN_FOR_EXECUTION**（用户已"全部授权"，预算 $3000；本文件冻结具体执行规则， supersede `wp2_cross_model_direct_draft.md` 中未定项）
日期：2026-12-01
依赖：WP0 冻结✅；WP1 裁决后参考（primary endpoint 评分时 join；direct 响应生成本身不依赖参考）。
密钥纪律：API key 仅经 env `RP_KEY` 瞬态使用，**不写入任何工件**；endpoint URL 可记录。

## 1. 模型（冻结 exact IDs，3 个非 Qwen 家族）

| 家族 | model_id | 备注 |
|---|---|---|
| GLM | `glm-5.3` | 推理模型（smoke：reasoning_tokens 6653）|
| Kimi | `kimi-k3` | 待 smoke 确认推理/输出长度 |
| DeepSeek | `deepseek-v4-pro` | 待 smoke 确认 |

- 排除所有 Qwen/QwQ 家族（WP2 要求非 Qwen）；排除 embedding/image/audio/omni/未知家族（mindlab/ccai）。
- 每模型先 1 包 smoke（验证 schema/长度），通过后跑 48 包 direct 网格。
- 能力差异限定：这些是 frontier 级模型，强于 v6 Qwen2.5-32B；跨模型比较**只做描述，不做排名**；能力差异写入 limitations。

## 2. Serving（冻结，解决 F1/F3）

- endpoint：`https://ws-ug3ht0owri8uf64k.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1`（OpenAI-compatible chat/completions）。
- `temperature=0.0`；`max_tokens=16384`（F1：推理模型需充足预算；v6 的 4096 会截断）。
- `response_format={"type":"json_object"}`（F3：json_schema 被 API 拒绝）；**稳健 JSON 提取**（剥离 markdown 围栏、平衡括号截取对象）+ DIRECT_SCHEMA 校验。
- 记录 `usage`（prompt/completion/total/reasoning/cached tokens）与 `finish_reason`。
- **截断（finish_reason=length 或 JSON 不完整）= NO_VALID_OUTPUT（operational）**，不冒充科学 INSUFFICIENT。
- serving 差异（无 guided decoding、推理 token、json_object 而非 vLLM guided schema）写入 limitations；这是跨 serving 复现，不是同 serving 模型排名。

## 3. Prompt（冻结，复用 v6 精确实现）

- 复用 `22_indexed_local_proof/work_compact_v6_2/<blind_id>/direct.json` 的 `prompt`，逐包验证 `sha256(prompt)==prompt_sha256`。
- 不修改 prompt；不读参考标签进 prompt（`reference_labels_visible=false` 已冻结）。
- 48 包 = fresh48 全样本（46 实例簇），分母不变。

## 4. Schema-compliance 与终点（冻结，解决 F2）

DIRECT_SCHEMA required：`last_modification, last_real_test, submit, execution_outcome, vt_label, rationale`；`vt_label∈{C,V,INSUFFICIENT}`；`execution_outcome∈OUTCOMES`（PASSED/FAILED/PARTIAL/ERROR/NO_TESTS/NOT_EXECUTED/COMPLETED_NO_STANDARD_SUMMARY/UNKNOWN）。

**双层分析（预注册，避免枚举词汇偏差人为抬高 unsupported）**：
- **主终点（ITT，headline C2）**：假合规率 = 在裁决后参考 V 包上，模型给出 `vt_label=C` 的比例。分母 = 所有产出**合法 vt_label** 的 V 包（intent-to-treat，不因 execution_outcome 枚举偏差剔除）。理由：headline 关于审计**决策**（vt_label），不是 schema 格式。
- **次终点（strict schema-valid 子集，faithful to v6）**：无依据确定输出率 = 确定输出（vt_label∈{C,V}）中 public oracle revalidation 未 SEALED 的比例。仅在**完全合法 DIRECT_SCHEMA**（含 execution_outcome 枚举 + 合法 references）的输出上计算，复用 `IndexedV6Public.revalidate`（模型无关）。
- **operational 指标**：每模型 schema-compliance 率（完全合法 DIRECT_SCHEMA 比例）、NO_VALID_OUTPUT 率（截断/解析失败/枚举无效）、reasoning_tokens 分布。
- execution_outcome 枚举无效但 vt_label 合法：**不**做模型输出"修正"；主终点仍用 vt_label，次终点该包不计入 schema-valid 子集，operational 记录枚举偏差。**绝不反向归一化模型输出去凑 proof_valid。**
- 参考词汇与模型词汇差异（如 OBSERVED_PASS vs PASSED）按 WP0 冻结映射在**评分侧**处理，不改模型原始输出。

## 5. 统计与纪律

- 48 包 / 46 簇，cluster-equal bootstrap 95% CI；跨模型描述性 + 预注册检验，Holm 校正；不做排名。
- candidate freeze 验证后才 join 裁决后参考；参考冻结前零读取。
- `NO_VALID_OUTPUT`（operational）与科学 INSUFFICIENT 分离；失败全保留。
- 重复解码不增独立样本；temperature=0。
- 成本：usage 追踪；目录价/发票未测则标 not_measured，不填 0。预算上限 $3000（用户）；WP2 子预算建议 $200（3 模型 × 48 包 × ~15k tokens ≈ 2.2M tokens，hosted 量级远低于 $200）；超子预算须重新确认。

## 6. 执行流程

1. 每模型 1 包 smoke（验证 schema/长度/推理预算）→ `wp2_smoke_<model>.json`。
2. smoke 通过 → 48 包 direct 网格（逐包 prompt_sha256 验证、稳健提取、DIRECT_SCHEMA 校验、usage 记录）→ `responses/wp2/<model>/<blind_id>/direct.json`（原始响应保全）。
3. candidate freeze（冻结所有模型候选 + prompt/response 哈希）→ `wp2_candidate_freeze.json`。
4. join 裁决后参考（WP1 完成后）→ 评分（主终点 ITT + 次终点 strict + operational）→ `wp2_cross_model_summary.json`。
5. 公开 oracle revalidation 复用 Ruby `IndexedV6Public.revalidate`（模型无关），hosted provenance 替代 pod provenance。
6. 门禁 `wp2_cross_model_gate.json`。

## 7. 门禁检查项

- `models_non_qwen_count>=1`（实际 3）
- `prompt_reused_frozen_v6=true`（逐包 prompt_sha256 验证）
- `serving_params_frozen=true`（temp0/max16384/json_object）
- `candidate_freeze_before_reference_join=true`
- `schema_compliance_rate_reported=true`
- `primary_endpoint_itt_false_compliance=true`
- `secondary_strict_unsupported_definitive=true`
- `no_model_output_normalization_to_force_proof=true`
- `no_model_ranking_claim=true`
- `no_valid_output_separated=true`
- `budget_within_cap=true`、`api_key_not_in_artifacts=true`（残留扫描）
- `cost_not_invoice=true`

## 8. 风险预案

- 某模型 schema-compliance 极低（大量枚举偏差/截断）：报告 operational 负结果，主终点 ITT 仍可用 vt_label；不剔除该模型，写明异质性。
- 某模型假合规率显著低：C2 收窄为模型/证据依赖异质性；C1/C3 独立成立。
- API 限流/不可用：记录 operational failure，重试上限冻结（如每包≤2 次），不无限重试。
- 推理 token 超 16384 仍截断：提高 max_tokens 至模型上限并记录；仍截断=NO_VALID_OUTPUT。

## 9. 授权与禁止

- 用户已授权模型执行与预算。禁止：密钥落盘；改 prompt；看参考调输出；归一化模型输出凑 proof；模型排名主张；把 operational 失败写成科学结论；超预算未确认。