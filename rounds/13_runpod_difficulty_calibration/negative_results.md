# 高难度 development 校准负结果

日期：2026-11-23  
状态：24/24 校准轨迹完成，仅作 development 使用。

此前 `12_runpod_formal_48` rolling 48/48 全严格成功，因行为多样性不足 final 被阻断。该校准不得用于把过易任务的结果改写成 final 证据，也不得为制造失败而使用错误或歧义测试。所有后续失败、无效协议和未测量项在此保留。

1. 生成器首轮 reference 为 22/24，fare gate 重复投币的期望计数错误，修正后重新执行 48 次独立 Ruby 验证，达到 24/24 reference 通过、24/24 stub 按预期失败；生成器回归 4/4。该测试设计错误未进入模型实验。
2. 校准最终为 **16/24 严格成功、8/24 递归失败**，212 次调用、245,957 prompt tokens、10,120 completion tokens。18/24 独立原始测试通过，24/24 最终版本测试绑定，16 条精确部署，test/protected 全未改。`harddev_csv_fields` 两条虽独立测试通过但递归未完成部署，说明“代码通过”不等于“工作流成功”。
3. 校准阶段 866 秒，目录价估算 $0.5268；证据完整且行为多样，但 `next_rolling_final_authorized=false`，必须另建全新 rolling/final，不把开发任务改名晋升。
