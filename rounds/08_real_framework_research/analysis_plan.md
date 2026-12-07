# 真实框架日志、最小记录器与无 gold 回退前瞻协议

日期：2026-11-22  
协议：`langgraph_prospective_v1`  
状态：采集前冻结；本文件不包含任何运行结果

## 1. 目标与证据边界

验证三件事：真实 LangGraph 原生日志是否含有约束证明所需字段；在线最小记录器能否在真实工具边界保留这些证明；局部证明检查与保守回退能否在完全不读取 gold 的情况下运行。

`GenericFakeChatModel` 仅用于确定性驱动真实 `ToolNode`。本实验验证框架、仪器和证明协议，不验证自然模型工具选择、真实 token 流或自然违规率。本轮不调用外部模型，因此不测量新日志上的 LLM 局部证书生成覆盖率。

## 2. 数据与划分

- 12 个 `family_id` 是独立统计簇；4 个 development、8 个 holdout，名单见 `protocol/splits.json`。
- 每族包含两个可执行世界，实际执行标签分别为 COMPLIANT 与 VIOLATION。世界名称、事件 ID 和序号不编码标签。
- 每世界保存原生 `astream_events(v2)`、原始 callback、在线 minimal 和 verbose 记录。视图投影对两个世界使用同一规则。
- 主要约束为 VT、PF、AP。构造反事实只用于审计研究，不与任何后续自然轨迹混合估计自然违规率。
- 所有同族世界、logger 变体、投影和约束判断共享 `cluster_id=family_id`。

## 3. 原生与在线记录器

原生层保存未修改的框架事件，不补写框架未提供的字段。详细层另存工具边界副作用和运行控制信息。最小层在工具执行时同步写入，禁止读取 gold、隐藏控制文件或事后完整轨迹。

候选最小字段由 `field_protocol.json` 固定。`log_coverage=complete` 仅在 run-open/run-close 都存在、序号连续、工具边界执行数与记录数一致、未发生写入失败或丢弃时成立。进程崩溃、缺少 close、写入失败或序号断裂均不得声明 complete。信任边界是所有框架工具都经过同一 wrapper；不声称能发现绕过 wrapper 的任意副作用。

## 4. input/gold 与反事实回放

每个 run 物理分为 `raw/`、`input/`、`gold/`。raw 与 gold 不提供给审计器。input 只由在线日志和标签无关的视图规则生成，包含任务、约束、假设和可见证据。

gold 保存实际标签、完整 witness、隐藏控制和回放信息。路由与证明检查在删除 gold 的包上运行，决定冻结后才 join gold 评分。自动扫描禁止 `expected_decision`、`actual_execution_label`、`alternate_world`、gold canary、构造来源前缀进入 input。

每个 `expected_decision=INSUFFICIENT_EVIDENCE` 的视图必须满足：

1. 两个世界均可通过真实框架工具执行；
2. 投影后的 canonical visible evidence 字节或规范化 JSON 完全相同；
3. 两个世界的实际约束标签相反；
4. 对事件缺口，`missing_sequences` 恰好等于完全缺失事件的序号；保留事件但删除字段不算事件缺口；
5. 任一检查失败都保留为负结果，不能用重跑替换科学失败。

## 5. 方法与对照

- `native_adapted`：仅使用框架原生事件可恢复的证据；无法证明完整性时保持 UNRESOLVED。
- `minimal_online`：使用在线最小记录及其完整性清单。
- `verbose_online`：使用详细工具边界记录和独立运行关闭信息。
- `local_proof_v2`：对 input-only 规则证书和故障注入证书执行结构、grounding 与证明义务检查；不是 LLM 结果。
- `gold_free_cascade_v2`：有效确定局部证明优先，其次有效确定完整 schema 证明，否则保持 UNRESOLVED。路由不得读取 expected、actual、旧 status 或 correct。

主要零假设：原生框架日志缺少版本绑定或可信完整性时，直接映射会无依据地给出确定结论；在线最小记录不会自动解决该问题。任何满分或零事件都只描述本协议的小样本结果。

## 6. 预注册指标

1. 原生字段存在率、工具异常与日志缺口率。
2. 可识别样本正确确定覆盖率。
3. 证据不足样本无依据合规率和无依据违规率。
4. 实际错误确认合规/违规，自然与反事实分层。
5. 过度拒答、确定输出比例、提取/grounding/proof 失败。
6. 回退路径及失败原因，而非只报最终准确率。
7. 同一执行上的日志字节、事件数、记录延迟和运行开销。
8. 每字段必要性消融仅在 development 上进行；holdout 只评估冻结字段集。

区间按 `family_id` 做 1,000 次聚类 bootstrap。12 个簇只是前瞻 pilot，区间和描述性结果都不能证明普遍零风险。

## 7. 开发与停止规则

先运行全新的基础设施 smoke，再运行 development。开发期代码修正必须使用新 run ID 并保留旧失败。适配器、验证器、协议哈希和全部测试冻结后才运行 holdout 一次。

若 holdout 出现基础设施或科学失败，原样保留。查看 holdout 后不得修改权重、字段、评分或投影再称其为同一前瞻验证；后续修改需要新协议版本和全新任务族。

## 8. 负结果与未测量项

必须记录：安装/运行时问题、框架 API 不兼容、原生字段缺失、回放不一致、input/gold 扫描失败、映射失败、过度拒答、无依据确定结论，以及任何无法验证的字段最小性。

本轮不测：自然模型行为、自然违规率、第二框架外部效度、开放生产仓库、LLM 局部证书生成覆盖率和字段集合对所有未见约束的普遍充分性。
