# P0-A 预注册 v1 — Qwen2.5 能力阶梯 + serving 对照（冻结）

状态：**FROZEN_FOR_EXECUTION**（用户"开工"授权；预算 $3000 内，P0-A 子上限 $100）
日期：2026-12-05
目的：把 C2"能力依赖"从 4 点跨家族散点升级为**同家族同代同 serving 的受控剂量响应**，并分离 serving（guided decoding）混淆。

## 1. 设计

### 阶梯（自托管，serving 与 v6 基线一致）
| 模型 | HF id | 参数 | serving |
|---|---|---|---|
| 7B | Qwen/Qwen2.5-7B-Instruct | 7.6B | vLLM 0.32.0 guided, max_len 32768, BF16, gpu_mem 0.92, A100-80GB |
| 14B | Qwen/Qwen2.5-14B-Instruct | 14.7B | 同上 |
| 32B | Qwen/Qwen2.5-32B-Instruct | 32.5B | 同上（v6 基线 revision `5ede1c97…`；重跑作复现校验）|
| 72B（条件扩展） | Qwen/Qwen2.5-72B-Instruct | 72.7B | 需 2×A100-80GB（BF16 ~145GB）；预算/时间允许则建 2-GPU pod，否则 3 点阶梯 + frontier 跨家族数据 |

- **同家族同代**：消除 WP2 的家族/代际混淆；纯尺寸缩放。
- **serving 一致**：guided decoding（response_format=DIRECT_SCHEMA），与 v6 79% 基线同 serving → 阶梯内能力是唯一变量。
- 模型 revision 冻结（记录 HF snapshot SHA）；max_position_embeddings 核实（7B/14B/32B 均 32768 原生）；逐 prompt 上下文适配检查。

### serving 对照（分离 guided decoding 混淆）
- Qwen2.5-32B **non-guided**（json_object/plain + 稳健提取，同 WP2 hosted 法）在同 pod 跑 48 包。
- 对比 v6 guided 32B（79%）vs non-guided 32B → 量化 guided decoding 对假合规/schema-compliance 的影响。
- 若 non-guided 32B 假合规率 ≈ guided → serving 混淆小，WP2 frontier 低率主要归因能力；若显著不同 → serving 是重要混淆，C2 须限定。

## 2. Prompt / 样本 / 参考
- 复用冻结 v6 work prompts（`work_compact_v6_2/*/direct.json`），逐包 prompt_sha256 验证。
- 48 包 / 46 簇，分母不变。
- 参考 = original = adjudicated provisional（相同；4 残差待专家，sensitivity）。

## 3. 终点与统计
- **主终点**：ITT 假合规率（raw vt_label=C on reference-V），per model。
- **剂量响应**：假合规率 vs log(params)；单调趋势 permutation test（预注册）；cluster bootstrap 95% CI（46 簇）。
- **次终点**：确定率、过度弃权、schema-compliance（guided 应≈100%）、NO_VALID_OUTPUT 率。
- 描述性能力关联，**不做模型排名主张**；能力混淆受控（同家族）但尺寸≠能力的全部，限定写明。

## 4. 资源与预算
- 现有 pod `0xr2mwx668t9yv`（RUNNING，$2.19/h，120GB 盘含 32B）。
- **磁盘管理**：顺序 download→run→delete（7B ~15GB、14B ~28GB），保留 32B；峰值 ≤90GB+overhead。
- 时间估算：7B/14B 下载各 ~10–15min + 48 调用各 ~20–40min；32B 重跑 ~30min；serving 对照 ~30min。总 pod ~3–4h ≈ $7–9。
- 72B 2-GPU pod（若做）~$4.38/h × ~3h ≈ $13 + 下载。
- **P0-A 子上限 $100**；超须重新确认。实际发票未测标 not_measured。
- 完成后 pod stop（盘保留）或 terminate 由用户定；临时密钥用后即删，零工件泄漏。

## 5. 纪律
- candidate freeze 先于 reference join；参考冻结前零读取。
- NO_VALID_OUTPUT（operational）与 INSUFFICIENT 分离；失败全保留。
- 温度 0；重复解码不增独立样本。
- 不改 prompt/参考；不重跑旧 final（32B 重跑是 P0-A 新批次，非调参）。
- 密钥瞬态，不落盘。

## 6. 门禁 `p0a_gate.json`
- ladder_models_completed ≥3（7B/14B/32B）
- serving_match_v6=true（guided, max_len 32768, BF16）
- prompt_reused_frozen_v6=true
- context_fitness_all_pass=true
- serving_control_completed=true（32B non-guided）
- dose_response_analysis=true（趋势检验 + CI）
- candidate_freeze_before_reference_join=true
- budget_within_cap=true、api_key_not_in_artifacts=true
- no_model_ranking_claim=true

## 7. 预期与诚实限定
- 若假合规率随尺寸单调下降 → C2 升级为"审计风险的能力缩放规律"（Frame A headline）。
- 若非单调 → 诚实报告非单调，C2 保持"能力依赖但非简单缩放"；不强行拟合。
- 尺寸是能力代理，非能力本身；同家族控制家族混淆，但训练数据/能力维度仍有残留混淆，写明。
- 72B 缺席则阶梯 3 点 + frontier 跨家族佐证；不声称完整缩放律。