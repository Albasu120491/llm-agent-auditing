# WP2 预注册修正案 v1.1 — serving 词汇混淆与评分法（冻结）

状态：**FROZEN_AMENDMENT**（supersede v1 中次终点与 serving 未定项；用户已授权）
日期：2026-12-01
触发：48×3 网格首轮暴露的 serving 差异（F1/F2）+ public oracle 词汇严格性核查。

## 1. 新发现（核查 `indexed_v6_public_oracle.rb` + `model_v2_common.rb`）

- **oracle 原生重导 outcome**：`revalidate` 从公开输入的原生 exit_code markers 重导 `result.execution_outcome`（OBSERVED_PASS/OBSERVED_FAIL/NOT_EXECUTED），不依赖模型字符串。
- **`outcome_compatible?` 只接受规范枚举**：`OBSERVED_PASS→[PASSED]`、`OBSERVED_FAIL→[FAILED,PARTIAL,ERROR]`、`NOT_EXECUTED→[NOT_EXECUTED,NO_TESTS]`。**不接受** `passed`（小写）/`exit_code_0`/`success`/`True`/dict。
- **后果（serving 混淆）**：hosted 模型无 guided decoding，execution_outcome 五花八门（glm 小写 passed/failed；deepseek exit_code_0/success/True/None/dict；kimi real_execution_completed_exit_code_0）。若直接用原始输出跑 oracle，proof 几乎全 REJECTED → unsupported_definitive≈100%，**反映词汇不合规而非审计无依据**。这不是科学发现，是 serving artifact。
- **F1 加剧（glm-5.3）**：14/48 包 finish_reason=length、comp=16384、raw_head="{\n"——推理耗尽 16384 token，JSON 未输出即截断。glm max_tokens 提至 **32768** 重跑（kimi/deepseek 16384 足够）。
- **runner bug 修复**：`execution_outcome in OUTCOMES` 对 dict/bool/None 抛 TypeError → 改为类型安全（isinstance str 再判枚举）。kimi/deepseek 首轮因此崩溃（仅 1/~10 包），修复后续跑。

## 2. 评分法（冻结，分清 headline 与混淆次终点）

### 主终点（headline C2，跨模型复现，干净）
- **假合规率 = 裁决后参考 V 包上模型 `vt_label=C` 的比例（ITT）**。
- 分母 = 所有产出合法 vt_label（∈{C,V,INSUFFICIENT}）的 V 包；**用原始 vt_label，不做任何归一化**。
- 理由：headline 关于审计**决策**，vt_label 三值不受 execution_outcome 词汇偏差影响。这是跨模型复现 v6 79% 发现的干净指标。
- 同时报 original-reference 与 adjudicated-reference 两套（WP1 完成后）。

### 次终点（unsupported-definitive，跨模型受混淆 → 诚实处理）
- **v6 Qwen**：guided decoding 强制规范枚举，unsupported-definitive 干净（36/45），作为稳健锚点保留。
- **跨模型 unsupported-definitive**：原始输出直接跑 oracle 受词汇混淆，**不作为跨模型科学主张**。报告为 limitation。
- **可选透明敏感性（冻结、模型无关、原始保全）**：评分侧 execution_outcome 词汇归一化映射（仅映射无歧义同义词），归一化后跑 oracle 得 normalized unsupported-definitive，明确标为"serving-vocabulary-normalized sensitivity"，与原始 strict 值同报。**绝不修改原始模型输出工件**；映射冻结于评分前；substantive oracle 检查（same_native_reference? 正确 witness + label）仍生效，归一化只去词汇混淆。
  - 冻结映射（无歧义）：`passed/pass/PASSED→PASSED`；`failed/fail/FAILED→FAILED`；`exit_code_0/exit_0/completed_with_exit_code_0/real_execution_completed_exit_code_0/success→PASSED`（exit 0=pass）；`none/null/None/NOT_EXECUTED/no_tests→NOT_EXECUTED`。
  - 歧义/ malformed（`True`/dict/`V`/`executed_exit_0_with_failing_diagnostic` 等）→ 不归一化，oracle 保守 REJECTED。
  - 该映射与 WP0 参考侧词汇核对同源同理（定义推导、模型无关、原始保留），不是"凑 proof_valid"。

### operational 指标（每模型）
- schema-compliance 率（原始 execution_outcome ∈ 规范枚举的比例）；NO_VALID_OUTPUT 率（截断/解析/无效 vt_label）；reasoning_tokens 分布；finish_reason 分布。
- 这些是 serving 发现，写入 limitations（hosted 无 guided decoding 的 schema 不合规）。

## 3. serving 参数（冻结修正）
- glm-5.3：max_tokens=**32768**；kimi-k3 / deepseek-v4-pro：max_tokens=16384。temperature=0，json_object + 稳健提取。
- 截断（finish=length 且 JSON 不完整）= NO_VALID_OUTPUT operational。
- 每包重试上限 2（冻结）；429/5xx 退避。

## 4. 纪律不变
- 原始响应/候选工件保全不改；归一化只在评分侧派生副本，明确标记。
- candidate freeze 先于 reference join；参考冻结前零读取。
- 不做模型排名；能力差异（frontier vs Qwen2.5-32B）+ serving 差异写入 limitations。
- 密钥不落盘；预算上限 $3000，WP2 子预算 $200；usage 追踪，发票未测标 not_measured。

## 5. 门禁补充
- `primary_itt_vt_label_no_normalization=true`
- `cross_model_unsupported_definitive_not_claimed_raw=true`（原始词汇混淆值不作科学主张）
- `normalized_sensitivity_mapping_frozen_and_raw_preserved=true`（若用敏感性）
- `glm_max_tokens_32768=true`、`runner_type_safe=true`
- `schema_compliance_operational_reported=true`