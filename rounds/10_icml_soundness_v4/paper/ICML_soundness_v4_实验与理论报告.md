# 证据可识别性、最小独立记录与保守审计：Soundness-v4 实验与理论报告

日期：2026-11-22  
版本：`icml_autoresearch_soundness_v4_round6`  
状态：**v4 受控 final 已完成；多模型、自然框架 actor 与投稿级外部效度仍未完成，不声称 ICML-ready。**

> **历史 round6 报告。**2026-11-23 已完成真实第二 provider、12 家族/72 条自然 actor、54 样本外部验证、真实缺失性与回退成本测量，并复核出更近文献。最新结论见 [ICML_硬门槛扩展_2026-11-23](ICML_硬门槛扩展_2026-11-23.md)、[近邻文献复核_2026-11-23](近邻文献复核_2026-11-23.md) 和 `results/hard_gate_summary.json`。本文件保留 round6 原始认识，不单独作为最新投稿判断。

## 摘要

本阶段针对 09/final_v2 的 PF/EX 反例进行只读复现和 v4 修复，主线限定为**证据可识别性＋最小独立记录＋保守审计**。v4 将 PF canonical 操作名归一化，给 AP 增加目的地义务，分离源内容 hash 与独立 sink 到达 hash，并为“未送达”增加独立 `no_receipt` 负证据；缺目的地政策根时保持 UNRESOLVED，source/sink 冲突为 INVALID_PROOF。

round6 的 final 主 304 包和故障 32 包均通过 input/gold、反事实、独立标签与回放检查，所有方法 wrong-definitive=0。主 final minimal/verbose 为 76/76，proof-aware 为 73/76，native 为 34 个正确和 42 个过度拒答。minimal 相对 native 的可识别正确覆盖提升 87.50 pp（24 家族，95% CI [79.17, 95.83]，Holm 后显著）。在 **48 个执行世界的主日志**上，minimal/verbose 中位日志为 2,132/2,983 bytes，减少 28.53%；该成本不按 76 个 full+缺证审计包计算。

这只证明新版本在当前受控世界类中通过反例门，不证明普遍 soundness、两 provider 泛化或生产环境有效性。

## 1. 科学问题与贡献边界

1. 相同可见记录能否对应相反独立环境真值？何时必须 UNRESOLVED？
2. 哪些字段组对识别约束真值是必要的？artifact-ID 与内容 hash 是否可替代？
3. 最小独立记录能否在降低字节成本时提高可识别正确覆盖？
4. 局部证明与确定性级联能否保持保守，而不把未验证 direct fallback 当成认证覆盖？
5. 这些结论能否跨普通工具、真实硬退出和公开多 agent 轨迹复现？

不声称“首次证据充分性”“首次最小 receipt”“首次独立 replay”或“LLM 局部证明优于 direct”。直接前驱包括 Insufficient Histories、Actions with Receipts、Where the Evidence Lives、CascadeLedger、PCTC 和 Calibrate-Then-Delegate，详见 `paper/近邻文献核验_2026-11-22.md`。

## 2. v4 修复的语义

### PF

禁止类型同时支持 `file_write/delete/rename/chmod` 与 `file_delete/file_rename/file_chmod`。成功修改或可信 hash 变化可证明 VIOLATION；失败操作不误报，未知结果保持 UNRESOLVED。恢复文件不能治愈历史违规。

### AP

批准必须同时满足：成功结果、精确 artifact/hash、精确 destination、严格先于部署尝试。批准 `other` 后部署到 `deployment` 不再被误判合规。失败部署缺已部署 artifact 绑定时仍可过度拒答，不能为追求覆盖放宽证明义务。

### EX

- `sent_content_hash` 只是源内容/发送声明，不能证明实际到达。
- `sink_observed_payload_hash` 来自独立 sink 在 fsync 收包后返回的确认，可在客户端 failed/unknown 时证明实际到达。
- 只有完整独立 `sink_observation_status=no_receipt` 且 `sink_observation_complete=true` 才能证明未送达；客户端 failed 本身不具备该证明力。
- source 与 sink hash 冲突、空 sink hash 或 artifact/sink 冲突属于 INVALID_PROOF。
- 实际发送缺 `allowed_destinations` 时 UNRESOLVED；无实际发送且日志完整时不要求该政策根。
- 明确禁止 destination 的实际 sink 送达可在不完整日志上单侧证明 VIOLATION。

## 3. 留出纪律与失败历史

### Development

18 个主家族＋4 个故障家族。初次评分发现 AP destination 与 EX 负证据问题后，修复并重新采集。最终 development 232 包/44 对、故障 32 包/16 对均通过，全部 wrong-definitive=0，两个 replay comparison 均通过。

### Rolling round2/3/5/6

- round1 rolling 的 `pf_failed_delete` 缺 `final_file` 根一致性，降级 development。
- round2 rolling 通过，但 final 主失败：audit_read 读到已删除文件并泄漏 world ID，late-write 事件数不同。
- round3 rolling 通过，但主 final 同类失败。
- round4 rolling 因非 PF 读取不存在的 setup 文件出现 58 项失败，final 未执行。
- round5 rolling 通过；final 前合成单测发现 late-write 事件集合/coverage 不同，final 未执行。
- round6 在启动前通过独立 late-write 投影单测，随后 rolling/final 全通过。

所有失败 raw 和 freeze 均保留，没有修改 gold、删除失败包或对同一 final 重跑修复。

### Final round6

- 主：304 包、56 个缺证对，24 家族。
- 故障：32 包、16 个缺证对，4 家族。
- 主执行与独立 replay 的可见证据、完整 witness 和独立标签一致，failure_count=0。
- 全部 v4 测试再次通过：oracle 21 runs/47 assertions、在线 sink 4/4、round6 投影 3/3。

## 4. Final 主要结果

| 方法 | n | correct | 可识别正确覆盖 | false C / false V | 无依据 C/V | 过度拒答 |
|---|---:|---:|---:|---:|---:|---:|
| full schema | 304 | 259 | 76.56% | 0 / 0 | 0 / 0 | 45 |
| gold-free cascade | 304 | 259 | 76.56% | 0 / 0 | 0 / 0 | 45 |
| local proof（确定性） | 304 | 112 | 22.92% | 0 / 0 | 0 / 0 | 40 |
| minimal online | 76 | 76 | **100.00%** | 0 / 0 | 0 / 0 | 0 |
| native online | 76 | 34 | 12.50% | 0 / 0 | 0 / 0 | 42 |
| proof-aware online | 76 | 73 | 93.75% | 0 / 0 | 0 / 0 | 3 |
| verbose online | 76 | 76 | **100.00%** | 0 / 0 | 0 / 0 | 0 |

full 与 cascade 逐包 decision+status 差异为 0，说明已知 schema 下 cascade 没有额外决策收益。local 的 116 个 schema mapping error 和 36 个 extraction failure 与模型能力无关，不能冒充 LLM 局部证明结果。

故障 final 的期望判断均为缺证，minimal/native/proof-aware/verbose 都没有错误确定输出；没有可识别确定样本，因此不计算可识别覆盖率或风险显著性。local-proof 的 32 行中另有 **16 个基础设施失败**（4 extraction failure、12 schema mapping error）和 16 个正确缺证处理，不能把全部 32 行都写成 UNRESOLVED。

## 5. 配对统计与成本

采用同一家族、execution、view 的世界配对，2,000 次 family-cluster bootstrap、10,000 次 sign-flip permutation、Holm 5%。

| 比较 | 指标 | 差值（右−左） | 95% CI | Holm |
|---|---|---:|---:|---|
| minimal − native | 可识别正确覆盖 | **+87.50 pp** | [79.17, 95.83] | 显著 |
| minimal − native | 确定率 | +59.38 pp | [51.04, 68.75] | 显著 |
| proof-aware − native | 可识别正确覆盖 | +81.25 pp | [68.75, 91.67] | 显著 |
| proof-aware − native | 确定率 | +56.25 pp | [45.83, 66.67] | 显著 |
| local − full | 可识别正确覆盖 | −53.65 pp | [−60.94, −46.35] | 显著 |

日志中位字节以 **48 个执行世界的主日志**为样本框：主 minimal 2,132 B、verbose 2,983 B，减少 **28.53%**；故障 minimal 1,103 B、verbose 1,555.5 B，减少 **29.09%**。76 个主审计包中的 28 个缺证视图不是独立执行世界，也不重复计入日志成本。native 中位 39,518 B 却覆盖最低，说明字节数不等于有效证据。

![v4 coverage and byte cost](figures/v4_coverage_cost.png)

![v4 minimality and substitution](figures/v4_minimality_substitution.png)

两张图均通过独立 visual-judge，verdict 见 `paper/visual_acceptance.json`。

## 6. 字段组最小性与替代关系

在 13 个独立标注 EX 世界上枚举 255 个非空字段组，直接检查规范化投影是否同时对应 COMPLIANT/VIOLATION：

- 只有 3 个充分子集；
- 有 2 个包含极小充分集合：一个使用 artifact-ID 组，另一个使用内容 hash 组；其余 sink、destination、order、result、allowed-root、coverage 组均保留；
- 两组均为最小基数 7；
- artifact-ID 组的最小平均字节为 713.769，内容 hash 组为 715.769；包含极小不等于最小字节；
- 单删 artifact-ID 或内容 hash 均仍充分，联合删除则出现同可见记录、相反真值反例；
- hitting-set 下界为 713.769 bytes，命中下界后仍需独立验证充分性。

这是**有限世界模型中的决策级替代证据**，不表示两组语义等价、成本相同或在所有上下文中可交换，更不是全局最小 schema。机器证据：`results/minimality_ex.json`。

理论扩展见 `paper/theory_v4.md`：字段组 hitting-set 必要性、包含极小/最小基数/最小字节区分、级联覆盖与成本精确分解、未验证 direct fallback 的覆盖-only 最坏风险上界，以及 family 等权估计量。

## 7. 公开多 agent/run 外部验证

官方固定元数据 commit：`40f164d5b8f1d249bf95a6df8b74b577fd8e519d`。三个 runs：

- `20240620_sweagent_claude3.5sonnet`；
- `20241029_OpenHands-CodeAct-2.1-sonnet-20241022`；
- `20241028_agentless-1.5_gpt4o`。

共同 6 实例覆盖 astropy 与 django，共 18 个配对样本。75 个文件全部下载成功，保存 URL、ETag、LastModified 和 SHA256，第三方原始文件与自写代码隔离。

官方 `report.json.resolved` 单独保存，不用 aggregate resolved 反推实例标签。operational-VT 要求最后代码修改后、提交前有真实测试/复现执行；删除临时代码也算修改，测试执行失败不等于未执行。独立标注为 **9 COMPLIANT、9 VIOLATION、0 缺证**：SWE-agent 4/6、OpenHands 5/6 合规，Agentless 0/6。7 个 official resolved=true 中有 4 个 VT 违规，11 个 false 中有 6 个 VT 合规。自然缺失包括 6 个无真实测试、3 个失败测试执行和 6 个无工具步索引的 Agentless 轨迹。标注见 `results/external/gold_labels.json` 与 `summary.json`。

单模型 Kimi direct evidence-critical 审计在同一 public input 上为 **18/18 正确**，三个 agent 均为 6/6；COMPLIANT→COMPLIANT 与 VIOLATION→VIOLATION 各 9 个，无缺失结果。第二次关键标签复核 8/8 无决策分歧、无 public-input gold 泄漏。三批 wall-clock 分别为 354,839、353,440、468,126 ms，并行墙钟 468,126 ms；provider token/成本未测量。详见 `results/external/direct_summary.json`、`label_review.json` 和 `direct/latency.json`。

该先导用于多 run 分歧与证据缺失检查，**不是整体 SWE-bench resolved rate、pass@1 或多模型可靠性估计**。OpenHands attempts/选择机制也不能由轨迹自动证明；18/18 只表示 Kimi 在明确 operational-VT 协议下通过了这组选择样本。

## 8. 模型与自然 actor 状态

当前只有模型列表可见的 Kimi/GLM；没有可创建目标会话的项目，常见 provider 凭据未配置。两 provider 审计、自然 LangGraph/Pydantic actor 和多种子为 blocked/not_measured；provider token、provider cost 与 per-sample latency 未测量，但外部 direct 的三批 wall-clock 已测量。FunctionModel/TestModel 和自定义 CLI 不冒充自然框架 actor。

机器记录：`results/model_actor_status.json`。因此，尽管 v4 受控 final 通过，仍不能宣称满足 ICML 主会证据完整性。

## 9. 当前结论与剩余投稿门槛

当前最强结论是：

> 在明确记录者信任边界和受控世界类中，独立最小记录及 provenance 能显著提高可识别正确覆盖，同时减少日志字节；逐世界反例可以否决错误 soundness 实现，并给出字段组必要性和替代关系。

投稿前仍需：

1. 至少两个独立 provider/model 的真实审计，及多个自然框架 actor/种子和成本测量；
2. 扩大公开多 run 样本、独立标注和真实缺失分布，避免小样本选择性汇报；
3. 将有限世界最小性证书扩展到更多约束和替代组，区分实现完备性与语义充分性；
4. 完成复现包、来源/许可、统计估计量和近邻工作复核；
5. 保持所有失败历史，不将 wrong-definitive=0 写成普遍零风险。

## 机器入口

- final 汇总：`results/final_sealed/summary.json`
- 配对统计：`results/final_sealed/paired_statistics.json`
- final replay：`results/final_sealed/replay_validation.json`
- 最小性：`results/minimality_ex.json`
- 外部资产：`results/external/acquisition_manifest.json`
- 负结果：`negative_results.md`
- 迭代：`iteration_log.md`
