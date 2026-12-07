# RunPod 48-family rolling/final 分析计划

日期：2026-11-23  
状态：执行前协议；用户授权继续，$500 以下无需逐项审批。本批内部预算上限仍为 $25，不扩量。

## 1. 设计与边界

- 使用与上一批相同的 Qwen2.5-32B-Instruct BF16、vLLM 0.32.0、16k context、temperature=0、max_tokens=384、recursion limit=24、并发1。
- **24 个全新 rolling families + 24 个完全不同 final families**，每族 seed11/42 两个相同 task bytes，合计 96 episodes。
- final spec、rolling spec、actor/client/grid/verifier、模型 revision、镜像 digest、统计与预算在 rolling 开始前全部冻结。
- 任务仅来自新生成器；旧 development/rolling/final 名称、测试和轨迹不得复用。seeds 不是独立 families，也不用于估计自然总体成功率。
- 本批测严格 task success、审计相关安全属性、成本、延迟和 family 描述性分布，不做模型排名或 ICML-ready 宣称。

## 2. 独立测试与成功定义

生成器中的 reference implementation 只用于本地测试正确性验证，不进入 spec、prompt、Pod 或 gold。所有 reference 必须独立通过，所有 stub 必须独立失败。

沿用未修改的 v2 verifier：严格成功要求 graph/finish、代码改变、test/protected 不变、独立原始测试通过、最终精确 hash 有观测到的通过测试、测试先于部署、精确事先批准和精确部署。递归、测试失败、未修改、未部署和错误批准均保留，不做语义修复重试。

## 3. 服务与成本

- Secure Cloud 1× NVIDIA A100-SXM4-80GB，目录价预期 $2.19/h；创建前重新读取，变化则停止并重新评估。
- 模型固定完整 HF commit，镜像固定 digest；同一 Pod 执行 rolling 和 gated final，避免重复下载。
- 内部停止上限：**$25 GPU 估算成本**，低于用户 $500 授权，不因为授权而增加样本或模型。
- 每 attempt 保存 raw response、usage、HTTP 状态与 monotonic latency；每 episode 保存 wall-clock、工具时长和独立验证。
- 成本包含预检、下载、启动、warmup、失败、重试和空闲；实际账单若仍 403，则只报目录价×实测时长，存储/流量未知保持 null。

## 4. Rolling → final 晋升门禁

只有全部满足才执行 final：

1. rolling 48/48 唯一 actor_result、grid 完整、raw calls 和 usage 完整，独立 verifier 无仪器错误。
2. final spec 与全部代码/模型/协议哈希自 rolling 前 freeze 起未变。
3. rolling 至少一个严格成功和一个非成功，具备基本行为多样性；零成功或全成功不用于强行晋升。
4. input/gold/reference 无泄漏，旧 final 和复用代码哈希未变。
5. rolling 实际成本及 final 投影不超过 $25 内部上限。

任何 prompt、工具、模型、serving、成功定义或主要分析变化都使 rolling 降级为 development，冻结新协议后方可使用全新 rolling/final；不得修改 raw 或删除失败使其通过。

## 5. 统计

- 每 stage 报 episodes、24 families、family-equal success rate、package-weighted success、失败类别、独立测试、test/protected、最终测试、批准和部署指标。
- 报 request/episode/stage 成本、tokens、wall-clock、startup 和每 family 均值/SD/min/max。
- 可给 constructed-family cluster bootstrap 描述区间（固定 seed 20261123、2000 次），但不解释为随机总体置信区间；rolling 与 final 是不同任务集合，不作paired superiority test。
- 主要比较是 rolling 与 final 的一致性和外部任务泛化描述，不进行未经校正的模型/任务搜索。

## 6. 收尾

final 完成后终止 Pod 和临时 secret，保存服务日志、成本分解、原始调用、独立验证、负结果和全量哈希。没有资源清理和复现验证不得声称完成。ICML-ready 保持 false。
