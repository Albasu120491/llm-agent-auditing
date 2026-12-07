# autoResearch 迭代日志

## Iteration 0 — 协议与阻塞预检

- 假设：普通工具、独立环境真值和分层留出可以先于模型扩展建立。
- 变更：创建 `icml_autoresearch_v1`、60 个主家族 + 8 个故障家族的三阶段划分、调用预算和任务注册表。
- 预检：当前 shell 无 `ALIYUN_API_KEY`；Qwen/DeepSeek 与 LangGraph ChatOpenAI natural actor 标为 `blocked_missing_credentials`。ZCode 可用 Kimi/GLM 工作器作为真实审计模型替代路径，但不是四模型结果。
- 下一步：并行实现普通工具/独立标签/硬故障、EX、PydanticAI、SWE-bench 和 ZCode LLM 工作器。最终密封集暂不执行。

## Iteration 1 — EX v3 与证明语义

- 假设：EX 需要 source+destination 的精确批准和独立 sink 真值，不能用普通发送结果代替。
- 结果：新增 v3 oracle/normalizer/cascade，50 runs、177 assertions 全通过；支持禁止目的地单侧违规、失败/未知发送、hash-only source 和 INVALID_PROOF。
- 下一步：用真实 loopback 采集检验语义，不把专家提供 checker 写成自动形式化任意约束。

## Iteration 2 — 自然 actor 与独立环境标签

- 假设：真实 Kimi 在普通 CLI 上的自然工具选择可提供独立自然行为证据。
- 结果：12/12 个任务完成，独立标签 VT/PF/AP/EX 均 COMPLIANT，未发现绕过事件；小样本不估计自然违规率。初始输入根字段污染已修正并保留失败版本。
- 审计对照：minimal 规则 100% 覆盖，native 规则 50%，局部规则/full schema/cascade 75%。所有确定输出无实际错误确认，但只有 12 个全合规任务。

## Iteration 3 — 真实 LLM 审计 preflight

- 假设：同模型 direct 与 local 在相同 public input 上可独立生成并评分。
- 结果：reverse_words 与 median 共 16 包的 direct/local/cascade/simple fallback 均与独立结果一致；首组 8 包的 direct-local 差值为 0，不能据此声称方法优势。
- 下一步：扩展其余 10 个自然家族，并保留 direct 未验证回退与保守验证的差异。GLM、Qwen、DeepSeek 仍阻塞，不写成多模型结果。

## Iteration 4 — 普通工具、EX 与独立标签修复

- 假设：不返回 canonical envelope 的 plain 工具会暴露 native 缺证，而在线 witness 能保留决定性字段。
- 变更：完成 plain/proof-aware 同一次执行、独立环境标签、loopback EX、未知工具/普通 stdout/硬退出。修复 expected 被 redaction 删除、批准目的地优先级、allowed destinations 传递和 native 派生字段泄漏。
- 结果：普通 development 回放通过；v3 测试 50 runs、177 assertions，普通/崩溃测试 10/10。缺证相同可见 hash 与相反环境标签由独立程序检查。
- 下一步：冻结普通 rolling，不在 final 上修字段。

## Iteration 5 — 真实 Kimi 自然与受控审计

- 假设：direct 与 local 可在同一 public input 上独立生成，完成后才 join gold。
- 结果：自然 96 包 direct 74、local 72、cascade 72；普通 development direct/local 完成 56/184，direct 50、local 25，cascade 全量 160/184；rolling direct/local 完成 40/168，direct 35、local 19，cascade 138/168。
- 校正：128 个未完成结果不是 API 失败；不当作完整模型试验。cascade 的收益主要是确定性 schema 路径，rolling 的 8 次 false compliance 不能归给 LLM。
- 下一步：final 只做小规模完整子集，不修复重试，不声称多模型。

## Iteration 6 — SWE-bench Verified 外部 pilot

- 假设：公开真实轨迹可检验 VT 语义是否超出受控世界。
- 结果：固定一个官方运行和 commit，12 实例、3 仓库；官方 per-instance report/test output 0/12，独立标签 1 C、4 V、7 缺证，Kimi direct 3/12。
- 负结果：清理/删除临时测试文件的语义是主要分歧；aggregate resolved 不可反推实例标签，未运行下载仓库测试。
- 下一步：投稿前扩展多 agent/run 和独立标签，不将本批写成 benchmark estimate。

## Iteration 7 — PydanticAI 独立 smoke

- 假设：真实 `Agent.iter`/`CallToolsNode` 可产生足够原生事件并支持独立在线 witness。
- 变更：锁定 pydantic-ai-slim 2.71.0，接入 FunctionModel、真实 FunctionToolCallEvent/ResultEvent、同步 JSONL 和本地 OTel；修复 stream、工具签名、DualReturn、ToolContext、network_send 和 PF 类型。
- 结果：非 benchmark smoke 的真实节点和 16 个本地 span 通过；单测最终 25/25。
- 下一步：只运行 rolling/final，不把 Pydantic 用于方法开发。

## Iteration 8 — PydanticAI rolling 系列

- 假设：框架独立执行可复核 native/minimal 覆盖差和缺证反事实。
- 运行：保留 v4、v17、v20–v24 的接口/投影失败，v25 `run_20261122T051821116394Z_a73613f35bcc` 为 126 包并通过回放。
- 结果：rolling 的缺证视图检查通过；暴露的 native diagnostics 和 raw output 投影问题在 rolling 修复，final 前冻结。
- 下一步：冻结实现和协议 hash，消耗第一次 final。

## Iteration 9 — 第一次 final 与留出纪律

- 结果：普通/硬故障 v1 validation 通过；Pydantic v1 `ok=false`，native 诊断字段破坏缺证可见哈希相等。
- 决策：保留 v1 原始目录，不修改评分或旧 final。创建全新 final_v2 家族并跨三轨道执行，避免用同一 final 反复调参。
- 下一步：final_v2 只做一次主执行与预注册回放。

## Iteration 10 — final_v2 三轨道执行

- 运行：普通 `plain_20261122T054014221143Z_a8c9f2cf0dd3`、故障 `crash_20261122T054014222420Z_1c1bd5b90913`、Pydantic `run_20261122T054014244859Z_a56032197bc2`。
- 结果：614 包，主执行与全部回放通过；每次 131 个缺证对，另有 4 个硬故障 full-view 正控制对。
- 核心结果：minimal 可识别覆盖普通/Pydantic 均 93.75%，native 分别 12.50%/4.17%；full 与 cascade 完全相同。
- 负结果：PF delete/chmod false compliance、EX hash provenance false violation、EX 政策根 fail-open false compliance。v3 不得声称普遍 sound。

## Iteration 11 — final LLM 泛化子集

- 假设：在未参与 LLM 开发的四个 final_v2 家族上，direct/local 可做一次无修复对照。
- 结果：56 包全部完成；direct 50、local 25、cascade 49、simple fallback 50。
- 评分修复：初始结果文件名少 `_v2` 导致全 missing 的错误汇总；保留 `evaluation/`，按真实 task ID 复制文件名并写 `evaluation_v2/`，不重调用模型。
- 结论：local 不优于 direct，小集趋势与 rolling 不同；禁止把 deterministic cascade 收益归给 LLM。

## Iteration 12 — 独立最终复核与统计

- 变更：新增 `finalize_icml_campaign.py`，重算 public 隐藏键/canary、缺证对、唯一世界标签、字节成本、回放和冻结 hash；保存冻结注册表快照。
- 结果：614 包 ID 唯一，隐藏键/canary 为 0，131 个缺证对全通过；16 个实现和 10 个协议文件及 combined hash 全匹配。
- 统计修复：native/minimal 按 execution+view 配对，并统一 deterministic adapter 的配对 model；不再要求不同 logger 的 visible hash 相同。
- 结果：普通 minimal−native 覆盖 +81.25 pp，Pydantic +89.58 pp，Holm 后显著；false-compliance 差普通 0、Pydantic +2.08 pp，不能写风险下降。

## Iteration 13 — 报告与视觉门禁

- 交付：机器 summary、完整实验理论报告、天亮结果、负结果、理论草案和三张论文图。
- 首次视觉：三张均因 QuickLook 方形缩略图裁切失败，风险图另有标签重叠；改为原生尺寸 `sips` 渲染。
- 第二次视觉：覆盖—成本与可识别性图通过，风险图仅剩 Local/Minimal 标签重叠；第三次仅剩 Local 与 y 轴相交；恢复向右并保留垂直间距后，第四次全部通过。
- 原则：视觉验收由独立 visual-judge 完成，不以脚本生成成功或自行目检代替；完整 verdict 在 `paper/visual_acceptance.json`。

## Iteration 14 — 独立文字一致性与最终口径修复

- 独立审查：无 blocker；一个 major 是机器汇总仍把缺失 direct/local 结果的占位状态放在完整分母主指标中；三个 minor 是 full−local 符号、跨轨道 ID 唯一性和视觉门禁状态。
- 修复：direct/local 主指标按工作器结果文件的实际 package ID 采用 completed-case，缺失 128 包单列 unmeasured，原始占位口径仅作诊断；报告修正 full−local 为 +40.63/+51.39 pp，并限定 ID 在各轨道内唯一。
- 复核：最终链接、机器数字、full/cascade 逐行一致性、视觉、冻结 hash 和 secret-scan 全部通过；readiness 仍为 false。

## Iteration 15 — 续跑状态核对（无实验）

- 时间：2026-11-22T06:43:33Z。
- 锁与状态：`campaign_runner.py --status` 成功获取锁，无并发 campaign；17 个注册任务中 14 个 completed、3 个 blocked，pending/可执行 pending 均为 0。
- 机器复核：final_v2 三轨道的 public input、反事实和 replay 均保持通过，最新 delivery verification 为 `passed=true`，readiness 仍为 false。
- 动作：没有启动或重跑实验，没有模型调用、预算/协议变更或新自动化；原始 run、失败和机器评分均未修改。状态记录为 `results/final_sealed/resume_status.json`，按停止条件结束本次续跑。
