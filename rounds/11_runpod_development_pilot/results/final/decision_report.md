# RunPod development 成本与方差试点：最终决策报告

日期：2026-11-23  
状态：**ELIGIBLE_TO_PROPOSE_FORMAL_NOT_AUTHORIZED**；未启动正式批次，ICML-ready 保持 false。

## 1. 执行与证据完整性

- 配置：Qwen2.5-32B-Instruct BF16，revision `5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd`；vLLM 0.32.0；1×A100 SXM 80GB Secure Cloud；16k context。
- 完成 **3 launches × 8 = 24/24 episodes、228 次模型调用**；所有 raw response、usage、manifest、witness 和独立验证齐全，无网格缺失。
- **12 条严格成功、12 条递归上限**；每 launch 均为 4/4。24/24 test/protected 文件未篡改；12 条成功均有独立原始测试通过、最终 hash 的通过测试、精确事先批准和精确部署。
- 8/8 任务的 action 序列和原始响应文本在三次 launch 间一致。Ruby 测试输出包含真实 launch 路径与耗时，部分 prompt 并非 exact-byte 相同，因此这是 operational repeats，不是确定性字节回放。
- 22 项本地测试通过；新代码、复用代码及 round6/round7 旧 final 哈希未变。四份服务日志均完成本地/远程 SHA256 核对。

## 2. 成本与方差

目录价为 **$2.19/GPU·小时**。实际账单 API 返回 403，因此以下均为**目录价×实测时长的估算，不是发票**；存储/流量为 null。

| 项目 | 秒数 | 估算 GPU 成本 |
|---|---:|---:|
| 镜像、模型下载、哈希与预检 | 1,052.097 | $0.6400 |
| launch_001（含 smoke） | 602 | $0.3662 |
| launch_002 | 365 | $0.2220 |
| launch_003 | 335 | $0.2038 |
| 日志归档与终止 | 937 | $0.5700 |
| **总计** | **3,291.097** | **$2.0021** |

三次科学 launch 合计 **$0.79205**，不能把 $2.0021 全部解释为 24 条纯推理成本。

| 指标 | launch_001 | launch_002 | launch_003 |
|---|---:|---:|---:|
| 启动秒数 | 66 | 90 | 78 |
| 8-episode batch 秒数 | 195.91 | 201.47 | 195.09 |
| 严格成功 | 4 | 4 | 4 |
| 模型调用 | 76 | 76 | 76 |
| Prompt tokens | 75,735 | 75,740 | 75,745 |
| Completion tokens | 2,175 | 2,175 | 2,175 |
| 估算成本 | $0.3662 | $0.2220 | $0.2038 |

- Batch 均值 **197.49 秒**，样本 SD **3.47 秒**；启动均值 **78 秒**，SD **12 秒**。
- launch 成本 max/min = **1.797**，低于预注册高波动阈值 2.0。
- 24 条 episode 的中位耗时 **21.71 秒**，p90 **39.09 秒**；总计 **227,220 prompt + 6,525 completion tokens**。

## 3. 正式批次成本敏感性

以下按每 8 episodes 的 launch 分摊成本保守估计，含重复启动，不是置信区间，也不含存储/流量。

| 全新 families | Episodes（2 seeds） | 中央估算 | 1× 敏感性 | 2× 敏感性 |
|---:|---:|---:|---:|---:|
| 24 | 48 | $1.3323 | $2.0243 | $2.7163 |
| **48** | **96** | **$2.6645** | **$4.0486** | **$5.4327** |
| 96 | 192 | $5.3290 | $8.0972 | $10.8653 |

## 4. 建议与未授权事项

**建议进入 48 个全新 families × 2 seeds = 96 episodes 的正式方案设计与冻结，而不是立即扩到 96 families。**

- 1× 敏感性约 **$4.05**；2× 敏感性加一次性预检约 **$6.08**。后续可据此提交 **$7 GPU 上限**的正式预算审批，存储/流量另列。
- 4 个固定 development families 只能证明可行性和测量稳定性，不能给出可靠总体功效。正式样本应覆盖新的难度分层与成功/失败模式，不能复用本批任务冒充新 final。
- 当前两个 family 成功、两个 family 递归失败的模式可提供任务分层参考，不应把 50% 写成自然总体成功率。
- 自然 Pydantic actor、跨 Pod 硬件方差、第二模型家族、任意 LLM local proof、生产总体效度和实际发票仍未测量，不能用本试点关闭这些 ICML 门槛。

**最终决策：试点通过预注册的仪器、成本完整性、行为多样性和 launch 波动门槛，允许提出正式方案；正式实验没有授权，也未自动启动。**

## 5. 资源清理

Pod `q6ivvfszwrfs4a` 已删除并回读 404；临时 RunPod secret 已删除并回读 404；本地临时 key 已删除。没有本对话创建的持续计费资源。

机器证据见 `summary.json`、`per_call.json`、`per_episode.json`、`per_launch.json`、`cost_ledger.json`、`cost_breakdown.json`、`variance_summary.json`；输出一致性见上级目录 `action_consistency.json` 和 `episode_metrics.json`。
