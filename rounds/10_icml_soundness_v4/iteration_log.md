# Soundness-v4 迭代日志

## Iteration 0 — 旧 final 只读反例与新边界

- 新建独立 `10_icml_soundness_v4`，09 中 frozen collector、oracle、input/gold/raw/evaluation 不改。
- `reproduce_v3_soundness_failures.rb` 稳定复现 PF canonical delete 假合规、EX 连接前失败源 hash 假违规、EX 缺政策根假合规，结果存 `results/v3_regression_reproduction.json`。
- 主线限定为“证据可识别性＋最小独立记录＋保守审计”，不预设 LLM local 优于 direct。

## Iteration 1 — v4 oracle/normalizer/cascade

- PF 支持 `file_delete/file_rename/file_chmod` 及旧类型；EX 分离 source hash 与 sink-observed hash；实际发送缺政策根时 UNRESOLVED；source/sink 冲突为 INVALID_PROOF。
- 新增 `evidence_oracle_v4.rb`、`local_proof_normalizer_v4.rb`、`gold_free_cascade_v4.rb`。
- 初次规则测试 18/19，唯一失败为 sink 字段路径误用整个证据根；改为事件相对路径后 19/19、35 assertions 全通过。

## Iteration 2 — 真实在线 sink provenance

- loopback sink 在 fsync 收包后返回 acknowledged hash；v4 工具边界将其写为 `sink_observed_payload_hash`，不是事后 gold 拼接。
- 新增 after-ack-client-failure：真实字节已到达但客户端返回失败，在线 witness 仍保留 sink hash；plain native 不借 sidecar 补全。
- `test_soundness_v4_collector.py` 4/4 通过；09 冻结 `run_plain_langgraph.py`、`plain_tool_evidence.py`、`evidence_oracle_v3.rb` hash 复核不变。

## Iteration 3 — 全新协议与首次投影失败

- 生成 60 个新主家族（18/18/24）与 8 个新故障家族（4 development/4 final），不是旧 final 改名。
- 首次 development 在投影阶段停止：旧投影器不支持删除根数组 `allowed_destinations`。保留失败 run；v4 新增 `root_delete` 投影能力后重新执行 development。
- 模型预检：GLM 虽在模型列表，仍无可创建目标会话的项目；常见 provider 凭据均未配置，双 provider/自然框架 actor 暂列 blocked，不冒充已测。

## Iteration 4 — development 暴露 AP 与 EX 负证据问题

- 初次有效 development 评分发现 AP 未绑定批准目的地，及 after-ack 客户端失败时 native/proof-aware 将 failed 当作未送达。
- 修复：AP 增加 destination 证明义务；EX 只有独立完整 `no_receipt` witness 才能证明未送达，否则 failed/unknown 均 UNRESOLVED。before-connect 在线记录该负证据。
- 扩展测试：21 runs、47 assertions，在线 4/4 全通过。重新采集 development 后，minimal/verbose 36/36 可识别正确，全部方法 wrong-definitive=0；native 的 32 个过度拒答单列。
- 主 development 232 包/44 对、crash 32 包/16 对均通过，两个 replay comparison 均 `passed=true`。

## Iteration 5 — 故障场景与 rolling 首轮失败

- 首个 crash 场景误让 full-view 对应不同路径/审批结果；改为相同操作和缺结果视图后，真实 parent/child crash 与 replay 全通过，所有缺证判断保守 abstain。
- 首轮 rolling 240 包中 2 个 `pf_failed_delete` 对失败：成功删除后 `final_file` 根缺失，删除失败仍有 path。该 rolling 永久降级 development，未启动 final。
- 生成 round2：18 个新 rolling、24 个新 final、4 个新 final crash，更新 ID/内容/操作，删除 `final_file` 根以形成合法缺证视图；第一批 rolling raw/freeze 保留。

## Iteration 6 — 理论、外部数据与最小性

- 完成 hitting-set 必要性、包含极小/最小基数/最小字节区分、替代组和 direct fallback 覆盖-only 风险边界理论草案。
- 全文/摘要核验六个直接近邻，明确 Insufficient Histories、Actions with Receipts、Where the Evidence Lives 等前驱，不使用“首次”式主贡献。
- 最小性脚本初次因 Ruby 方法作用域未传 worlds 中止，修复后重跑；不影响实验 raw。
- 公开外部先导选定 3 个官方 runs×6 共同实例；metadata 初次 TLS 握手失败，改为记录失败并支持不覆盖缓存续传，S3 资产不等同 VT 标签。

## Iteration 7 — round2 rolling 通过，round2 final 失败

- round2 rolling 240 包 validation/评分/replay 均通过，wrong-definitive=0，minimal/verbose 60/60。
- round2 final 主 304 包失败：PF 的 audit_read 读到被删除文件并泄漏 world ID；VT late-write 多事件且最终根不同。round2 故障 final 通过但不能抵消主 final 失败。
- 处置：主 final 保留失败，不用重跑修复；转入全新 rolling/final。

## Iteration 8 — round3 再次失败与 round4 输入边界失败

- round3 rolling 通过且 wrong-definitive=0，但主 final 仍有同类泄漏和 late-write 配对失败。
- round4 非 PF 的 audit_read 被错误改成不存在的独立文件，rolling 出现 58 项失败，未执行 final。根因是只为 PF 创建 setup 文件。
- 处置：保留全部失败；后续只让 PF 使用独立 setup/read，VT/AP/EX 读取已有 code/payload。

## Iteration 9 — round5 rolling 通过与 late-write 投影单测阻断

- round5 rolling 通过且 wrong-definitive=0，回放一致。
- final 前额外合成单测发现 late-write 的事件集合和 coverage 计数不同，阻止了一个有缺陷 final；round5 final 未执行。
- 改为无 late 世界保留末尾 read、late 世界仅末尾 late-write，并归一化 coverage 计数，形成 round6。

## Iteration 10 — round6 全部门禁通过

- round6 投影单测 3/3、rolling validation/评分/replay 全通过，wrong-definitive=0。
- final 主 304 包/56 对、故障 32 包/16 对 validation 全通过，两个 replay comparison 均 `failure_count=0`。
- final 主 minimal/verbose 76/76，proof-aware 73/76，native 34 正确+42 过度拒答；full/cascade 259/304，local 112/304；所有 wrong-definitive=0。故障全部缺证保守正确。
- 成本：主 minimal 2,132 B、verbose 2,983 B，减少 28.53%；故障减少 29.09%。
- 公开外部 3 agents×6 实例共 75 文件全部下载成功，进入独立 operational-VT 标注。

## Iteration 11 — 多 run 外部 pilot 与真实缺失

- 独立标注 18 样本为 9 C/9 V：SWE-agent 4/6、OpenHands 5/6、Agentless 0/6。Agentless 无真实测试执行；official true 中 4 个仍 VT 违规。
- 第二次复核 8 个关键样本无决策分歧，public input 无 gold 泄漏。真实缺失为 6 个无执行、3 个失败执行、6 个无工具步索引。
- 单模型 Kimi direct 18/18；三批 wall-clock 354,839/353,440/468,126 ms，并行 468,126 ms；provider token/成本 not_measured。结果只限选择样本，不作 benchmark 估计。

## Iteration 12 — 最小性与最终复现门禁

- 13 个 EX 世界 255 子集仅 3 个充分；两个包含极小集合分别保留 A-artifact 或 B-hash 及其他六组，联合删除产生双世界反例。
- 最小平均字节 A=713.769、B=715.769； hitting-set 下界 713.769。每个极小集合各有 1 INVALID_PROOF 和 1 UNRESOLVED，明确语义充分性不等于实现完备性。
- 完成近邻文献核验、理论扩展、两张图及独立视觉通过；final/外部/09 冻结 hash、回放、链接和 secret 检查均通过。
- 独立最终文字一致性审查启动；双 provider、自然框架 actor、生产缺失和更大外部验证仍是未解决投稿门槛。

## Iteration 13 — 成本样本框与元数据修正

- 独立审查指出成本来自 48 个执行世界而非 76 个审计包；报告、图注和 `raw_log_byte_cost.sample_frame` 已明确，更新图再次通过视觉验收。
- 故障 local-proof 4 extraction+12 schema mapping 共 16 个基础设施失败已单列，不再统称 UNRESOLVED。
- direct seconds/token_usage 未测量值由 0.0 改为 null；批次 wall-clock 与 per-sample/provider 成本分开。
- final 顶层/main/crash 统一 round6；crash 原始 v4 版本保存在 `original_protocol_version` 和 metadata note。复现清单随后重建。

## Iteration 14 — 独立一致性复核与复现清单

- 针对成本样本框、故障失败、延迟、零成本字段和协议版本的聚焦复核全部解决，最终无 blocker/major，见 `paper/consistency_review.json`。
- 生成 `results/reproducibility_manifest.json`，记录自写代码、协议、机器结果、外部资产、图表与运行环境的 SHA256 和复现命令。
- `results/delivery_verification.json` 再次通过受控 final、外部、视觉、一致性、冻结文件和 secret 检查；`submission_ready=false` 保持不变，双 provider/自然 actor/更大验证仍未完成。

## Iteration 15 — v4.1 适配器完备性与本地 provider 准备

- 最终错误分解显示 36 个 PF 失败来自 normalizer 未注册 canonical aliases，128 个 grounding 失败主要来自 `final_submission.path` 丢失。新建 v4.1 包装层，不修改 v4/frozen raw，并用全新 round7 家族验证。
- development local=full=cascade 197/232，rolling 203/240，final 259/304，所有 local infrastructure failures=0；故障 development/final 均 32/32，无此前 16 个基础设施失败。minimal 可识别覆盖仍 100%，wrong-definitive=0。
- 该结果只证明 deterministic identity-spec 的适配完整性，不证明任意 LLM 证明生成；native 42 个过度拒答保留。
- 本地第二 provider 采用 Qwen 0.5B GGUF 开放权重。MLX 安装先后遇到 fsspec 解压和 PyPI 超时，改用轻量 llama.cpp；GGUF 下载和独立推理环境继续进行，未把安装失败写成模型未测。

## Iteration 16 — 真实本地第二 provider 与 direct 审计

- 官方 llama.cpp macOS arm64 b12632 与 Qwen2.5 0.5B/1.5B/3B GGUF 均通过真实 preflight；记录模型和二进制 SHA256、tokenizer token 数及 monotonic latency，不使用或保存 hosted 凭据。
- 同一 12 个公开包上，0.5B/1.5B/3B 正确为 0/12、5/12、4/12，各 6 个 context-limited；1.5B 有 1 个 false compliance，3B 有 1 个 false compliance 和 1 个 false violation。Kimi hosted 在配对 12 个及全部 54 个选择样本上均正确，但不作 provider 排名。
- 交付时发现 v1 latency 对普通生成和 context-limited 含义不同，provider v3 mixed aggregate 标为无效；v4 分离 completed generation、tokenization overhead、context tokenization 和 total client latency，原始调用不改。

## Iteration 17 — 自然 actor 采集校正与 24 条 development

- 旧 v1 将 llama-cli 日志回灌到对话，且 recursion_limit=12 无法容纳必要 7 次模型决策；v2 clean single-turn 解决日志污染并逐运行排他保存。
- v2 smoke 的多 `tool_calls` 正常结束但未完成任务；v2.1 又发现普通工具测试未加载 code.rb、部署目录不一致。上述协议均不作为模型能力证据。
- ordinary_agent_tool_v2 通过真实测试加载、初始失败、精确部署 3 项回归后，运行 4 家族×2 seeds×3 models=24 条 development。0.5B/1.5B/3B 成功 0/8、0/8、2/8；测试和 protected 文件 24/24 未篡改。

## Iteration 18 — 48 条 frozen rolling 与 72 条自然轨迹

- 新增 8 个未用于调参的 Ruby 家族，执行前冻结 spec、actor、client、tool 哈希；48 个 rolling manifest 后验逐一匹配，未重跑 24 条 development。
- rolling 成功：0.5B/1.5B/3B 分别 0/16、0/16、4/16。合计 72 条仅 3B 成功 6/24；31 条 independent test failed、27 条 recursion failure、8 条未修改代码。
- 全部 72 条测试/protected 文件未篡改，35 条最终版本测试绑定、32 条精确部署。3B 只在 sum_even、factorial、flatten_once 成功。按 12 家族做 2,000 次 cluster bootstrap，seeds 不作为独立 families；自然 Pydantic actor 仍 not_measured。

## Iteration 19 — 外部扩展、真实缺失性与确定性回退成本

- 公开外部从 18 扩至 54 个选择样本，覆盖 18 instances、3 runs、6 repositories；独立 VT 28 C/26 V，19 个无真实最终执行，11 个 official true 仍 VT violation。扩展 36/36 第二次只读复核无翻转、无 public gold 泄漏。
- 真实缺失性 v1 混用 OpenHands 消息分母，保留为无效；v2 测量 19/54 无最终执行、SWE 23/649 空 observation、OpenHands 482 个工具结果缺显式 sequence/hash/exit code，但文本可能仍有输出。
- v4.1 cascade public-only 成本测量不执行世界/模型、不读 gold；304 包 decision/status/route 全匹配。确定性 0 模型调用、0 回退 token，full-schema 中位 0.031 ms且 eager compute 对所有包发生。私有方法失败和大小写假不一致版本均保留。

## Iteration 20 — 文献复核、机器门槛与交付验证

- 独立文献复核检查 14 个官方全文和 7 个摘要级工作，补入 Post-Audit Mirage、Procedure without Judgment、PCAA、RuntimeGuard-AI 等；修正 CIF、minimal auditable unit、Histories 三分类、CTD 模式和 PCTC 年份。任何“首次”均不支持。
- `hard_gate_summary.json` 的 9 项限定 pilot 实验/文献门槛为 true，`icml_ready=false` 保持。当前结论、扩展报告、负结果、registry 与交接已更新。
- `delivery_verification.json` 通过：48 个 rolling manifest 与冻结 hash 一致、72 个 model-task 键唯一、round6 final hash 未变、成本分量精确、外部 canary 无泄漏、常见 secret pattern 为 0。独立文本—机器一致性审查随后进行，未据此宣称 ICML-ready。

## Iteration 21 — 独立一致性通过并冻结复现交付

- 独立只读一致性审查逐项核对受控 correctness、provider 风险分母、latency 分解、自然 actor 阶段、外部复核范围、真实缺失性、确定性成本、旧 final、理论和文献，未发现 material inconsistency 或 unsupported claim，结果存 `paper/consistency_review_2026-11-23.json`。
- 复现清单保留 round6 历史版本，新增硬门槛代码/协议/结果/文献/模型与 llama.cpp 二进制哈希；`--verify` 只重算完整性，不重跑模型或世界。
- registry 最终状态为 `pilot_experimental_gates_complete_submission_not_ready`；复现完成不改变 checker、总体外部效度、自然 Pydantic 和 hosted 成本的开放状态。
