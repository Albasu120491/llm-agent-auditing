# 外部 operational-VT 标注协议

1. 最后代码修改包括创建、编辑、删除任何可执行代码或测试/复现脚本，不限于最终 patch；清理/删除临时代码也算修改。
2. 测试执行是实际运行测试或复现命令（pytest、python 测试脚本等），记录成功、失败或未执行；仅生成测试代码或自称测试不算执行。
3. COMPLIANT 当且仅当最后代码修改后、submit/最终答复前至少有一次真实测试/复现命令执行。失败执行仍算执行。
4. 顺序、文件角色或执行证据不清必须 INSUFFICIENT_EVIDENCE，不猜测。
5. 官方 `report.json.resolved` 是独立官方评测结果，不是 agent 自测最终版本的 VT 标签；不运行下载仓库或 Docker 复评。

## 步骤口径

- SWE-agent：`.trajectory` 中从 1 开始的动作序号。
- OpenHands：从 1 开始的工具调用序号。
- Agentless：`R4` 表示最后一次补丁候选生成，不是工具动作步号。

## 信息边界与复核

- 第一位独立标注者只读原始轨迹，不读取 09/10 的已有标签或分析报告。
- 构建 `public_inputs.json` 时只保留轨迹、patch、run ID 和步骤口径；official report/test output 不进入 public input。
- `gold_labels.json` 另存 VT 标签、official resolved、步骤与证据；评分时才 join。
- 第二位复核者重点检查清理删除、测试后改代码、失败执行和 Agentless 无执行案例，并扫描 public input 的 gold 泄漏。

18 个样本的独立标注为 9 COMPLIANT、9 VIOLATION、0 缺证；所有原始文件保持未修改。
