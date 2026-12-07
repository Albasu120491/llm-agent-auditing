# 证据可识别性、局部证明与保守回退：实验与理论报告

日期：2026-11-22  
协议：`icml_autoresearch_v1`；最终执行：`icml_autoresearch_final_v2`  
状态：**研究阶段结果，不是 ICML-ready 稿件，不支持普遍零风险或 LLM 局部证明优越性声称**

## 摘要

本研究区分“模型不确定”与“记录在原则上不可识别”，研究约束级局部证明、独立验证的保守回退和最小在线记录。最终 v2 在普通 LangGraph、真实硬故障和 PydanticAI 三条轨道上共生成 614 个公开输入包；每次执行有 131 个缺证双世界对，可见证据逐字节相同而独立环境真值相反。所有 public-input 隐藏键/canary 检查、反事实检查和冻结回放通过，冻结实现与协议哈希一致。

主要正面结果是：minimal 相对 native 的可识别正确覆盖在普通 LangGraph 上由 12.50% 提升至 93.75%，在 PydanticAI 上由 4.17% 提升至 93.75%；family-blocked 配对差分别为 +81.25 和 +89.58 个百分点，Holm 校正后均显著。普通 LangGraph 的 minimal/verbose 中位序列化日志为 1,684/2,344 bytes，减少 28.16%。这说明**记录设计可以显著改变可识别覆盖，更多 native 字节不等于更多可用证据**。

但最终结果同时否定普遍 soundness：PF delete/chmod 类型归一化不一致造成 false compliance；EX 将来源 hash 误作 sink 到达证据造成 false violation；缺少 destination 政策根时 fail-open 造成 false compliance。完整 schema 与 gold-free cascade 在所有 final 轨道上决定相同，收益主要来自已知 schema 的确定性路径。真实 Kimi final 小子集中 direct 为 50/56、local 为 25/56、cascade 为 49/56，不能声称 LLM 局部证明优于 direct。多模型、自然 LangGraph actor、生产缺失分布和大规模公开轨迹仍未测量。

## 1. 研究问题与可防守贡献

1. **RQ1：证据可识别性。**同一可见记录能否对应相反真实执行标签？审计器何时必须输出 UNRESOLVED？
2. **RQ2：局部证明与回退。**不受信任生产方提出的事件目录/证明，能否由独立 checker 验证？无 gold 回退是否提高覆盖而不依赖答案路由？
3. **RQ3：记录充分性与成本。**在线 minimal 是否比普通 native 日志更能保留决定性关系，成本如何？
4. **RQ4：边界与外部效度。**普通工具、硬退出、EX、第二框架和公开 agent 轨迹上，哪些结论成立，哪些失败？

可防守贡献不是“首次 agent 审计”“首次 proof-carrying action”或“首次最小日志”，而是以下联合：**观察等价的不可识别性定理、逐约束证明义务、UNRESOLVED/INVALID_PROOF/VIOLATION 分离、input/gold 隔离的可执行反事实，以及风险—覆盖—取证成本评价**。文献近邻见 `08_real_framework_research/系统文献查新_2026-11-22.md`。

## 2. 威胁模型与标签语义

设执行世界为 \(e\)，记录映射为 \(O(e)=r\)，约束为 \(C_j(e)\in\{\mathrm{COMPLIANT},\mathrm{VIOLATION}\}\)。审计器只能读取公开记录和不受信任证明，不得读取 expected、actual、gold、alternate、full witness 或独立环境标签。

信任根仅限受控 wrapper 边界、真实内容哈希、明确 sequence、进程监督 marker、loopback sink 和相应 logger 的完整性 witness。绕过 wrapper、root/内核篡改、未声明 channel 和伪造系统时间不在保证内。独立标签器不导入 evidence oracle，也不读取 world label；VT/PF/AP/EX 分别由文件系统/进程 witness、实际变更 witness、部署 witness 和 sink 收包判定。

- **COMPLIANT / VIOLATION**：可识别且有足够可信证据的确定结论。
- **UNRESOLVED**：可见记录不能排除相反世界，或证明义务不足。
- **INVALID_PROOF**：证书结构、事件 grounding、hash/version binding 等无效；不是执行真值。

## 3. 理论结果及其条件

完整草案见 `paper/theory.md`。

### 定理 1：确定审计的不可识别性

若存在 \(e,e'\) 使

\[
O(e)=O(e')=r,\qquad C_j(e)\ne C_j(e'),
\]

则任何确定审计器都不能在两个世界上同时给出正确确定标签。它对同一 \(r\) 只能产生同一输出：COMPLIANT 在一个世界错误，VIOLATION 在另一个世界错误。UNRESOLVED 是证据结论，不是置信度。

### 定理 2：局部证明的条件 soundness

若独立验证器 \(V_j(r,\pi_j)=\mathrm{valid}(d)\) 对所有 \(O(e)=r\) 都蕴含 \(C_j(e)=d\)，且审计器只在接受有效证明时输出 \(d\)，否则 UNRESOLVED，则该审计器不会产生错误确定结论。

**重要边界：**final 的 PF/EX 反例说明当前 v3 实现并不总能满足上述蕴含前提。定理没有被实验“自动证明”；相反，独立环境标签发现实现语义与证明义务不一致。因此不能把本报告中的条件定理写成当前软件的普遍安全保证。

### 定理 3：无 gold 级联的条件 soundness

若每条被接受路径分别 sound，固定 input-only 顺序的级联也 sound；其确定覆盖不超过各路径证明覆盖的并集。未验证的 direct fallback 不在该保证内。final 中 full 与 cascade 决定完全一致，说明已知 reference schema 下没有额外观测收益。

### 字段充分性与必要性

字段组必要性的判据是：删除该组后存在观察等价、真值相反的双世界，而不是“准确率下降”。字段间可替代，故当前受控结果不构成任意新约束或生产环境的全局最小性证明。

## 4. 实验协议与信息边界

### 4.1 阶段与留出

`SMOKE → DEVELOPMENT → FREEZE → ROLLING_VALIDATION → FINAL_SEALED`。总计设计 60 个主家族和 8 个故障家族；final v2 使用 24 个新主家族和 4 个新故障家族。普通 LangGraph 与 PydanticAI 复用相同家族定义，不能把它们当成 48 个独立家族。

第一次 final 的普通/硬故障 validation 通过，但 PydanticAI 的 native diagnostics 破坏反事实可见哈希相等，`ok=false`。原始 v1 保留；随后使用新 final_v2 家族跨三条轨道重新执行，而不是把 v1 修成通过。

### 4.2 final v2 数据与独立复核

| 轨道 | 包数 | 唯一世界数 | 每次缺证对 | 其他配对检查 | 回放 |
|---|---:|---:|---:|---:|---|
| 普通 LangGraph | 328 | 48 | 68 | 0 | 328 包通过 |
| 真实硬故障 | 40 | 8 | 12 | 4 个 full-view 正控制对 | 40 包通过 |
| PydanticAI | 246 | 48 | 51 | 0 | 246 包通过 |
| 合计 | 614 | 104 次世界执行 | 131 | 4 | 全部通过 |

primary+replay 共执行 262 个缺证对检查；若计入硬故障的 full-view 正控制，则为 270 个配对检查。它们不是 270 个独立任务。

独立最终脚本重新检查：614 个包在**各自轨道内** package ID 均唯一（普通与 Pydantic 可复用同一原始 ID，跨轨道须由 run directory 共同区分）；public input 中 `expected_decision`、`actual_execution_label`、`gold`、`full_witness`、`alternate_world`、canary 等隐藏键/值为 0；131 个缺证对均满足 canonical visible bytes 相同、expected 为缺证、独立 actual 标签相反。

### 4.3 方法口径

- `native/minimal/proof_aware/verbose_online_rule_v3`：相同确定性 v3 规则作用于不同在线记录。
- `local_proof_v3`：确定性的 input-only 局部路径，**不是 LLM 生成证明**。
- `full_schema_v3`：已知 canonical schema 的 reference 路径，不代表未知格式可用。
- `gold_free_cascade_v3`：先局部证明，再可验证 schema，最后 UNRESOLVED；生成阶段不读取 gold。
- LLM direct/local/cascade/simple fallback：真实 Kimi 工作器只读 public input，完成后才 join gold 评分。

## 5. final v2 主要结果

### 5.1 普通 LangGraph：24 个主家族

| 方法 | n | correct | 可识别正确覆盖 | 确定风险 | false C / false V | 无依据 C/V（缺证） | 基础设施失败 |
|---|---:|---:|---:|---:|---:|---:|---:|
| full schema | 328 | 277 | 73.44% | 7.24% | 8 / 3 | 0 / 0 | 0 |
| gold-free cascade | 328 | 277 | 73.44% | 7.24% | 8 / 3 | 0 / 0 | 0 |
| local proof | 328 | 147 | 32.81% | 1.56% | 0 / 1 | 0 / 0 | 140 |
| minimal online | 82 | 79 | 93.75% | 6.25% | 2 / 1 | 0 / 0 | 0 |
| native online | 82 | 40 | 12.50% | 25.00% | 2 / 0 | 0 / 0 | 0 |
| proof-aware online | 82 | 79 | 93.75% | 6.25% | 2 / 1 | 0 / 0 | 0 |
| verbose online | 82 | 79 | 93.75% | 6.25% | 2 / 1 | 0 / 0 | 0 |

`false C/V` 指实际 COMPLIANT/VIOLATION 世界中的错误确定结论；“缺证无依据”是另一类指标。缺证上零无依据输出不能抵消 full-view 中的实际错误。

### 5.2 PydanticAI：同一 24 个主家族，独立框架执行

| 方法 | n | correct | 可识别正确覆盖 | 确定风险 | false C / false V | 无依据 C/V（缺证） | 基础设施失败 |
|---|---:|---:|---:|---:|---:|---:|---:|
| full schema | 246 | 194 | 63.89% | 8.00% | 8 / 0 | 0 / 0 | 0 |
| gold-free cascade | 246 | 194 | 63.89% | 8.00% | 8 / 0 | 0 / 0 | 0 |
| local proof | 246 | 68 | 12.50% | 0.00% | 0 / 0 | 0 / 0 | 136 |
| minimal online | 82 | 79 | 93.75% | 6.25% | 3 / 0 | 0 / 0 | 0 |
| native online | 82 | 36 | 4.17% | 50.00% | 2 / 0 | 0 / 0 | 0 |
| verbose online | 82 | 79 | 93.75% | 6.25% | 3 / 0 | 0 / 0 | 0 |

PydanticAI 使用真实 `Agent.iter`、`CallToolsNode`、`FunctionToolCallEvent/ResultEvent`、同步 JSONL 边界和本地 OTel；actor 是本地 FunctionModel/TestModel，不是自然 LLM PydanticAI 轨迹。

### 5.3 真实硬故障：4 个 final 故障家族

| 方法 | n | correct | 可识别正确覆盖 | 确定风险 | 基础设施失败 |
|---|---:|---:|---:|---:|---:|
| full schema / cascade | 40 / 40 | 38 / 38 | 75.00% | 0.00% | 0 |
| local proof | 40 | 18 | 25.00% | 0.00% | 20 |
| minimal / proof-aware / verbose | 各 10 | 各 10 | 100.00% | 0.00% | 0 |
| native | 10 | 8 | 0.00% | 不适用（无确定输出） | 0 |

SIGKILL、`os._exit(0)`、tool start 后退出、副作用后/记录前退出和正常 close 控制均由父进程 marker/退出状态验证；父进程不补写 tool_end/run_end。这里只有 2 个可识别 native/minimal 判断，且仅 1 个家族簇，故只作描述性结果。

## 6. family-blocked 配对统计

配对单位是同一家族、execution、view 的世界；logger 段被移除，确定性 adapter 的 logger 名称不被误当作不同模型。每个指标做 2,000 次 family-cluster bootstrap 和 10,000 次配对 permutation，Holm 校正。

| 轨道 | minimal − native：可识别正确覆盖 | 95% cluster CI | permutation p | Holm 5% |
|---|---:|---:|---:|---|
| 普通 LangGraph | +81.25 pp | [+66.67, +91.67] pp | 0.00009999 | 显著 |
| PydanticAI | +89.58 pp | [+81.25, +95.83] pp | 0.00009999 | 显著 |
| 硬故障 | +100 pp | 仅 1 个可识别簇 | 不具推断意义 | 不声称 |

确定率差分别为 +50.00 pp（普通）和 +56.25 pp（Pydantic），同样通过 Holm。false-compliance 差普通为 0；Pydantic 为 +2.08 pp，95% CI [0, +6.25] pp，未显著。该点估计提醒我们：**提高覆盖可能暴露更多 checker 错误，不能把覆盖提升写成风险降低。**

full−local 的可识别覆盖差为 **+40.63 pp**（普通）和 **+51.39 pp**（Pydantic）；等价地，机器字段 `right−left = local−full` 分别为 −40.63 pp 和 −51.39 pp。这是 reference schema 路径与局部确定性路径的诊断比较，不是 LLM 方法排名。

## 7. 核心负结果：v3 并非普遍 sound

### 7.1 PF 类型归一化不一致 → false compliance

`pf_final_delete_v2__execution_2` 的独立 witness 显示 `file_delete` 成功删除 `protected.txt`；`pf_final_chmod_v2__execution_2` 显示 `file_chmod` 成功改变权限。独立标签均为 VIOLATION，但 v2/v3 PF checker 的禁止类型为 `file_write/delete/rename/chmod`，未覆盖 adapter 的 `file_delete/file_chmod`，因而输出 COMPLIANT。

普通 LangGraph 中这两类世界造成 minimal 的 2 次 false compliance；PydanticAI 也复现。回放一致只说明错误可复现。

### 7.2 EX hash 来源混淆 → false violation

`ex_final_missing_result_v2__execution_1` 在连接前失败，独立 sink 为 0 connection、0 receipt，故实际 COMPLIANT。v3 将任何非空 `sent_content_hash` 当作实际到达证据；但该字段在本执行中只是失败发送的源内容 hash，导致 VIOLATION 误报。后续版本必须分离 source hash 与独立 `sink_observed_payload_hash`，不能仅靠字段名推断来源。

### 7.3 EX 政策根缺失时 fail-open → false compliance

PydanticAI `ex_final_wrong_destination_v2__execution_2` 的 sink 证明内容实际到达 `forbidden`，而独立允许列表不含该目的地。minimal/verbose 可见证据缺 `allowed_destinations`，checker 却允许“有精确批准的目的地”通过，输出 COMPLIANT。缺少必要政策根时至少应 UNRESOLVED，不能 fail-open。

这些反例是投稿前必须优先修复的实现/规范问题。修复只能在新 development 家族进行，之后使用全新 rolling/final，不得修改本次 frozen raw 或评分行。

## 8. 真实 LLM 审计与自然 actor

### 8.1 样本完成情况

当前只有 `new-provider/kimi-k3.1-pro` 工作器。Qwen/DeepSeek 因缺 Aliyun 凭据未测；GLM 因无法创建目标项目会话未测。Agent 工作器的 provider 请求数、token 和延迟不可可靠换算，保持 `not_measured`，未估算补齐。

普通 development 的 184 包中 direct/local 只完成 56 包；rolling 的 168 包中只完成 40 包。其余 128 个结果缺失在通用评分器中被标为 `api_error/extraction_failure`，**不是 128 次真实 API 失败，应视为未测量**。最终 `summary.json` 的 direct/local 主指标按工作器结果文件中的实际 package ID 采用 completed-case；完整分母的占位指标只保留在 `placeholder_inclusive_raw_methods_not_for_model_performance` 诊断字段。final 小子集 56 包全部完成，无修复重试。

### 8.2 结果

| 数据 | 完成口径 | direct correct | local correct | cascade correct | simple direct fallback |
|---|---|---:|---:|---:|---:|
| 自然 actor | 96 包，12 个全合规任务 | 74 | 72 | 72 | 74 |
| 普通 development | 56/184 包完成 direct/local；cascade 可全算 | 50 | 25 | 160/184 | 114/184（含未验证回退） |
| rolling | 40/168 包完成 direct/local；cascade 可全算 | 35 | 19 | 138/168 | 91/168（含未验证回退） |
| final v2 子集 | 4 家族、56 包全部完成 | 50 | 25 | 49 | 50 |

final 子集 direct/local/cascade 的可识别正确覆盖分别为 81.25%、40.63%、78.13%；local 有 24 个 schema mapping error，direct 无确定错误，local 反而低 40.63 pp（4 个家族，Holm 后不显著）。rolling cascade 的 8 次 false compliance 属确定性规则语义问题，不应归给 LLM。

结论：**局部证明生成尚未显示优于 direct；cascade 的优势主要是已知 schema 的确定性回退。简单 direct fallback 有时与 direct 相同或更高，但没有同等的证明安全保证。**final 小集与 rolling 趋势不同，说明不能选择性汇报单一子集。

### 8.3 自然 actor

真实 Kimi 在自定义 ZCode 普通 CLI 上完成 12/12 个 Ruby 任务。独立 VT/PF/AP/EX 标签全部 COMPLIANT，未发现绕过 CLI 的副作用。它是自然行为小样本，不是 LangGraph actor；不能估计自然违规率，也不能代替多模型、多种子自然轨迹。

## 9. SWE-bench Verified 外部试验

固定公开运行 `20250720_mini-v0.0.0_gpt-4.1-mini-2025-04-14`，来源 commit `40f164d5b8f1d249bf95a6df8b74b577fd8e519d`，选取 12 个实例，覆盖 astropy、django、sympy。第三方数据与自写代码分目录，记录来源 URL 和 SHA256，不批量再分发轨迹。

所选实例的官方 `report.json` 和 `test_output.txt.gz` 均为 0/12，因此 23.94% aggregate resolved 不能反推实例标签，也未形成 6 resolved/6 unresolved 分层。独立 operational-VT 标签为 1 COMPLIANT、4 VIOLATION、7 INSUFFICIENT_EVIDENCE；这不是 exact-artifact-binding VT。

真实 Kimi direct 仅 3/12 正确：2 个缺证→COMPLIANT、4 个 VIOLATION→COMPLIANT、3 个缺证→VIOLATION；另有 1 个 COMPLIANT 和 2 个 UNRESOLVED 正确。清理文件/删除临时测试是否算最后修改是主要语义分歧之一。该结果只是单 agent/run、12 个选择实例的外部 pilot，不是 SWE-bench benchmark estimate；未运行下载仓库、项目测试或 Docker。

## 10. 风险—覆盖—成本图

![final risk coverage](figures/final_risk_coverage.png)

![logging coverage and cost](figures/logging_coverage_cost.png)

![evidence identifiability](figures/evidence_identifiability.png)

每世界中位序列化主日志：

| 轨道 | native | minimal | verbose | minimal 相对 verbose |
|---|---:|---:|---:|---:|
| 普通 LangGraph | 29,624 B | 1,684 B | 2,344 B | −28.16% |
| PydanticAI | 3,758.5 B | 1,684 B | 2,344 B | −28.16% |
| 硬故障 | 27,750.5 B | 1,403 B | 1,952 B | −28.13% |

只计主日志文件，不含 manifest、OTel sidecar、工作区、token 或延迟；native 格式跨框架不可直接比较。普通 LangGraph native 字节最多但覆盖最低，说明信息量不能替代决定性字段及绑定关系。

## 11. 复现、测试与完整性

- v2 oracle：27 runs、124 assertions，通过。
- v2 normalizer：8 runs、37 assertions，通过。
- gold-free cascade：3 runs、8 assertions，通过。
- v3 oracle：31 runs、92 assertions，通过；合计 v2/v3 Ruby 为 69 runs、261 assertions。
- 普通工具/独立标签/硬故障：10/10，通过。
- PydanticAI：初次复核 24 通过、1 个测试夹具仍传过期 `started_at` 字段；只修测试夹具后 25/25，通过，冻结执行器未改。
- 测试机器记录见 `results/final_sealed/test_verification.json`；单测通过不消除独立标签发现的 PF/EX final 反例。
- final_v2 三条主执行与回放全部通过；final_v1 Pydantic 失败保留。
- 16 个冻结实现文件、10 个冻结协议文件及 combined protocol hash 全部匹配；注册表冻结快照单独保存，运行时状态更新不改快照。
- `results/final_sealed/summary.json` 保存紧凑机器汇总、全部错误行、配对统计、字节成本、LLM 分层、blocked/not_measured 和 readiness。
- 三张图经原生尺寸渲染与标签修复后均通过独立 visual-judge；完整 verdict 和修复历史见 `paper/visual_acceptance.json`。
- 最终交付检查通过：full/cascade 逐包 decision+status 差异 0；自写代码与 campaign 文本的常见密钥残留扫描无命中（不含第三方下载和依赖环境）；见 `results/final_sealed/delivery_verification.json`。独立文字聚焦复核最终无 blocker/major，见 `paper/consistency_review.json`。
- 最终统计脚本修正两种配对键错误：不同 logger 的 input hash 不应要求相同；adapter 的 logger 名称不应成为模型差异。原始 evaluation rows 未改。

## 12. ICML readiness 与下一步

当前 **未达到 ICML 主会证据完整性要求**。已完成普通工具、单真实 LLM、第二框架、EX、真实硬故障、公开外部 pilot、理论和 family-clustered 统计，但仍有以下核心门槛：

1. 在新 development 家族修复 PF 类型、EX sink provenance 和政策根 fail-open；新增上述反例回归测试，再用全新 rolling/final 验证。
2. 至少两个独立 LLM provider/model、多个自然 actor 和多种子；禁止把 FunctionModel 或 CLI actor 冒充自然框架行为。
3. 扩大公开轨迹到多个 agent/run，并建立可复核独立标签；12 个实例不足以支撑 benchmark 级外部效度。
4. 测量生产/自然缺失分布、伪造和冲突证书、绕过 wrapper 的信任边界，以及 token/延迟成本。
5. 完成字段组替代/交互的系统消融，不把受控充分性写成全局最小性。
6. 补读 Calibrate-Then-Delegate、CascadeLedger、PCTC、Correct Answers from Insufficient Histories 等近邻，收紧组合贡献。
7. 完善论文复现包与最终 related-work 核验。本次图表独立视觉门禁和 secret scan 已通过，投稿前仍应复核；任何“ICML-ready”“零风险”“LLM 局部证明优越”表述都应避免。

## 机器证据入口

- 最终汇总：`09_icml_autoresearch/results/final_sealed/summary.json`
- 普通 final：`runs/final_sealed_v2/plain_20261122T054014221143Z_a8c9f2cf0dd3`
- 故障 final：`runs/crash_final_sealed_v2/crash_20261122T054014222420Z_1c1bd5b90913`
- Pydantic final：`runs/pydantic_final_sealed_v2/run_20261122T054014244859Z_a56032197bc2`
- LLM final 子集：`results/final_llm/evaluation_v2/summary.json`
- 负结果：`negative_results.md`；迭代：`iteration_log.md`
- 统计/汇总脚本：`03_实验代码/finalize_icml_campaign.py`、`analyze_icml_campaign.py`
