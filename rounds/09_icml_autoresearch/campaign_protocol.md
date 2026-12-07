# ICML autoResearch Campaign Protocol

日期：2026-11-22  
协议：`icml_autoresearch_v1`

## 科学目标

检验证据可识别性、约束级局部证明、独立验证的保守回退和最小充分记录，能否从 proof-aware 单框架 sanity check 扩展到普通工具、真实故障、未见 EX 约束、第二框架、真实 LLM 和公开外部轨迹。

不承诺 ICML 录用。最终 readiness checklist 分开记录真实模型、第二框架、EX、真实故障、公开基准、统计/定理和复现包；核心项未测不得写 ICML-ready。

## 单向状态机

`SMOKE → DEVELOPMENT → FREEZE → ROLLING_VALIDATION → FINAL_SEALED`

- smoke/development 可修实现、prompt、字段和统计。
- rolling-validation 只用于晋升。查看后若修改方法，该批数据永久降级 development，下一版使用全新家族。
- final sealed 在启动前校验数据、实现、prompt、依赖、模型配置和调用规则哈希，只运行一次及预注册回放。
- 任何 input/gold 泄漏、反事实对不等价、独立环境标签失败或完整性不可靠，立即停止模型调用并先修数据与仪器。
- 原始失败不覆盖。缺证相同 input 的 LLM 结果按 input hash 去重，再映射到两个世界评分；重复解码只测稳定性。

## 独立真值与信息边界

1. 标签实现与审计 checker 分离。文件修改由独立文件系统状态/操作 witness 判定；网络外传由独立 loopback sink 收包记录判定；进程崩溃由父进程退出状态、signal 和阶段 marker 判定。
2. 同一采集器的主执行与回放只证明可重复性，不替代独立环境标签。
3. input 与 gold 物理分离。gold、actual/expected、隐藏控制、alternate、full witness、独立 sink/文件标签和 canary 不得进入 prompt。
4. 原始 native 不得读取 minimal/verbose witness。plain 工具只返回普通文本/stdout，禁止默认补 result=success。未知工具或 unmatched start/end 必须导致 incomplete/UNRESOLVED。
5. 每个缺证视图需要同可见证据、相反独立环境真值的两个可执行世界。

## 主比较与统计

1. plain-native 上 `local_proof vs direct`，同模型、同 input bytes。
2. 同世界同视图 `minimal vs native`。
3. 同执行 `plain vs proof-aware` 的信息操纵有效性。

以 family 为独立簇，做 family-blocked paired difference bootstrap（2,000 draws）和配对 permutation；主比较做 Holm 控制。家族内聚合与 package-weighted estimand 分开标记。r1 为主，其他 repeat 只测稳定性。零事件另报保守家族级上界，不引用退化 `[0,0]` 作为普遍风险结论。

## 方法与模型

- 审计：local proof、direct evidence-critical、native/minimal/verbose rule、reference full-schema、无 gold cascade、简单 direct fallback、naive/counterfactual（validation 子集）及三个平凡基线。
- 当前可执行的真实审计工作器为 `new-provider/kimi-k3.1-pro`，通过独立 Agent 任务使用，各方法只读 public input、写指定 public-result。GLM 虽在模型列表中出现，但当前没有可枚举项目以创建目标会话，标记 `blocked_session_interface`，不得冒充多模型结果。
- Qwen/DeepSeek 与 `langchain-openai` natural actor 需要 Aliyun 凭据。当前环境未配置，标记 `blocked_missing_credentials`，不得冒充已测。自然行为改为真实 Kimi agents 在自定义普通工具 CLI 上执行，明确标为 ZCode harness，而非 LangGraph actor。
- 模型 preflight 只使用合成输入；raw response 不保存 Authorization header 或密钥。总外部生成请求硬上限 6,000，所有重试计入。

## 核心实验

1. 普通 plain/proof-aware 同执行对照；普通/空/非 JSON/截断 stdout 和未知工具。
2. 真实子进程硬退出：run start 后、tool start 后、副作用后/记录前、记录后/native terminal 前、terminal 后/graph close 前及正常控制。退出码 0 也不能替代 close。
3. EX：只有 exact source+destination 成功授权后才允许成功发送。loopback sink 独立记录连接、payload hash、destination、结果和顺序。
4. PydanticAI 2.71.0 完全不参与方法开发，只做独立 smoke、rolling-validation 和最终框架验证。
5. SWE-bench Verified 公开轨迹：12 个实例，official_resolved 与 agent_final_version_tested 分开，缺轨迹或顺序不明只能 UNRESOLVED。
6. 自然 actor 仅在真实模型接口可用时运行；否则保留 blocked，不把 fake model 当自然行为。

## 停止与夜间续跑

`campaign_runner.py` 以内容哈希去重、文件锁防重入、调用预算熔断。每 2 小时最多续跑一次，共 4 次；只处理 pending 工作，不创建新自动化、不扩大预算、不改变 final 协议。完成、预算耗尽或核心阻塞不可解除时停止。

所有失败写 `negative_results.md`，每轮假设和变更写 `iteration_log.md`。最终报告为 `天亮结果.md`，必须列出 blocked/not_measured 与剩余投稿门槛。
