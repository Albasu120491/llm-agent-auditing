# 分层 rolling + 原 final 分析计划

日期：2026-11-23  
状态：执行前协议；只在新 rolling 门禁通过时执行原 final。

## 背景

`12_runpod_formal_48` 的 rolling 48/48 全严格成功，因行为多样性不足 final 被阻断。`13_runpod_difficulty_calibration` 的 12 个高难度 development families 得到 16/24 成功、8/24 递归失败，证明需要难度分层。该开发结果不能直接晋升，因此本协议新建 24 个分层 rolling families，并保留原 24 个 final families 不变。

## 样本与冻结

- 新 rolling：24 个 `strat_*` families，seed11/42 共 48 episodes，任务与旧 IDs/测试字节不重叠。
- 原 final：`12_runpod_formal_48/protocol/final_tasks.json` 的 24 个 families，共 48 episodes；spec、reference/stub 验证和原 freeze 哈希不变。
- 新 freeze 固定新 rolling spec、原 final spec、actor/client/grid/summarizer/finalizer、模型、镜像、统计和 $25 内部预算。
- 原 rolling 全成功结果和原 final 未运行状态不得改写；原 48 个 rolling episodes 不得重跑。

## Rolling → final 门禁

1. 新 rolling 48/48 唯一结果、24 families、raw/usage 完整、独立验证无仪器错误。
2. 至少一个严格成功和一个非成功，满足行为多样性。
3. 新 freeze、原 final spec、旧 final 和复用代码哈希未变，无 reference/gold 泄漏。
4. rolling 实际成本与 final 投影合计不超过 $25。

任何 prompt、工具、模型、成功定义或主要分析变化均使新 rolling 降级 development，需另建全新 rolling/final；不得修改 raw 或删除失败放行。

## 测量与解释

- 沿用 v2 独立 verifier 的严格成功定义，保存所有递归、测试、批准和部署失败。
- 每 stage 报 family-equal/package success、失败类别、独立测试、test/protected、最终测试、精确批准/部署、tokens、wall-clock 和成本。
- 分层 rolling 与原 final 的任务难度不同，比较只作描述，不能解释为 paired superiority 或自然总体成功率。
- family bootstrap 仅描述构造任务，不是随机总体置信区间；ICML-ready 保持 false。

## 成本与清理

沿用单 Pod `3hjw5m58yji5vt` 和固定模型/服务。实际账单若仍 403，仅报目录价×实测时长；存储/流量未知保持 null。完成后保存日志、原始调用、负结果和全量哈希，终止 Pod 与临时 secret，不自动启动后续实验。
