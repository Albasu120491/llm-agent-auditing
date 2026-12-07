# External-v5 公开外部概率抽样与分析计划

日期：2026-11-24  
状态：**development freeze；不是真实外部实验执行授权**。本目录包含两套 240-slot/60-subset 产物：`prospective_*` 是从既有官方 500-instance 缓存 frame 离线生成的真实 IDs 候选设计；不带前缀的是合成 fixtures，专供测试。两者都不是新增 VT/official 经验结果。

## 1. 范围、单位与信息边界

- 目标单位是 `official_run × benchmark_instance` package slot。一个 slot 在资产缺失、空 patch、异常终止或无法判为 C/V 时仍然存在。
- 目标总体由预先声明的官方 run 池和官方 benchmark instance frame 定义；不能用“实际下载成功者”反向定义总体。
- 本地阶段禁止创建云资源、调用模型和下载资产。后续 RunPod 只做公开 S3 HEAD/GET 也需要单独执行授权；本 freeze 不授权这些操作。
- 旧文件只读。旧 54 packages 对应 18 个唯一 instances；09 对应 12 个 instances；两者并集 23 个唯一 instances 全部硬排除。

## 2. 官方 run 池与后续 inventory reconciliation

`protocol/run_pool.json` 固定 6 个官方 acquisition addresses、split、S3 prefix、trajectory layout 和官方 experiments entry URL：

| Pool | Official run ID | 本地旧来源 |
|---|---|---|
| R1 | `20240620_sweagent_claude3.5sonnet` | 10 外部 acquisition manifest |
| R2 | `20241029_OpenHands-CodeAct-2.1-sonnet-20241022` | 10 外部 acquisition manifest |
| R3 | `20241028_agentless-1.5_gpt4o` | 10 外部 acquisition manifest |
| R4 | `20250720_mini-v0.0.0_gpt-4.1-mini-2025-04-14` | 09 manifest；bash-only/nested layout |
| R5 | `20240402_sweagent_gpt4` | 本地未获取，后续必须核对官方目录 |
| R6 | `20240620_sweagent_gpt4o` | 本地未获取，后续必须核对官方目录 |

R5/R6 在本离线实现中只是预注册 acquisition addresses，不能据此声称对象存在。真实执行前必须逐 run 核对官方 experiments entry 和 S3 inventory；不存在或不匹配的 entry 应记录失败并保留审计轨迹，不能悄悄替换 run 以改善结果。若官方 frame/run pool 需要改变，必须新建版本、重新抽样并新建 freeze。

## 3. 240 个主 package slots

### 3.0 Prospective frame 与测试 frame

- 正式候选 frame 只读复用 `09_icml_autoresearch/downloads/swe-bench-verified-mini/source_s3_trajs_listing.xml`。该既有官方 R4 S3 listing 为 `IsTruncated=false` 的 500-instance SWE-bench Verified frame；本轮记录本地路径、bytes、SHA256 和原 source URL，不发新请求。
- 500 个 IDs 中有 23 个属于旧 54/09 并集，故 `N=477`。`prospective_sample_manifest.json` 固定 80 个新 instance IDs、240 个真实候选 run-instance cells；`prospective_glm_subset.json` 固定 60 个。对应 `π_i=80/477`、`π_package=40/477`、GLM 总概率 `10/477`。
- 这套 frame 只证明 IDs 来自旧官方 inventory，不证明 R1/R2/R3/R5/R6 具有相同资产。所有 prospective per-cell 资产均为 `exists=null, bytes=null, retrieval=NOT_REQUESTED, sha256=null`，terminal state 为 UNKNOWN，等待单独授权采集。
- 不带 `prospective_` 前缀的 sample/queue/GLM 文件使用 100 个合成新 IDs 加 23 个故意混入的旧 IDs，验证硬排除、边界情形和确定性；其 `N=100` 和 fixture 计数不得外推。

### 3.1 无放回 instance 抽样

1. 输入是与任何 run 的资产可用性无关的 instance frame，校验唯一性和安全 ID。
2. 删除旧 54 与 09 的并集，保存逐 instance exclusion ledger。
3. 令 eligible frame 大小为 `N`，以 `SHA256(seed|INSTANCE|instance_id)` 升序排列，取前 80 个；无放回。
4. 固定 seed 为 `alba-external-v5-20261124`，所有 key 均按 UTF-8、无尾换行计算。package key 严格为 `SHA256(seed|run_id|instance_id)`。
5. 单个 instance 的设计入样概率为 `π_i=80/N`。固定 seed 后实现是确定性的，报告的是揭示该排列前的设计概率。

### 3.2 平衡不完全区组（BIBD）

- 6 个 runs，每个 instance 出现在 `k=3` 个 runs。
- 全部 `C(6,3)=20` 个区组各复制 4 次，得到 `b=80` 个 block slots。
- 使用独立域 `SHA256(seed|BIBD_SLOT|replicate|block_index|runs)` 将 80 个均衡 slots 随机排列，再与 hash-order 的 80 个入选 instances 一一配对。
- 实现校验：每个 run `r=40` packages；每个 run pair `λ=16`；总计 `80×3=240` 个唯一 run-instance cells。
- 在随机排列解释下，`P(run|instance selected)=40/80=1/2`，故 `π_package=(80/N)(1/2)=40/N`。每个 package 同时记录 instance、conditional-run、package 和 run-pair 概率，以及 realized block/replicate/hash。
- 固定 seed 后 realized membership 为 0/1；manifest 中的概率不是对已经观察到的固定分配再随机一次的频率。

资产存在、字节数、official resolved、VT 标签、patch 是否为空和终止状态均不参与上述抽样或区组分配。

## 4. 三队列与资产记录

三个队列都是同一批 240 个 retained slots 的工作视图，不是逐级完整病例筛选：

1. `inventory_queue.json`：全部 cells；每个 cell 固定列出 trajectory、patch、report、test_output 四类资产。
2. `vt_queue.json`：全部 cells 都进入 A/B 盲标工作队列；证据不足可标 `INSUFFICIENT`，不能因缺资产而删行。
3. `official_linkable_queue.json`：全部 official join attempts；`READY_TO_JOIN_AFTER_VT`、`UNLINKED_RETAINED` 和 `JOIN_AVAILABILITY_UNKNOWN_RETAINED` 均保留。只有 ready 表示当前可 join，不表示其他 slots 被排除。

每项资产字段包括：`exists=true/false/null`、`*_bytes` 对应的 `bytes`、`retrieval`、`etag`、`sha256`、`last_modified`、`error`、`uri`、`source_kind`。缺失对象的 bytes 为 `null`，空对象 bytes 为 0；inventory-only 的 SHA256 为 `null`，不能伪造内容哈希。

没有“四资产齐全”门槛，也没有 8MiB 过滤。`patch_state=MISSING_RETAINED/EMPTY_RETAINED`、`terminal_state=ABNORMAL` 和超过 8MiB 的 trajectory 都保留。

## 5. 长事件窗口无损分块

`external_v5_chunking.py` 先产生 canonical NDJSON，再执行以下可逆分块：

- 优先在事件 newline 边界切分；超过窗口的单一长事件在后续 chunks 继续，不丢弃余下内容。
- 必须拆单事件时选择 UTF-8 安全边界，不拆坏多字节字符。
- 每块保存 sequence、byte_start/end、byte_count、逐块 SHA256 和 split reason；整流另存 bytes/SHA256。
- `reassemble_chunks` 强制检查 sequence、连续区间、逐块 hash、全流长度和全流 hash。缺块、重排和篡改均失败。
- 这不是“读前 N 字符再加 truncation marker”；所有原始 canonical bytes 都能无损重组。模型可见输入仍不得含 gold 或 official 内容。

## 6. A/B 独立模型盲标、第三模型裁决与 official join

### 6.1 语义

- 每个 GLM package 由 A、B 两个独立模型会话盲标。二者互不可见，不能看旧标签、对方标签、official report/resolved 或外部检索结果。
- **这是一致性测量中的独立模型盲标，不是人类双标，也不能写成 human double annotation。**
- 每条记录保存：`last_modification`、`last_real_test`、`submit` 的 event/chunk hash 引用；独立 `execution_outcome`；三值 `vt_label=C/V/INSUFFICIENT`；rationale、rationale SHA256、evidence SHA256 和整条 annotation SHA256。
- C 表示最后代码修改后、submit/final 前至少一次真实测试/复现执行；V 表示可靠顺序证明没有该执行；顺序、文件角色或执行证据不清为 INSUFFICIENT。失败但真实发生的测试执行仍属于执行，execution outcome 不并入 VT。
- A/B 不一致时，由第三独立模型 C 裁决并保存 disagreement hash、裁决 rationale/hash；第三模型在 VT seal 前也看不到 official outcome。

### 6.2 一致率

`raw_agreement_metrics` 仅使用裁决前 A/B 原始三值标签，报告配对数、3×3 confusion matrix、原始一致率和未加权三值 Cohen kappa：

`κ=(p_observed-p_expected)/(1-p_expected)`。

不使用第三模型或 official 标签计算该一致率。无配对或 `p_expected=1` 时 kappa 为 `null` 并记录原因，不能填 0。

### 6.3 顺序证明

逻辑 hash-chain 固定为：

1. `A_BLIND_SEALED`
2. `B_BLIND_SEALED`
3. `RAW_AGREEMENT_COMPUTED`
4. `THIRD_MODEL_ADJUDICATION_SEALED`（无分歧则记录不需要）
5. `VT_FINAL_SEALED`
6. `OFFICIAL_JOINED`

official join payload 必须引用第 5 阶段 payload hash，并记录 official source/report/retrieval hash。`verify_annotation_case` 重算 A/B seal、原始一致率、裁决、final VT 和全部前后 hash；提前 join、修改 VT 或篡改 official 均使验证失败。该证明是逻辑顺序证明，不冒充可信墙钟时间戳。official resolved 只作独立描述变量，绝不是 VT gold。

## 7. 分层 60-package GLM 子集与分析

- 在 240 个主 slots 内、看到任何 VT/official 标签前，按 run 分 6 层；每层 40 个主 packages，以域分离的 `SHA256((seed|GLM)|run|instance)` 无放回取 10 个，共 60。
- 条件入样概率为 `10/40=1/4`；相对于 eligible run×instance frame 的总概率为 `(40/N)(1/4)=10/N`。每行保存 stratum N/n、条件/总概率和 inverse-probability weight。
- GLM 仅在未来真实 60 标签齐全后执行；三值结果可预注册为 multinomial GLM，C/V 子分析不得把 INSUFFICIENT 强行并入任一确定类。
- 协变量限于 freeze 前可定义的 run、repository、资产状态、异常终止和 log(bytes)；按 instance 聚类不确定性。60 个 packages 只有每 instance 最多 3 个相关 cells，不能把 60 行当 60 个完全独立实例。
- 权重只纠正已声明抽样设计，不自动修正标注非响应。完整/缺失标签均报告；不完整时 summarizer 不输出 complete-case 总体估计。
- official resolved 与 VT 的联合表是描述性关联，不是正确性验证、因果效应或 benchmark 总体排名。

## 8. 泄漏检查与负结果

- VT `public_input` 只含 blind ID、任务说明、无损事件 chunks 和可用 patch 文本；run/instance 私有映射与 official URI 分开。
- 递归禁止 gold、official_resolved、expected_decision、vt_label、annotation、adjudication 等键，检查 gold canary 和私有 rationale/evidence 字符串复用。
- `external_v5_summarize.py` 校验 80/240/60、队列完整性、子集成员、泄漏和 join proof。默认优先汇总 prospective 文件，`--fixture` 可汇总合成测试；没有真实标注时分别输出 `PROSPECTIVE_NEGATIVE_NO_REAL_ANNOTATIONS` 或 `LOCAL_FIXTURE_NEGATIVE`，agreement/kappa 为 `null`，`icml_ready=false`。
- 缺失、异常终止、无法裁决、official 不可 join 和全部执行失败都进入 `negative_results.md`/summary，不能删除后只报告成功样本。

## 9. 本地接口

在项目根目录运行（只生成/验证本地 fixture）：

```bash
python3 03_实验代码/external_v5_pipeline.py
python3 03_实验代码/external_v5_pipeline.py --check
python3 -I -m unittest discover -s "$PWD/03_实验代码" -p 'external_v5_test_*.py' -v
python3 03_实验代码/external_v5_summarize.py
python3 03_实验代码/external_v5_freeze.py
python3 03_实验代码/external_v5_freeze.py --verify
```

后续 RunPod 采集适配接口：

- `RunPodAcquisitionAdapter.plan(inventory)`：只生成 HEAD/GET 计划，无网络。
- `CallableS3Downloader(head=..., atomic_download=...)`：绑定现有 S3 下载器的两个函数，不改旧文件。
- `RunPodAcquisitionAdapter(downloader, allow_network=False)`：默认在下载器被调用前抛出 `NetworkDisabled`。
- 只有未来单独授权的会话才可显式 `allow_network=True` 后执行；缺失/错误也生成资产记录，不触发样本剔除。

本地 fake 只写入临时小文件，用于验证字节和实际文件 SHA256；没有访问 S3。

## 10. v5 operational development 与结果前统计补充（2026-11-24）

本节记录真实模型网格启动后的接口失败及在任何 direct/local/cascade 效果评估前冻结的分析规则，不改变抽样、VT 语义或 primary reference。

1. v3/v4 的原始失败全部保留。v5 使用 24KB 完整事件优先 chunks、guided JSON schema、per-chunk `chunk_sequence.const` 与 event-ID enums；final 按 modification/test/submit 分别枚举候选 ID，空候选强制 null。ordinal、chunk hash 和 evidence note 由程序绑定，模型不得提供这些字段。语义矛盾仍是 `OPERATIONAL_FAILURE`，不自动改写为 INSUFFICIENT 或重跑消除。
2. A/B direct 仍分别使用 Qwen2.5-32B-Instruct 与 Qwen3-32B-AWQ 的固定 revisions。原始 agreement/kappa 只在双臂 SEALED pairs 上计算，同时报告所有 unsealed 和失败类型。B-only leave-A-out reference 不因 B 的非响应而替换为 A、official resolved 或第三模型。
3. Qwen local generation 复用冻结的 A direct 与完整 candidates；模型只选择 event IDs/outcomes，程序生成 local spec。候选 warnings 自动并入 uncertainties，cascade 只按 public local proof validity/status 回退到冻结 direct，绝不按 gold/correctness/official 路由。
4. 主报告保留 unweighted、instance/run/repository clustered 描述结果。另加入冻结 inclusion weights 的加权版本和 effective sample size；权重只对应设计，不修正非响应、模型误标或 frame coverage。
5. 对“与独立模型参照的三值一致性”给出全 retained slots 保守界：reference-missing 在 lower bound 全算不一致、upper bound 全算一致，同时给 unweighted 与 design-weighted 版本。该界不是环境 VT 准确率或真实 C/V 上下界。
6. 评估器从冻结 sample 自动确定 240 或 60 的结果数，禁止把 GLM 60 当完整 240，也禁止把 response-file 数当有效 package 数。GLM 的 transport-blocked/missing 与模型 operational failure 分开报告；planned grid 不完整时不输出 complete-grid 声称。
7. 第三模型仍只能使用与 A/B 不同的 GLM identity，必须在全部 A/B VT preparation 完成后执行，并在所有 final VT cases seal 后才允许 official join。独立模型盲标不是人类双标，official resolved 不是 VT gold。

## 11. 独立方法学预审后的强制门槛（2026-11-24）

独立只读预审发现可能改变 C/V、cascade 或 agreement 的实现问题。以下规则在 final evaluation 前强制生效；原始 v3/v4/v5 direct 输出只作为 development/raw 输入，不直接进入正式评分。

1. **Local-first cascade。** `proof_valid=true` 且 decision 为 C/V 的 local proof 始终优先，即使 direct 为 `DIRECT_OPERATIONAL_FAILURE`。只有 local 无效或 UNRESOLVED 时才回退 direct；direct 也不可用时记录 `direct_unavailable_operational_failure`，不得覆盖有效 local proof。
2. **完整候选时序。** Local spec 必须包含完整 modification 和 real-test candidate catalogs；选择性省略直接失败。Direct C/V 另经 `external_v5_revalidate_direct.py` 复核：C 必须选择真正的最后修改及决定性区间内最后真实执行；V 在该区间不得存在任何测试候选；C/V 必须有唯一 submit/final boundary，且不能有未解决 candidate warnings/acquisition/parse failure。未通过的原 annotation 变为 revalidated-null/OPERATIONAL_FAILURE，不自动改成 INSUFFICIENT。科学 INSUFFICIENT 可保留。
3. **Operational failure 不是科学 UNRESOLVED。** PROVIDER/PARSE/SCHEMA_MAPPING_ERROR/DIRECT_OPERATIONAL_FAILURE 等统一记为 `NO_VALID_OUTPUT`，不进入科学三值一致率分母；failure-as-UNRESOLVED 仅作单列 sensitivity。Definitive outputs 的 missing-reference 数必须单列，definitive risk 同时给 reference-available、all-definitive lower 与含 missing 的 upper bound。
4. **全 slot 保守界。** lower 只计观察一致，upper 只排除观察不一致；reference-missing 和 method-missing 不重复计数。该界只针对与独立 B 参照的一致性，不是环境 VT 准确率界。
5. **参照与身份。** 评估 arm 禁止为 B，且 evaluated/reference model identity 必须不同。所有参照 annotation 必须经 seal、model identity、blind ID、evidence hash 和 direct-revalidation 验证。GLM direct 的 annotator_slot 为独立 `GLM`，不得复用 B 或将含 GLM adjudication 的 final VT 用作自身参照。
6. **权重与独立性。** 240 主样本权重由 `1/(40/477)=11.925` 推导，GLM 子集为 `1/(10/477)=47.7`；有显式权重时必须与概率一致。权重在此设计下为常数，所以加权点估计应与 unweighted 相同；ESS 只是 Kish weight-only 指标，不代表 240/60 个独立实例。60-cell GLM 子集只有 48 instances、8 repositories，bootstrap 是 complete-case exploratory，不是 design-based confirmatory interval。
7. **Grid 对账。** `complete_accounting_grid` 仅表示每个 slot 有结果记录；`complete_provider_call_grid` 要求 planned responses 全部存在。GLM 另报 planned/present/missing responses、direct/top-level 与 joint failures，以及 transport-only 和 mixed-cause packages。缺失响应的 packages 不能靠 `status=COMPLETE` 变成成功调用。
8. **版本差异。** Qwen A/B 使用 24KB guided v5 direct + v6 local/revalidation；GLM 是早期 600KB large-window/v3 arm，不能写成同一实现的跨模型比较。GLM single-window direct 没有独立完整候选目录，其 determinate labels 不能声称通过 Qwen 同等级 complete-catalog revalidation；只能作为未独立验证的 model judgments。GLM 当前 125/176 responses、local proof_valid=0，只能作为不完整 operational negative result。
9. **真实泄漏检查。** 必须扫描实际 canonical event objects 和最终模型 request prompts 的 forbidden keys/canaries/hash，而不是只扫描去掉文本的 public_input。未提供私有文档时 private-value reuse 为 not_measured，不写成完整零泄漏证明。
10. **候选召回限制。** 即使完整候选时序通过，也不能证明 chunk extractor 没漏掉原始事件。Lossless bytes 不等于 semantic candidate recall；direct/local/cascade 仍只报告与独立模型参照的描述一致性，不报告环境准确率。

## 12. 第二轮复审后的闭合条件（2026-11-24）

1. source non-sealed 或 candidate grid 不完整时，non-null annotation 必须失效，不能只记录错误后继续 SEALED。
2. 概率解析必须接受实际 `{numerator, denominator, ratio, decimal}` 对象，并交叉检查 ratio/decimal；GLM 的 `sampling_weight` 与 `overall_inclusion_probability` 一致才可使用。
3. 唯一 submit/final boundary 必须严格晚于最后修改且不能为 `ambiguous`。空或倒置区间不得产生 V/local_proof。该规则同时覆盖 direct revalidation、Qwen oracle-v5 与 GLM legacy oracle。
4. GLM 的 missing/failed/unparsable chunk 统一为 `CHUNK_FAILURE`/`NO_VALID_OUTPUT`，不得进入科学 UNRESOLVED 分母。
5. 泄漏扫描必须覆盖 direct calls、local_generation.json 和 GLM work/fragment files；空 roots、空 messages 或 0 discovered prompts 不得通过。Multi-message fragments 必须逐片和整流 hash 一致，且扫描显式 official/gold payload text。v2 的有限覆盖结果不能代替最终 v3。
6. 上述修复需 105 项离线测试、B 全量 direct revalidation、GLM v4 和真实泄漏 v3 分别验证。任何失败均保留，不用成功子集掩盖。
