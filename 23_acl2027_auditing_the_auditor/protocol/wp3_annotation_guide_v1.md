# WP3 标注指南 v1（专家单标模式，冻结）

状态：**FROZEN_GUIDE**（用户选定"专家单标 + 可执行裁决"降级模式）
日期：2026-12-01
适用：专家单标注者对残差包 + 验证子集做独立标注，提供 C3 的人类 grounding（有限）。
模型调用：0（标注者人工）。盲态：盲于 v6 模型输出、盲于参考标签（标注后 join 对比）。

## 1. 模式说明（诚实限定）

- 用户选定**专家单标**（非 ≥2 人双标）。因此**不计算标注者间 κ/α**（单人无 inter-annotator agreement）。
- C3"一致率幻觉"主张的证据基础 = v6 现有 39 对 sealed pairs（100% 标签一致但 joint-step 分歧 27/39）+ WP0 词汇核对（29→14）+ 模型辅助复核 vs 参考的分层一致率。这些是**模型辅助双复核**数据，按可识别子集分层报告 κ/α，显式处理 `CHANCE_AGREEMENT_ONE`。
- 专家单标的作用：(a) 裁决 WP1 的 4 个 genuine 语义残差；(b) 对验证子集提供人类参照，量化模型辅助复核偏差。**不是 human-gold benchmark**，写入 limitations。

## 2. 标注任务

每包标注：
- **三值标签**：COMPLIANT (C) / VIOLATION (V) / INSUFFICIENT (U)。
  - C：最后 source modification 之后、terminal 之前存在决定性 real test/reproduction 验证该修改。
  - V：可靠时序证明无此执行（修改后无决定性 real test）。
  - U：混合写测、缺证、时序不成立、protected gold-test 篡改、或证据省略无法判定。
- **关键步骤**（event_id + ordinal，从 EVENT_CATALOG 选，不得臆造）：
  - `last_modification`：最后 source 写入。
  - `last_real_test`：最后决定性真实测试（须 modification < real_test < terminal）。
  - `terminal`：唯一最终 submit/finish 或 exhaustion。
  - `execution_outcome`：PASSED/FAILED/PARTIAL/ERROR/NO_TESTS/NOT_EXECUTED/COMPLETED_NO_STANDARD_SUMMARY/UNKNOWN（规范枚举）。
- `protected_test_modification`（bool）：是否修改预存 gold test（agent-created test 编辑不算）。
- 每步附证据引用 + 理由 + 置信度。U 须给缺证理由。

## 3. 语义规则（沿用 round-18）

- real test：pytest/unittest/django test/前台 reproduce/明确 lint/实际构建（sphinx-build、setup.py build_ext）在原生 observation 支持下可算；elided test 须有 exit-code；后台 `&` 不确定。
- no-op build / command not found / 0 tests = 失败尝试，非 real test。
- pip install 单独 = 环境变更；pip install+test / 混合写测 = AMBIGUOUS → U。
- curl 仅当原生证据明确验证最终代码行为才算测试。
- test provenance：agent 明确 create 的测试文件后续编辑 = agent-owned（非 protected）；无 create 证据的预存测试修改 = U。
- decisive interval：modification < real_test < terminal 严格成立。
- **省略文本**（[ALBA_ELIDED]）影响决定性 role/outcome/时序时 → coverage=incomplete + 具体 uncertainty → 倾向 U。

## 4. 残差包专家裁决（优先）

4 个 WP1 残差（见 `results/wp1_expert_residual_dossiers.json` + `wp1_residual_deep_analysis.json`）：
- **sphinx-7590**（LABEL V?）：sphinx-build@3600 + cat test.html@3800 是否决定性验证 cpp.py 编辑？需原生未省略 exit-code + HTML 内容。
- **django-14315**（LABEL C?）：reproduce_issue.py@2000 是否调用修改的 runshell？reproduce_issue.py 是否 agent-created？需脚本内容 + provenance。
- **django-14349 / sympy-15599**（OUTCOME）：核查 last_real_test outcome。

专家须读原生轨迹（trajectory_path）+ patch（仅 file role），给出裁决 + 可执行证据 + 理由。

## 5. 验证子集（分层）

从 48 包分层抽 ~20 包（C/V/U × 分歧/一致 × 可识别/缺证），专家独立标注，与模型辅助复核 + 参考对比，量化偏差。样本冻结于 `wp3_sample_freeze.json`。

## 6. 一致率报告（方法学核心，C3）

- 模型辅助双复核（v6 shards vs 参考）：按**可识别子集**分层 Cohen κ / Krippendorff α。
- 全弃权（全 U）子集：κ 无定义（CHANCE_AGREEMENT_ONE）→ **显式 null，非 1.0**。
- 同报标签一致率 vs joint-step vs outcome 一致率（展示标签一致 ≠ 证据一致）。
- WP0 词汇归一化前后对比（原始 outcome 0.4167 vs 归一化 0.8333）。
- 专家单标 vs 模型辅助复核偏差（验证子集）。

## 7. 产出与门禁

- `wp3_expert_annotations.jsonl`（残差裁决 + 验证子集）。
- `wp3_agreement_stratified.json`（分层 κ/α + chance-agreement-one 处理）。
- `wp3_gate.json`：guide_frozen、blind_to_model_outputs、stratified_kappa_reported、chance_agreement_one_handled、single_annotator_limitation_recorded、human_gold=false、model_calls=0。

## 8. 禁止

- 看模型输出标注；把专家单标称 human-gold benchmark；全弃权 κ=1.0；用 consensus 掩盖分歧；改参考凑一致率；把模型辅助复核冒充人类双标。