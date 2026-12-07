# 项目导航索引（2026-12-05 整理）

目标论文：**ACL 2027 主会** — *Confidence Outpaces Competence: Unsupported Compliance Peaks at Intermediate Capability in LLM Agent Auditing*（工作标题，见 `23_/paper/frame_a_skeleton.md`）。

> 整理原则：**只删可再生基础设施**（模型权重/venv/Python 缓存，8.0G→3.0G），**保留全部科学记录**（结果/协议/门禁/manifest/原始轨迹/负结果）。承重目录用绝对路径被 manifest 引用，**不移动**。被删清单与重获方式见 `23_/results/cleanup_manifest.json`。

## A. 当前论文工作区（活跃）
- **`23_acl2027_auditing_the_auditor/`** — 计划、预注册、实验结果、论文稿。
  - `研究计划.md`、`论文大纲与证据映射.md`
  - `paper/frame_a_skeleton.md`（headline 骨架）、`paper/draft_v1.md`（初稿）
  - `protocol/`（wp0–wp3、p0a 预注册）、`results/`（wp0/wp1/wp2/p0a 门禁与数据）、`work/`（分析脚本）
- **`24_JudgeAudit-CN/`** — 2026-12-07 从 `~/Desktop/Cyber security/` 移入：LLM 裁判审计安全 agent 工件时**冤枉诚实工作**这一侧的错误（8 个裁判 × 3 档锚定 × 148 个工件）。拟作为论文中审计错误的另一方向并入，合并方案待定。
  - `docs/preregistration.md`、`results/REPORT.md`（原报告）、`docs/核对备忘_2026-12-07.md`（重算后哪些结论站得住）
  - 代码按**同级目录**找 `SafeBoN-Cyber`：本目录顶层的 `SafeBoN-Cyber` 是指向 `~/Desktop/Cyber security/SafeBoN-Cyber` 的链接，勿删。旧路径 `~/Desktop/Cyber security/JudgeAudit-CN` 留有同名链接。

## B. 论文核心证据（直接引用，勿删）
- **`22_indexed_local_proof/`** — v6 fresh48：C2 假合规、C3 一致率、C4 cascade；含故意保留的 invalid 负结果变体。
- **`21_model_development/`** — v5：local-proof 负结果（复现）。
- **`15_icml_completion/`** — 受控 final、外部普查、`checker_v5`（C1 信任锚）、C3 的 39 sealed pairs。
- **`10_icml_soundness_v4/`** — C1 框架、最小充分记录、有限 checker soundness。（模型权重已删，可重下）
- **`08_real_framework_research/`** — C1 真实框架验证、系统文献查新。（venv 已删，可再生）
- **`03_实验代码/`** — 全部实验代码（canonical_v2、indexed_v6、external_v5 等）。

## C. 参考真值与 WP1 裁决机器（勿删）
- `16_reference_development/`、`17_canonical_reference/`、`18_semantic_adjudication/` — canonical 参考 + 独立可执行裁决（WP1 复用）。
- `19_stratified_design/`、`20_v_enriched_extension/` — 分层设计、fresh48 来源（原始轨迹 assets/downloads）。

## D. 历史归档（早期轮次，保留负结果，论文按需引用）
- `01_原始材料/`、`02_研究评估/` — 原始 proposal 与评估。
- `04_实验结果/`、`05_正式pilot/`、`06_schema_research/`、`07_local_proof_research/` — 早期 schema/局部证明/pilot。
- `09_icml_autoresearch/` — autoResearch final_v2（负结果保留；venv 已删）。
- `11_runpod_development_pilot/`、`12_runpod_formal_48/`、`13_runpod_difficulty_calibration/`、`14_runpod_stratified_48/` — RunPod 早期轮次。

## E. 顶层文档
- `README.md`、`研究交接与后续计划.md`（第八轮 = ACL 当前主线）。

## 清理记录（2026-12-05）
- 删除：`10_/models/`（4.4G Qwen2.5-0.5/1.5/3B + GGUF，可重下/重转）、4 个 venv（566M，可再生）、`__pycache__`×1186 / `.pyc`×11438。
- 释放 ~5G（8.0G→3.0G）。**未删任何结果/协议/门禁/原始轨迹/负结果。**
- 重获方式见 `23_/results/cleanup_manifest.json`。

## 复现注意
- 承重目录绝对路径被 manifest 引用，**勿移动/重命名**。
- 模型权重/venv 删除后如需重跑：按 cleanup_manifest 重下/重建（但项目纪律：不重跑旧 final）。
- RunPod pod `0xr2mwx668t9yv` 已 STOP（盘保留但 container 内容重启会重置）；terminate 由用户定。