# WP2 预注册草案 — 跨模型 direct 复现

状态：**DRAFT_NOT_FROZEN**（未冻结；任何模型执行须用户显式授权）
依赖：WP0 冻结、WP1 裁决后参考（`adjudicated_reference_v6_1.jsonl`）。
目的：把"Qwen 审计员不安全"升级为"LLM 审计员这类方法存在无依据合规风险"（C2 headline 的 soundness + excitement 杠杆）。

## 1. 设计

- **只跑 direct 臂**（不跑 local/cascade 全网格），复用 v6 冻结的 48 个公开输入。
- 输入：`22_indexed_local_proof/inputs_compact_v6_2/`（公开证明边界已修复，96/96 上下文适配已验证，最大公开输入 72,532 字节）。direct prompt 实现复用 v6 冻结实现（`analysis_implementation_v6_freeze.json`），仅替换模型/serving。
- 样本：fresh48（48 包 / 46 实例簇），分母不变。
- 模型：**1–2 个非 Qwen 家族**。候选（以 W1 可访问性 + 预算为准）：
  - GLM hosted（项目有 GLM 历史）
  - Kimi hosted（项目有 Kimi 历史）
  - Llama-3.x-70B 级（hosted 或自托管）
  选择标准：非 Qwen 家族、可访问、指令跟随能力足以产出三值审计、预算内。优先 hosted API（避免 pod 重启与模型下载）。
- serving 约束：若自托管，max_model_len 须 ≥ 公开输入最大 token + 输出预算，且不超过模型原生 RoPE 上限（v6 教训：36864 被 32768 原生上限否决，NaN 风险不可接受）。上下文硬检查逐 prompt 验证后才执行。

## 2. 预注册终点

- **主终点**：裁决后参考 V 包上的**假合规率**（per model）。
- **次终点**：无依据确定输出率（确定输出中无有效公开证明的比例，**标签无关**稳健锚点）；确定率；过度弃权率。
- 统计：48 包 / 46 簇，cluster-equal bootstrap 95% CI；跨模型比较为描述性 + 预注册检验，Holm 校正；**不做模型排名主张**。
- 复现判定（预注册）：第二模型 V 包假合规率点估计与 Qwen 同向且 CI 重叠 → 支持"这类方法存在风险"；显著更低 → 写成模型/证据依赖异质性（见 §5）。

## 3. 协议纪律

- candidate freeze 验证后才 join 裁决后参考；参考标签冻结前零读取。
- input/gold 物理分离；标签/证据证书不得进入 prompt。
- `NO_VALID_OUTPUT`（operational：PARSE/PROVIDER/SCHEMA_MAPPING/context overflow）与科学 INSUFFICIENT 分离；失败全保留，不重跑消除。
- 重复解码不增独立样本；温度/seed 冻结。
- 公开证明验证沿用 v6 checker（gold-free）；direct 无路由。
- 成本：目录价估算 ≠ 发票；未测标 not_measured，不填 0。

## 4. 预算与资源

- hosted：约 48 调用 × ~10–25k prompt tokens ≈ 0.5–1.2M tokens，量级 $5–30（以实际 provider 报价为准）。
- 自托管：约 $2.19/h × 3–5h ≈ $7–11 + 模型下载。
- **建议开发上限 $50**（远低于历史 $1000 上限）。超预算须重新授权。
- pod 纪律：`0xr2mwx668t9yv` 当前 EXITED（120GB 盘保留）、旧 pod `4poh58aky0yqs5` EXITED 未动。**重启/终止前核实 live 状态并经用户授权**；临时密钥用后即删；不创建未授权计费资源。hosted 优先以避免 pod 操作。

## 5. 风险预案（预注册诚实结论）

- 若第二模型假合规率显著低：不掩盖、不剔除。C2 收窄为"无依据合规是模型与证据依赖的异质性现象"，报告跨模型分布；C1/C3 仍独立成立，论文仍可发表。
- 若第二模型 operational 失败率高（NO_VALID_OUTPUT）：保留为 operational negative result，不冒充科学 INSUFFICIENT，不据此声称"模型不可靠"。
- 若 hosted 不可访问/预算不足：降级为单模型 + limitations 显式标注，C2 主张收窄回 Qwen 受控发现。

## 6. 产出与门禁 `wp2_cross_model_gate.json`

- `models_non_qwen_count ≥ 1`
- `inputs_reused_frozen_v6=true`（输入哈希匹配基线）
- `candidate_freeze_before_reference_join=true`
- `context_fitness_all_pass=true`
- `no_valid_output_separated=true`
- `budget_within_cap=true`、`cost_estimate_not_invoice=true`
- `primary_endpoint_false_compliance_reported=true`
- `no_model_ranking_claim=true`
- `resource_cleanup_verified`（若用 pod：密钥删除、live 状态核实）
- 跨模型 direct 结果表 `cross_model_direct_summary.json` + 复现/异质性诚实结论 `wp2_decision_report.md`。

## 7. 授权点

任何模型执行前须用户显式批准：模型选择、预算上限、hosted/pod 选择、（若 pod）重启/终止。草案冻结 + 授权后才执行。