# RunPod Qwen32B development 成本与方差试点

日期：2026-11-23  
状态：**24/24 episodes 完成；可提出正式方案，正式批次未授权。ICML-ready=false。**

## 核心结果

- Qwen2.5-32B-Instruct BF16 + vLLM 0.32.0，1×A100 SXM 80GB，3 launches × 8 episodes。
- 228 次调用全部有原始响应和完整 usage；12 条严格成功、12 条递归上限；24/24 test/protected 未篡改。
- 三次启动为 66/90/78 秒；8-episode batch 为 195.91/201.47/195.09 秒；launch 成本 max/min=1.797。
- Pod 创建至删除共 3,291.097 秒，目录价估算 **$2.0021**。其中预检 $0.6400、三次科学 launch 合计 $0.79205、归档与收尾 $0.5700。实际账单 API 为 403，不能把估算称为发票。
- 8/8 任务的 action 序列和原始响应文本跨 launch 一致；部分 prompt 因测试路径/耗时不同，不是 exact-byte replay。
- Pod 和临时 secret 均已删除并回读确认，本地 key 已删除。

## 正式建议

建议下一步设计并冻结 **48 个全新 families × 2 seeds = 96 episodes**，而非直接扩到 96 families。中央成本估算 $2.6645，1×/2× 敏感性为 $4.0486/$5.4327；2× 加预检约 $6.08，可提交 $7 GPU 上限审批。**本目录不构成正式批次授权，未自动启动。**

## 文件入口

- [最终决策报告](results/final/decision_report.md)
- [机器总表](results/final/summary.json)
- [成本分解](results/final/cost_breakdown.json)
- [launch/配对方差](results/final/variance_summary.json)
- [episode 指标](results/episode_metrics.json)
- [输出一致性](results/action_consistency.json)
- [执行前 freeze](protocol/development_freeze.json)
- [模型工件哈希](results/model_artifact_manifest.json)
- [Pod 生命周期与清理](results/pod_session.json)
- [负结果与协议调整](negative_results.md)
- [本地测试证据](results/local_test_verification.json)
- [复现清单](results/reproducibility_manifest.json)

## 只读验证

从项目根目录运行：

```bash
PYTHON=08_real_framework_research/tools/venv-langgraph/bin/python
$PYTHON 03_实验代码/summarize_runpod_development_pilot.py \
  --run-root 11_runpod_development_pilot/runs \
  --spec 11_runpod_development_pilot/protocol/development_tasks.json \
  --pod-session 11_runpod_development_pilot/results/pod_session.json \
  --output 11_runpod_development_pilot/results/final \
  --quoted-hourly-rate 2.19

$PYTHON 03_实验代码/build_runpod_pilot_manifest.py \
  --pilot-root 11_runpod_development_pilot --verify
```

汇总命令会重写 `results/final` 的派生文件，使其哈希变化；若只需完整性检查，使用 manifest 的 `--verify`，不要重建派生物。Pod 已删除，本复现包不授权重跑旧实验或启动新计费资源。

## 解释边界

单 Pod、单模型、4 个固定 development families 和 3 次服务启动只支持成本/方差可行性判断。未测跨 Pod 硬件方差、自然 Pydantic、第二模型家族、任意 LLM local proof、实际发票或生产总体效度，不作模型排名、总体成功率或 ICML-ready 宣称。
