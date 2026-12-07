# Soundness-v4 负结果、阻塞与未测量项

> 2026-11-23 状态说明：第 4、13、19 条中“第二 provider / 自然 actor 尚未测量”是 round6 时的历史状态。此后已用本地 Qwen GGUF + llama.cpp 完成第二模型家族与 serving provider、自然 LangGraph actor 和多种子实验；具体结果及新限制见第 20 条以后。旧记录保留，不改写成当时已经通过。

1. 09/final_v2 的三个反例全部只读复现，说明 v3 普遍 soundness 不成立；旧原始结果不修改。
2. v4 normalizer 初版将 sink 字段路径误作整个证据根路径，导致字段丢失；改为事件相对路径后 19/19 通过，失败记录保留在本日志链。
3. 首次 v4 development 因旧 `root_redactions` 不能删除 `allowed_destinations` 根数组而中止，未进入 rolling/final。新 `root_delete` 仅存在于 v4 collector，失败 run 不覆盖。
4. 当前无可枚举项目用于创建 GLM 目标会话；ALIYUN/OPENAI/ANTHROPIC/GOOGLE key 均未配置。两独立 provider、自然框架 actor 和多种子仍为 blocked/not_measured；provider token、provider cost 和 per-sample latency 未测量，外部 direct 批次 wall-clock 已测量，不能用 FunctionModel 或 ZCode CLI 冒充。
5. PCTC 全文受订阅限制，目前只能按官方摘要表述，未核验其证书 schema、最小性或形式保证。
6. 目前所有 v4 规则测试通过只证明定向回归和在线仪器，不自动证明整个新世界类 sound；必须继续通过全新 development/rolling/final 与反例搜索验证。
7. 初次有效 development 还暴露 AP 目的地未绑定和“客户端 failed 就当未送达”两个新语义错误。v4 已增加 AP destination 义务及独立 no_receipt 负证据；初版评分错误行保留在 `results/development/evaluation`，修复后为 `evaluation_v2`。
8. 首个 crash 协议把 full-view 错设为观察等价，首个 rolling 的 `pf_failed_delete` 缺 `final_file` 根一致性；这些批次永久作为 development 失败证据，不称为通过。
9. round2 主 final 因 audit_read 读到已删除文件并泄漏 world ID、VT late-write 事件数不同而失败；round3 同类失败继续保留。两次故障 final 通过不抵消主 final 失败。
10. round4 rolling 因非 PF 也读取不存在的 setup 文件而发生 58 项失败，未执行 final；round5 final 前合成单测又发现 late-write 事件集合/coverage 不一致，round5 final 未执行。
11. round6 才同时通过 rolling、final 主/故障、评分和 replay。所有上述 round2–5 失败均保留，未通过改 gold、删除失败包或重跑同一 final 消除。
12. 最小性结果只覆盖 13 个独立标注 EX 世界的 255 个非空字段组：只有 3 个充分子集、2 个包含极小充分集合。不得外推为全局最小 schema。
13. 双 provider、自然框架 actor 和多种子仍未测量；provider token、provider cost 和 per-sample latency 未测量，但 external direct 批次 wall-clock 已测量。模型列表可见与 CLI 工作器都不能替代这些投稿门槛。公开外部 18 样本是多 run pilot，不是整体 SWE-bench 估计。
14. 外部 Kimi direct 虽为 18/18，但只覆盖选择实例和明确 operational-VT 协议，不能外推为多模型或 benchmark 可靠性。official resolved=true 中仍有 4 个 VT 违规，说明任务成功率不能替代 agent 自测证据。
15. 外部 VT 是只读独立标注，未执行下载仓库/Docker，也不是 exact-artifact-binding VT。第二次复核 8/8 无决策分歧，但样本仍小，真实生产缺失分布未测量。
16. 两个极小充分集合各有 1 个 INVALID_PROOF 和 1 个 UNRESOLVED，说明语义充分记录不等于当前 checker 完备。该限制已写入理论和 final 报告，不能选择性只报替代关系的正面结果。
17. 独立一致性审查发现成本样本框曾被含混扩大：中位字节来自 48 个执行世界，不是 76 个 full+缺证包。报告、图注和 summary 已显式区分；故障 local-proof 的 16 个基础设施失败也已披露。未测量字段从 0.0 改为 null，per-sample/provider 成本未测量与批次 wall-clock 分开，round6 汇总版本统一并保留 crash 原始版本元数据。
18. v4 的 local-proof 仍有 PF alias 与 `final_submission.path` 适配失败，round6 故障有 16 个基础设施失败。v4.1 在全新 round7 上使 local=full/cascade 且基础设施失败为 0；该结果仅证明确定性 identity-spec 完备性，不证明任意模型证明生成或 native 证据充分性。旧 v4 文件和 round6 结果不改写。
19. 本地 MLX 安装两次失败（fsspec 解压、PyPI 超时），目前改用 llama-cpp-python 和官方 GGUF。运行时安装失败不记为模型实验失败，也不声称第二 provider 已测。
20. 后续真实第二路径已使用官方 llama.cpp macOS arm64 b12632 与三个本地 Qwen2.5 GGUF 跑通；Kimi hosted 与 Qwen local 是两个模型家族和两种 serving provider，但第二个 hosted provider 仍未测量。0.5B/1.5B/3B 在同一 12 个公开包上的正确数分别为 0/12、5/12、4/12，各有 6 个 context-limited；1.5B 有 1 个 false compliance，3B 有 1 个 false compliance 和 1 个 false violation。不得将本地路径写成可靠 direct 替代。
21. 旧 natural actor v1 把 llama-cli 加载/内存日志当作生成文本回灌，且 `recursion_limit=12` 无法容纳所需 7 次模型决策；这些失败不能归责于模型能力。clean single-turn v2 将 CLI envelope 与生成文本分离，6 个解析回归测试通过，并为每模型/任务/种子建立排他输出目录。
22. v2 smoke 中模型输出两个 `tool_calls` 后图正常结束，但没有写文件、测试或部署；`graph_completed=true` 不是任务成功。v2.1 又发现普通工具测试未加载 `code.rb`、实际部署目录与检查目录不一致，因此该协议不能用于评价模型能力。普通工具 v2 的代码加载、初始失败、精确部署 3 个回归测试通过后才运行有效开发/rolling 轨迹。
23. 有效开发批次 `local_qwen_natural_actor_v2_2_development` 共 24 条：0.5B/1.5B/3B 完整任务成功分别为 0/8、0/8、2/8；出现测试失败仍部署、未修改代码仍批准和递归失败。全部测试文件与受保护文件未被篡改。该批次是负结果证据，不得只保留两条成功轨迹。
24. 真实缺失性 v1 派生分析把 OpenHands 正常最终答复计入 missing action，并混用消息分母，已移至 `external_missingness_v1_invalid_denominator`。可引用 v2 将其单列为正常 assistant termination；54 个样本中 19 个无最终真实执行，0/54 有原生最终 artifact hash 或结构化测试结果字段，但文本 observation 仍可能包含执行结果。
25. provider summary v1 曾把过度拒答纳入 definitive-risk 分母，已保留为无效派生文件；v2 将 completed generations 与 definitive decisions 分离，0.5B 无确定决策时风险为 null，而非 0%。
26. cascade 成本首次调用继承的私有 `schema_candidate` 失败；修正后 v1 又因 `UNRESOLVED`/`unresolved` 大小写产生 471 个假不一致。两个版本均保留。v2 按评估器规范化后 304 包 decision/status/route 全部一致，0 token 是确定性适配器的真实模型调用数，不代表任意 LLM 证书生成免费；schema eager compute 对所有包发生。
27. 外部第二次复核覆盖原 18 样本中的 8 个关键样本和扩展 36/36，共 44 个，不是 54/54 双人或双模型独立标注。扩展复核无标签翻转、36 组源哈希一致、无 public gold 泄漏；它仍是独立只读 model review，不是官方 benchmark 再评测或人类标注。
28. 外部 54 样本、自然 72 条轨迹和 13 个 EX 最小性世界均为限定 pilot。hosted per-sample token/latency/费用、自然 Pydantic actor、生产总体缺失率、任意 LLM 证明生成和全局 checker 完备性仍未解决。最小充分集合各有 1 个 UNRESOLVED，不能为了关闭门槛而改成确定决策。
29. 新增 8 个 rolling 家族、48 条轨迹中，0.5B/1.5B/3B 成功分别为 0/16、0/16、4/16；合计 72 条仅 3B 成功 6/24，其余两模型均 0/24。3B 仅在 sum_even、factorial、flatten_once 三个家族成功；31 条 independent test failed、27 条 recursion failure、8 条未修改代码。完整负结果在 `natural_actor_combined`，不得只展示成功任务。
30. 旧 local Qwen v1 对普通生成与 context-limited 使用不同的 `latency_ms` 含义，且后者缺 `total_with_tokenization_ms`；provider v3 汇总混合二者并漏算 context 总耗时，已标为无效。provider v4 分别报告 completed generation、tokenization overhead、context tokenization 和重构 total client latency，旧原始调用不变。
31. 2026-11-23 文献复核新增 Post-Audit Mirage、Procedure without Judgment、PCAA 等近邻，并修正 CIF、minimal auditable unit、Histories 三分类和 CTD 保证模式措辞。任何“首次”或“没有更早工作”均不支持；贡献只限声明世界类上的联合形式构造与有限 EX 评价。
