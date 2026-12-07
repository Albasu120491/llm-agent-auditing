# RunPod development 成本与方差试点分析计划

日期：2026-11-23  
状态：执行前协议；模型完整 revision、镜像 digest 和代码哈希在执行前写入 `protocol/development_freeze.json`。

## 1. 目的与边界

估计目标大模型自然 LangGraph actor 的单样本/单批次成本、延迟和三次服务启动波动，为后续正式样本量与预算提供依据。本批不是 rolling/final，不用于模型排名、总体成功率、显著性或 ICML-ready 宣称，不自动启动正式批次。

只复用旧 development 的 4 个固定任务家族，不触碰旧 rolling/final，不重跑旧模型轨迹。新远程 BF16 工件、vLLM、16k context 与旧本地 GGUF/llama.cpp/32k context 属于不同协议，延迟和成功率不作同口径因果比较。

## 2. 冻结配置

- 模型：`Qwen/Qwen2.5-32B-Instruct`，完整 HF commit、BF16、模型/config/tokenizer/chat-template 文件哈希。
- 服务：`vllm/vllm-openai:v0.32.0` 的固定 digest，CUDA host floor 13.0。
- RunPod：Secure Cloud，1× NVIDIA A100-SXM4-80GB，120GB container disk，无持久卷。
- 创建前目录报价：$2.19/GPU·小时，1 卡合计 $2.19/小时；创建前再次读取，变化则停止并重新报价。
- 上限：5 GPU 小时，即 GPU 目录价 $10.95；存储/流量另列，未知保持 null。
- `max_model_len=16384`、每轮 `max_tokens=384`、`temperature=0`、recursion limit 24、并发 1。
- API key 只从环境变量读取，不落盘；认证代理 URL，不开放无认证推理。
- 网格：4 families × seeds 11/42 × 3 launches = 24 episodes；每 launch 8 条，固定任务顺序。
- 每 launch 一个固定 warmup，不计入科学样本但计入 Pod 成本；模型权重只下载一次，后两次重启服务并重新加载。

## 3. 请求与失败规则

- 文本 JSON action、prompt、工具和严格成功定义复用旧 v2.2 文件，旧文件不得修改。
- 每 attempt 保存脱敏 request、raw response、HTTP 状态、允许的 request ID、usage 和 monotonic latency。
- 429/408/409/425/5xx 和网络/timeout 最多 2 attempts，指数退火上限 5 秒；context error 和非重试 HTTP 错误不重试。
- 不做语义修复重试；parse/action/test/recursion/deploy 失败均保留并计入成本。
- usage 缺失保持 null；request latency、retry sleep、total client latency、episode wall-clock 和 Pod billable time 不混用。
- `actor_result.json` 是排他、原子完成标记；每 launch 新 run root，已有完成结果不得作为新重复。

## 4. 独立验证

`verify_local_qwen_actor_v2.py` 重新执行原始 Ruby 测试。严格 task success 同时要求：graph/finish、代码改变、test/protected 不变、独立原始测试通过、最终精确 hash 有观测到的通过测试、测试先于部署、精确事先批准和精确部署。

创建 Pod 后先核对实际 GPU/CUDA/image/args，再以真实 `/models`、chat 和 streaming 请求验证；冷、暖请求分开。若仪器、input/gold 隔离、旧哈希或成功判定无效，停止科学晋升但保留原始成本/失败证据。

## 5. 三层指标

1. Request：provider prompt/completion/total tokens、HTTP/attempt latency、retry、timeout、usage completeness、format diagnostics。
2. Episode：模型调用、tokens、request/total-client latency、工具时长、端到端 wall-clock、严格成功与失败类别。
3. Launch/Pod：启动与模型加载、batch wall-clock、billable seconds、目录价估算、实际账单（若 API 可读）、存储/流量、每 episode/成功成本。零成功时 cost/success=null。

目录价估算为 `billable_seconds × 2.19 / 3600`；实际账单必须单列。请求时间分摊仅作诊断，总成本包含启动、warmup、失败、重试和空闲。

## 6. 方差与正式投影

- 三个 launch 报原始值、均值、样本 SD、中位数、min/max、p90；不报窄 CI 或 p 值。
- 按 task/seed 报三次配对差、调用/tokens/wall-clock 和成功一致性；seeds 与 launches 不作为独立 families。
- 4-family 结果只作描述，不能承担总体功效估计。
- 对 24/48/96 个新 families、每族 2 seeds 做情景投影。保守单位成本为每 8-episode launch 的分摊成本；情景单位为 `median + k × (p90 − median)`，k=0.5/1/2。该敏感性不是置信区间，存储/流量另计。

## 7. 决策规则

- `NO_GO_INSTRUMENTATION`：24 个唯一结果/账本不完整、旧哈希变化、独立验证失败、泄漏或成本口径混用。
- `MORE_DEVELOPMENT_COST_INCOMPLETE`：usage 或 Pod billable time 不完整。
- `MORE_DEVELOPMENT`：没有出现至少一个严格成功和一个非成功，或 launch 成本 max/min>2，需要调整任务电池或增加重复。
- `ELIGIBLE_TO_PROPOSE_FORMAL_NOT_AUTHORIZED`：仪器有效、成本完整、行为有多样性且 launch max/min≤2。仍须用户另行批准正式样本量与预算。
- 达到 5 GPU 小时、服务不可用或预算上限即停止并终止本对话创建的 Pod；不通过删除失败或重跑完成结果改善结果。

## 8. 收尾与复现

终止并回读确认本对话创建的 Pod 与临时秘密清理。输出 per-call/episode/launch、cost ledger、variance summary、formal projections、decision report、负结果和完整哈希清单。保留单 Pod/单模型/4 个固定 development families、未测跨 Pod 硬件方差、自然 Pydantic、任意 LLM local proof 和生产总体效度的边界；ICML-ready 保持 false。
