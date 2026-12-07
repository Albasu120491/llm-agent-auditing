# External-v5 当前负结果与未完成事项

日期：2026-11-24

## 历史本地阶段（已 supersede 的范围说明）

最初本地阶段只实现并测试第一方 Python 框架和合成 fixtures；`results/local_test_verification.json` 中 27/27 测试和 `results/acquisition_runner_test.json` 的中断恢复测试均未访问真实 S3、未调用模型。合成 fixture 的 ETag、bytes、terminal state、VT 标签和频率从未作为外部实证结果。

## 真实采集后的负结果（新增）

- 已对冻结的 960 个公开 S3 动作全部留下记录：557 个对象下载成功，403 个地址 HEAD 返回 404，传输错误为 0。557 个下载对象均有实际文件 SHA256，合计 1,065,560,153 bytes；16 个对象超过 8MiB 并保留。
- 240/240 package slots 和三个队列均保留，没有因缺失、空 patch、异常终止或大小而替换样本。
- 只有 200/240 packages 下载到 trajectory；119/240 下载到 patch/report/test_output；119/240 四资产齐全。**不得用 119 个完整病例替代 240 个设计分母。**
- R6 `20240620_sweagent_gpt4o` 的 160 个动作全部 404，实时 prefix listing 也没有 keys/subprefix。固定官方 commit 的目录中没有这个精确 run ID，而存在不同日期的 `20240728_sweagent_gpt4o`。按协议不事后替换 run；R6 的 40 个 slots 保留为 acquisition-unavailable。
- R4 mini-run 只有 trajectory；实时/缓存证据显示官方 `logs/` prefix 为空，不能将原计划的 `logs/<instance>/...` 404 解释为模型没有执行或没有 patch。R5 的 40 个 sampled `logs/<instance>/` 布局也未提供 patch/report/test_output。
- R3 有 3 个非 trajectory 资产缺失；这些实例仍保留，不以其他实例补齐。

详细解释见 `results/acquisition_reconciliation.md` 和远程 reconciliation ledger。原始 404 记录不被 reconciliation 覆盖。

## 采集完成时尚未取得的结果（历史状态；最终补齐结果见下文）

1. 当时尚无真实 A/B 独立模型盲标、第三模型裁决或 official join；最终已完成 39 个双臂 sealed pairs 和 seal 后 official join，无 disagreement 因此第三裁决为 0。κ=`null` 的原因是 `CHANCE_AGREEMENT_ONE`，不是未测量，也不是 0；独立模型盲标不是人类双标。
2. 最终仍没有完整 240-package VT 标签总体：A/B revalidation 后分别只有 106/46 个 sealed 且全部 INSUFFICIENT，只有 39 个双臂 pairs。200 个有 trajectory 的 packages 可进入解析；其余 slots 保留缺失状态，不能删除或伪造 C/V。
3. GLM 60-package 描述性评估和设计权重敏感性已完成，但没有 identifiable C/V pairs，权重不解决非响应、模型误标或 frame coverage，不能形成总体效果估计。
4. Direct/local/cascade 外部评估已完成，但所有效果差值和 ICC 均为 `null`；只能报告 operational negative result、缺失率和保守界，不能声称审计器外部有效。
5. 仍没有生产总体、全局 checker soundness 或 ICML-ready 结论。R6 的预注册地址失配和 R4/R5 的资产覆盖限制必须进入论文局限性。

## 已知设计与测量限制

- SHA256 抽样是可复现的伪随机设计实现；概率采用随机排列解释，固定 seed 后 realized membership 不再是随机事件。
- 三队列避免完整病例筛选，但不能消除官方 frame 的覆盖误差，也不能假设缺失完全随机。
- INSUFFICIENT 是合法三值结果，不应为追求 C/V 一致率而删除。模型间一致不等于标签正确，第三模型裁决也不等于人类金标准。
- official resolved 与 agent 最终版本是否经过真实测试是不同变量；二者不一致不是自动的数据错误。
- 无损 chunking 只保证 canonical bytes 可重组，不保证第三方轨迹格式语义已正确解析；解析失败须保留并标为证据不足。
- acquisition adapter 的网络默认拒绝不是操作系统级网络审计证明；真实执行以逐资产 ledger 为准。

## 本地测试环境说明

系统 `/usr/bin/python3` 指向未安装命令行开发者工具的 Xcode stub。测试改用项目已有 CPython 3.11.18 的绝对路径，并在读取下载数据时使用 `-I` 隔离模式；未安装依赖、未修改系统 Xcode 配置。

## 盲标 development 失败与修复（新增）

- 240/240 blind-input packages 已构建：24,288 events、137,118,814 canonical bytes，全部 reassembly 通过、泄漏发现 0。40 个 R6 slots 为 `ACQUISITION_MISSING`，不是 VT violation。
- annotation-v1 的首个真实 smoke 两个 chunk 分别返回 markdown-fenced JSON 和截断 JSON，最终为 `OPERATIONAL_FAILURE`、`vt_label=null`；没有 synthesis，也未伪造 INSUFFICIENT。
- annotation-v2 改为 compact unfenced JSON 并将 chunk 输出预算从 768 提至 1536 tokens。相同首个 smoke package 的 2 chunks + synthesis 全部通过，最终为 C，最后修改/真实测试/submit 的引用顺序经独立 hash 校验。该 smoke 只证明 operational feasibility，不证明其余 239 包标注正确。
- Qwen3 默认 thinking 和一次错误的 vLLM 参数名均属于 serving development 问题；错误启动未产生科学标注。B 臂在科学调用前固定 `--default-chat-template-kwargs '{"enable_thinking":false}'`。
- A/B 全量标注、第三模型裁决、agreement/kappa 和 official join 仍以最终机器结果为准；v1/v2 smoke 不计入 240-package agreement 分母。

## v2 语义字段错误与网格中止（新增）

- annotation-v2 的 B smoke 虽然返回 C 并通过 seal，但 `last_modification` 指向 submit evt_00000025，rationale 实际说明最后修改为 evt_00000022。这证明 hash/schema 完整不等于语义字段正确。
- 在扩展到全量前已停止 v2 A 网格 4 个进程，保存 `ABORTED.json` 和全部 raw；v2 结果不进入最终 agreement。
- annotation-v3 增加事件类型与顺序校验：C 必须有明确修改和真实执行，且修改序号 < 测试序号 < submit 序号；last_modification 不得指向 submit/test，V 不得与决定性区间真实执行矛盾。v3 使用新的 smoke、freeze 和输出目录。

## v3 高失败率与主动停止（2026-11-24）

- v3 网格扩展后出现系统性 operational/schema 失败。停止时快照为：A 92 个 complete records，其中 15 SEALED、77 OPERATIONAL_FAILURE；B 222 个 complete records，其中 34 SEALED、188 OPERATIONAL_FAILURE。complete 不能解释为有效标注，v3 不进入最终 agreement。
- 失败审计显示：B 的 chunk reference 键错误 256 次；另有大量 reference/hash/ordinal 不绑定、截断 JSON、无效最终标签和错误事件类型。字节级无损 chunking 仍会把单个事件跨片，要求模型手抄 ordinal/chunk_sha256 也放大了接口错误。
- 已停止全部 v3 annotation worker，未停止模型服务；raw responses、部分 complete records、两个已完成但高失败率的 B shard summaries 均保留。没有以重跑、人工修补或成功子集替换这些失败记录。
- v4 是新的 development 版本，不修改 v3 freeze/raw。它使用完整事件优先的 24KB chunks、vLLM guided JSON schema，并由程序按 public event catalog 绑定 ordinal/chunk_sha256；模型只返回 event_id。冲突的跨片 execution outcomes 合并为 UNKNOWN，final outcome 必须与选中的 real-test candidate 一致。
- v4 的 5 项新离线测试和 2 项 annotation-pipeline 回归测试通过，真实 HTTP/模型调用均为 0。真实 A/B smoke 和正式网格仍须单独通过，离线测试不构成外部效度证据。
- 远端实际执行的 `/workspace/external_v5_blind_inputs/vt_queue.json` 与本地 protocol 副本 SHA256 不同；v4 freeze 在远端绑定实际执行队列，不能用本地副本冒充输入一致性。

## v4 smoke 通过但早期网格再次停止（2026-11-24）

- v4 A/B smoke 使用同一 79KB、4-chunk package，两臂均为 5 次 `ok/stop` 调用并 SEALED；引用均为 evt_00000022（修改）、evt_00000023（真实测试）、evt_00000025（submit），顺序和 outcome 校验通过。这只证明 operational feasibility。
- v4 正式网格的早期失败表明静态 schema 仍允许不存在的 event_id：A 一例把 `UNKNOWN` 用作 ID。停止时 A 为 3 complete/1 SEALED/2 failed，B 为 5 complete/4 SEALED/1 failed，共 143 次调用；另有 final 修改—测试顺序错误和 last_real_test 角色错误。所有 v4 formal raw 保留且不计入最终 agreement。
- v5 新增 per-chunk `chunk_sequence.const` 和 event_id enum，final 按 modification/test/submit 分别枚举候选 ID，无候选时强制 null。6 项 v5 测试、5 项 v4 回归和 2 项 pipeline 测试通过；真实 smoke/正式网格仍另作门槛。
- v5 A/B smoke 均正常完成并 SEALED：每臂 1 package、4 chunks、5 次调用，全部 `finish_reason=stop`，无 HTTP/provider/schema 错误或重试。A 为 24,288 prompt + 952 completion = 25,240 tokens；B 为 25,025 + 1,226 = 26,251 tokens。该 smoke 不进入正式 agreement 分母。
- Qwen local-generation v5 同样只让模型选择 event_id/outcome，由程序生成完整 spec，且候选 warnings 自动并入 uncertainties。4 项 guided local-spec 测试和 6 项原始 oracle 回归通过；真实 direct/local/cascade 尚未因此获得任何外部效果结论。

## 独立方法学预审发现的阻断问题（2026-11-24）

- 原实现可能在 direct operational failure 时覆盖有效 local proof，且允许从候选子集构造看似完整的 C/V 时序。修复后 local proof 始终优先；local spec 必须包含完整候选目录，direct C/V 另经 complete-catalog revalidation，不能通过原 annotation 直接晋级。
- 原评估把 PROVIDER/PARSE/DIRECT_OPERATIONAL_FAILURE 等 UNRESOLVED 与科学 INSUFFICIENT 混算，可能把失败当正确。修复后统一为 `NO_VALID_OUTPUT`，科学一致率与 failure-as-UNRESOLVED sensitivity 分开；definitive missing-reference 和 risk 上下界单列。
- 原 GLM `complete_result_grid=true` 只表示 60 个 accounting records，并不代表 planned calls 完整。新 v3 sealer 明确 `complete_accounting_grid=true`、`complete_provider_call_grid=false`，125/176 responses、51 missing；direct/top-level failures=41，joint operational-failure packages=54。19 个 missing-response packages 分为 6 个 transport-only 和 13 个 mixed-cause；另有 2 个 failed/http_error responses present，不计入 missing。v1/v2 历史文件保留。
- 240 主 manifest 没有 `sampling_weight` 字段，评估器必须从 `package_inclusion_probability=40/477` 推导 11.925，不能运行时崩溃或随意填权重。参照 annotation 还必须验证 seal、模型身份、evidence hash 和 direct revalidation；禁止 B 自参照和 GLM 自身 final VT 自参照。
- 原零泄漏报告没有覆盖实际 canonical bytes/final prompts。修正后的 v2 实际扫描覆盖 240/24,288/137,118,814 和 9,735 个 requests，findings=0、prompt hash 失配=0；v1 将 response_format 契约键误判为证据的 10,252 个 findings 已明确标为 scanner false positives，不是实际泄漏。private-value reuse 未提供私有文档，仍为 not_measured。
- GLM 使用早期 600KB/v3 大窗口实现，不是 Qwen 的 24KB guided v5/v6 同实现臂。其 single-window direct 没有独立完整候选目录，determinate labels 只能视为未独立验证的 model judgments；125/176 responses、local proof_valid=0，只能作为不完整 operational negative result。
- 在上述问题修复前，Qwen local 全网格没有启动，A/B preparation/第三裁决/official join 暂停。更新后的 97 项离线测试通过；真实 direct revalidation 和 final evaluation 仍需单独通过，不能据此提前声称 ICML-ready。
- 真实 `BLIND_021dcac90881808549e41d55` revalidation smoke 中，A/B 原始 annotation 都是 sealed C，但两臂均被判为 `OPERATIONAL_FAILURE`：存在未解决 candidate warnings，且 latest modification 与 decisive-interval test 都是 ambiguous event kind。该结果证明 sealed/hash 合法不能替代完整时序证据，原 C 不会进入正式参照或 agreement。

## 第二轮复审边界修复（2026-11-24）

- 修复 source non-sealed/candidate 不完整时 non-null annotation 仍可能 SEALED 的 fail-open；现在统一置 null，并有回归测试。
- 真实 `package_inclusion_probability`/`overall_inclusion_probability` 是 numerator/denominator/ratio/decimal 对象，不再按字符串 Fraction 解析；GLM 显式 weight 也与 overall probability 交叉验证。
- C/V 现在要求唯一 submit/final boundary 严格晚于最后修改且不能为 ambiguous；inverted submit 不再产生 V/local_proof。该检查同时应用到 Qwen oracle-v5 与 GLM legacy oracle。
- GLM multi-window 的 missing/failed/unparsable chunks 改为 `CHUNK_FAILURE`，不再记为科学 UNRESOLVED；评估器也将其排除为 NO_VALID_OUTPUT。
- 真实泄漏 v3 覆盖 direct calls、local_generation.json、GLM work/fragment files，拒绝空 roots/messages/空发现通过，并验证 fragment reassembly/hash 和显式 official/gold text markers。v2 的 0 findings 只代表有限覆盖，不能作为最终完整性证明。
- 第二轮修复后的 105 项离线测试全部通过；B revalidation、GLM v4 和真实泄漏 v3 的真实结果另计，不由测试数量推断。

## Qwen local-generation v6 smoke 与网格（2026-11-24）

- 第一版 1536-token local spec 因 `finish_reason=length` 被截断，改为 4096-token 新 freeze，旧 raw 保留。4096 smoke 在 2179 tokens 正常停止，guided JSON 有效，但模型仅返回 42/47 modification IDs，遗漏 evt_00000044–48，完整目录校验仍判 PARSE；这不是长度问题，不能放行 local proof。
- 正式全网格按原“失败保留、不要求 local 优效”执行，任何 PARSE/PROVIDER/SCHEMA_MAPPING_ERROR/DIRECT_CHUNK_INCOMPLETE 都保留并回退 direct，不把失败改写成 proof。超过 16,384-token context 的请求也保留为 HTTP 400，不截断输入。
- **历史进度快照（非最终结果）：** 当时最近一次成功读取为 172/240：68 科学 U、70 PARSE、28 PROVIDER、5 SCHEMA_MAPPING_ERROR、1 DIRECT_CHUNK_INCOMPLETE，全部 UNRESOLVED。RunPod MCP 随后出现连续 fetch failed，不能据此宣称完成或失败；最终 240/240 只以合法 shard summaries 和 `results/qwen_evaluation_summary.json` 为准。

## B 全量 revalidation 的负结果（2026-11-24）

- B 原始 240 packages 为 63 C、46 INSUFFICIENT、131 operational failure。完整候选复核后仅 46 SEALED，且全部为 INSUFFICIENT；194 为 OPERATIONAL_FAILURE，**没有任何 C/V 被接受**。所有 63 个原始 C 均被拒绝。
- 拒绝原因包括：131 source/candidate operational invalid、62 unresolved warnings、45 完整决定性区间没有真实执行、29 非唯一边界、21 非最新修改、7 submit 顺序错误、5 ambiguous test、3 ambiguous latest modification（各项可重叠）。
- 因此 B-only reference 没有 identifiable C/V pairs，外部 ICC、false-C/V 或准确率提升均不可定义。不能把 NO_VALID_OUTPUT 当 UNRESOLVED 制造一致率，只能报告 U agreement、missingness、NO_VALID_OUTPUT 和全 slot 保守界。

## GLM 描述性评估的限制（2026-11-24）

- 在 GLM 60 子集上，B revalidated reference 为 13 U、47 missing。Direct/cascade 只有 2 个 paired reference，local 只有 1 个；identifiable_n=0，ICC 和 direct/local/cascade differences 全部为 null。
- Direct/cascade 的 correct_rate=1.0 仅来自 2 个 U rows，local 的 1.0 仅来自 1 个 U row，不能解释为有效率或 cascade 提升。Direct/cascade 全 slot lower=2/60，local lower=1/60，upper 均为 1；definitive risk upper=1（6 个 COMPLIANT 全部缺参照）。
- GLM direct 有 41 个 DIRECT_OPERATIONAL_FAILURE；local 有 54 个 NO_VALID_OUTPUT（20 CHUNK_FAILURE、11 PARSE、22 SCHEMA_MAPPING_ERROR、1 PROVIDER）。endpoint-reported cost $7.11636804 为已知调用成本，不是发票。

## A/B revalidation 与 official join（2026-11-24）

- A 原始为 53 C、2 V、106 U、79 failure；复核后为 106 SEALED（全部 U）、134 failure，所有原始 C/V 被拒绝。B 为 46 SEALED（全部 U）、194 failure，所有原始 C 被拒绝。A/B 均无 identifiable C/V pairs，外部 ICC/准确率提升不可定义。
- 39 个双臂 sealed pairs 全部为 U，raw agreement=1.0，但 chance_agreement=1.0，κ=null（CHANCE_AGREEMENT_ONE）。disagreement=0，按冻结规则不需要第三模型裁决，未调用 GLM adjudicator。
- 39 个 final VT cases 在 seal 后 official join：resolved=True 9、False 17、null/unlinked 13。Final VT 全部 U；official resolved 只作描述，不是 VT gold 或环境准确率。
- A direct：7,432 calls、44,571,886 tokens、46 usage missing、87,205,742.278 ms latency；B direct：7,432 calls、44,625,093 tokens、53 usage missing、42,149,275.762 ms latency。两者 endpoint cost 均不可用时保持 null。

## 事后 last-step 一致性补充（2026-11-24）

- 为覆盖初始计划中的 α/last-step 描述项，对 39 个已封存 A/B cases 做了不读取 official、0 模型调用的事后补充；不修改冻结标签、不触发第三裁决，也不作为新的确认性终点。
- 三值标签 raw agreement=39/39，但 nominal Krippendorff α=`null`（`CHANCE_AGREEMENT_ONE`）。Joint last-step 含 null 的完全一致仅 12/39，27/39 分歧；六引用均非 null 的 9 对中只有 5 对一致。Execution outcome 一致 16/39，分歧 23/39；last_modification、last_real_test、submit 分歧分别为 24、8、3。故“100% 标签一致”绝不能解释为步骤证据一致或标注可靠。
- 结果位于 `results/annotation_agreement_supplement.json`，SHA256=`5d9108335784f8fe332b3d18de9d570d0ad5509c0b882f57eb9c5c2e1a31c4bd`。长 base64 手工复制导致的两个无效/失配本地版本分别保留为 `annotation_agreement_supplement_failed_transfer.json` 和 `annotation_agreement_supplement_failed_reassembly.json`；最终文件经分段 hash 和整包 hash 验收，失败版本不进入分析。
