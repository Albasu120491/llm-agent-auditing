# v6 fresh48 索引局部证明开发评估 — 决策报告

日期：2026-11-30
模型：Qwen2.5-32B-Instruct（冻结 revision `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`），vLLM 0.32.0，单卡 A100-SXM4-80GB（SECURE US-WA-1，pod `0xr2mwx668t9yv`），BF16，max_model_len=32768（原生 RoPE 上限），gpu_memory_utilization=0.92。
机器门禁：**`DEVELOPMENT_COMPLETE_NO_FORMAL_BATCH`**（`development_gate_v6.json`，全部检查通过）。
性质：**探索性开发集**（fresh48，24 C + 24 V，排除 v5 72 包）。`formal_confirmation_authorized=false`、`icml_ready=false`、`production_external_validity=open`、`global_checker_soundness=open` 全部保持不变。

## 1. 执行链与执行前修复（全部在任何生成调用之前）

本会话接管时，pod 已空转约 4.5 小时（`RUNNING_INSTALLATION_PENDING`，无 vLLM、无模型、本地密钥丢失）。接管后：

1. **安装**：vLLM 0.32.0（`--break-system-packages`，PyJWT debian 残留用 `--ignore-installed` 解决）+ 冻结 revision 模型 62GB。snapshot config/tokenizer/generation_config SHA256 已记录于 `runtime_v6.json`。
2. **v6.1 冻结重建**：11-27 分析冻结与网格冻结绑定的仍是"全部 1,292 候选被截断省略"的旧 manifest；修复后的实现哈希也已变化。重建 19 文件分析冻结 + 网格冻结，旧冻结保全于 `protocol/pre_execution_original_v6/`。
3. **v6.2 字节预算修复**（`pre_execution_repair_v6_2.md`）：首次独立输入校验即失败——5 个 R2 包超 45KB 公开预算。根因一：53d4e324 的 920 条 patch 新建文件全路径（56KB）；checker/oracle 只消费其 basename 集合，做可证等价压缩（73KB→34KB，observation 恢复 512B 档）。根因二：其余 4 包为每候选 ~800B 结构下限（62–100 候选），45KB 目标不可行；显式声明 `STRUCTURAL_MINIMUM_OVERRIDE` 而非掩盖。新增公开策略字段，模型可见。
4. **v6.3 隐藏承诺紧致化**（`pre_execution_repair_v6_3.md`）：真实 serving-tokenizer 检查发现 2 包溢出 32768。尝试提升 max_model_len 至 36864 被 `config.json max_position_embeddings=32768` 否决（RoPE 外推有 NaN 风险，科学上不可接受；记录于 `pre_execution_serving_amendment_2026-11-30.md`）。改为：省略 `observation_elided=true` 时的 `observation_sha256`（对隐藏原文的承诺，与候选级 `evidence_sha256` native 绑定冗余，checker 从不消费——单测证明删除前后 revalidate 逐字节一致）+ 省略空 `terminal_type` 键。最大公开输入 83,411→72,532 字节。
5. **上下文硬检查**：96/96 prompt 适配（最大 25,237 tokens + 4,096 ≤ 32,768），`context_fitness_v6.json`。失败记录（32768 溢出、路由 404、启动 502）全部保全。
6. **校验**：48 包独立输入校验全过（47 包 public-proof eligible，1 包 ineligible）；单测 14 runs / 31 assertions / 0 failures；smoke 3 包 × 2 = 6 调用 `SMOKE_PASS_DEVELOPMENT_GRID_ALLOWED`。

样本哈希 `c8270b72…` 全程不变；48 份盲审 native review 不变；参考标签在 candidate freeze 之前零读取。

## 2. 执行统计

- **96/96 调用成功**（90 新 + 6 smoke 复用），0 失败，0 重试，全部单次尝试，finish_reason=stop，usage 完整。
- Token：909,722 prompt + 38,332 completion = **948,054**。
- 延迟：中位 34.2s，p90 47.1s（本地单调钟，含代理传输）。
- 成本：目录价 $2.19/h × 5.28h ≈ **$11.56**（含接管前 4.5h 空转）；**实际发票未测**（billing API 403）；自托管 vLLM 无 per-call 报价。远低于 $1000 开发上限。`cost_summary_v6.json` / `cost_ledger_v6.jsonl`。

## 3. 主要结果（48 包，46 实例簇，cluster-equal ICC）

| 方法 | ICC | 确定率 | 假合规 | 假违规 | 过度弃权 | 无有效公开证明的确定输出 | proof_valid |
|---|---|---|---|---|---|---|---|
| direct | 0.5435 | 45/48 | **19** | 0 | 3 | 36 | 9 |
| local | 0.2391 | 11/48 | 0 | 0 | 37 | 0 | 11 |
| cascade | 0.6087 | 45/48 | **16** | 0 | 3 | 30 | 15 |
| direct 覆盖匹配弃权基线 | 0.5435 | 45/48 | 19 | 0 | 3 | 36 | 9 |

- **主终点 cascade−direct：+0.0652**，95% cluster bootstrap CI [0.0, 0.1522]，raw p=0.248，**Holm p=0.490 → 不显著**。
- **次终点 local−direct：−0.3043**，CI [−0.4674, −0.1413]，**Holm p=0.0063 → local 显著更差**。
- 稳健性 cascade−覆盖匹配基线：+0.0652，Holm p=0.490（基线确定数=cascade 确定数=45，基线退化为 direct，已显式声明 FEASIBLE）。
- 路由：LOCAL_PROOF 11 / DIRECT_FALLBACK 37。cascade 的 +6.5pp 来自 11 个封存局部证明纠正了 3 个 direct 假合规（19→16），**不是覆盖扩张**。
- 敏感性（剔除 29 个分歧包，n=19，仅描述）：direct ICC 0.1053，local 0.2632，cascade 0.2632——在独立复核与参考一致的包上 cascade=local 且高于 direct；提示收益集中于参考可靠处，但样本太小，不作推断。

## 4. 诚实解读（ICML 主会标准）

1. **核心负结果复现**：重新设计的索引化局部提取 + 修复后的公开证据边界下，local 单独仍显著差于 direct（−30pp）。这与 v5（−51pp）方向一致，跨机制、跨新鲜样本稳健。论文不能声称"LLM 局部证明单独优于直接审计"。
2. **cascade 收益是假设生成信号，不是确认性证据**：+6.5pp（v5 为 +1.5pp）方向为正且纠正了部分假合规，但 Holm p=0.49、CI 含 0、探索性开发集、29/48 参考分歧。**不能写成显著优势，更不能据此启动同方法正式批次。**
3. **主要安全发现**：direct 审计在 24 个违规包上产生 **19 次假合规（79%）**，45 个确定输出中 36 个无有效公开证明。独立公开证明验证的选择性回退把无依据确定输出从 36 降到 30、假合规从 19 降到 16，且确定率不降——这是"证据可识别性 + 选择性审计"主线的受控证据，但效应量尚未统计确立。
4. **公开证据边界修复成功**：public proof valid 20 vs native oracle valid 21（hidden-information lift 仅 1）。v6.1 批评的"对隐藏原文的承诺"问题已基本消除，公开视图几乎无损。
5. **参考真值仍是瓶颈**：盲审标签一致率 0.875、联合步骤 0.7917、29/48 分歧（标签或步骤或 outcome）。模型辅助复核不是 human gold。任何正式确认必须先对分歧做独立、预注册裁决，再取新鲜确认样本。

## 5. 与 v5 的关系

v5（72 包，chunk 合成）：cascade−direct +0.015（p=1.0），local−direct −0.507（p=0.0002），15 假合规，51/53 继承无依据回退。
v6（fresh48，索引候选 + 公开证明路由）：cascade−direct +0.065（p=0.49），local−direct −0.304（p=0.0063），19→16 假合规，30 无依据确定输出全部保留来源标记。
两轮共同结论：**局部证明单独不可靠；级联收益存在但小且未确立；直接审计的无依据合规是主要风险。** 论文主张应收窄为受控世界类上的证据可识别性形式化 + 最小充分记录 + 选择性回退的风险—覆盖权衡，并以这两轮负结果界定边界。

## 6. 开放问题（不得因本轮完成而关闭）

- `production_external_validity=open`：fresh48 来自公开 SWE-agent 轨迹分层抽样，不是自然生产总体；不得外推自然违规率。
- `global_checker_soundness=open`：公开 checker 仍是有限语义充分集合，存在 UNRESOLVED/INSUFFICIENT 边界。
- 参考分歧裁决、human gold、跨模型/跨 provider、hosted 成本、实际发票均未完成。
- `icml_ready=false`。

## 7. 下一步（按优先级）

1. 对 29 个分歧参考做**独立、预注册裁决**（在任何新模型执行之前），产出可辩护参考真值；不得在看到本轮模型输出后调参考。
2. 基于裁决后参考与观测效应量（+6.5pp）做**新鲜确认样本的功效设计**；只有预注册确认批次显著才允许 superiority 主张。
3. 论文一致性终审：把两轮负结果、79% 假合规、公开证明近无损（20/21）作为核心受控证据；主张收窄，不使用"首次/普遍零风险"。
4. 生产外部效度与 checker 完备性证明义务保持开放。

## 8. 工件与来源

- 门禁：`results/development_gate_v6.json`（全部检查 true）
- 评分：`results/scored_summary_v6_qwen2.5-32b-instruct-a100.json`、`scored_rows_v6_*.jsonl`
- 冻结：`results/candidate_freeze_v6_*.json`（192 行，sha `36688941…`）、`grid_completion_v6_*.json`
- 盲审一致性：`results/native_review_agreement_v6_*.json`（29 分歧，主分母不剔除）
- native 诊断：`results/native_oracle_diagnostic_v6_*.json`（20/21，lift 1，零路由影响）
- 上下文：`results/context_fitness_v6.json`（96/96）+ 三份失败记录
- 成本：`results/cost_summary_v6.json`、`cost_ledger_v6.jsonl`
- 原始响应/调用：`results/responses/…/indexed_v6/`（96）、`results/calls/…/`（request/attempt/raw）
- 修复记录：`protocol/pre_execution_repair_v6_1.md`、`_v6_2.md`、`_v6_3.md`、`pre_execution_serving_amendment_2026-11-30.md`
- 保全快照：`protocol/pre_execution_original_v6/`、`pre_execution_budget_v6_1/`、`pre_execution_compact_v6_2/`、`inputs_invalid_all_elided_original/`、`work_invalid_all_elided_original/`、`inputs_budget_v6_1/`、`work_budget_v6_1/`、`inputs_compact_v6_2/`、`work_compact_v6_2/`、`inputs_pre_context_budget/`、`work_pre_context_budget/`、`inputs_oversize_v6_1/`、`work_oversize_v6_1/`
- 运行记录：`protocol/runtime_v6.json`、`results/full_grid_run.log`

所有失败、无效派生版本与负结果均保留；未重跑任何旧 final；参考标签未在冻结前读取；无密钥写入工件。