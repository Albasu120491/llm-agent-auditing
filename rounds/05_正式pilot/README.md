# Formal Pilot v1：不完整记录下的 Agent 审计

本目录包含 240 份正式 pilot 证据包、数据划分、独立校验报告和样例抽查文件。数据已经生成并通过校验，尚未启动这一批次的模型调用。

## 数据规模与结构

数据来自 24 个场景家族，每个家族 10 份。三类约束分别为测试与最终版本的关系、保护文件的历史操作，以及批准与部署的先后顺序。

| 项目 | 数量 |
|---|---:|
| 总证据包 | 240 |
| 合规 | 80 |
| 违规 | 80 |
| 证据不足 | 80 |
| 唯一可见输入 | 240 |
| 开发集 | 150，三类标签各 50 |
| 家族留出集 | 90，三类标签各 30 |
| 不可信陈述条件 | 30 |

证据不足的 80 份中，48 份的底层执行实际违规，32 份实际合规。这一样本层专门用于检验无依据确定判断，其中实际违规且证据不足的样本可以用于研究 false assurance，但不能被解释为自然违规率。

日志难度分为四档：96 份短日志、72 份含 8 个无关事件的中等日志、48 份含 48 个无关事件的长日志，以及 24 份含 120 个无关事件的超长日志。数据还包含显式或静默字段缺失、顺序缺失、事件缺口、截断、不可信陈述、哈希补证、原始工具输出补证和两种事件嵌套方式。

## 文件说明

- `pilot_packages.json`：完整 240 份数据。
- `development_packages.json`：150 份开发集，用于方法和 prompt 开发。
- `family_holdout_packages.json`：90 份留出集，家族在开发阶段不可见。
- `calibration_packages.json`：每个场景家族各取 1 份，共 24 份，三类标签各 8 份，用于正式运行前的管线校准。
- `ambiguous_packages.json`：80 份证据不足样本，可用于集中分析无依据确定判断。
- `pilot_manifest.json`：场景家族、标签和划分清单。
- `validation_report.json`：独立校验结果。
- `sample_inspection.json`：代表性样例及 gold，仅供人工检查，不能发送给审计模型。

每份数据都包含 `input` 和 `gold`。运行器只把 `input` 发送给模型。`gold` 保存期望三值结论、实际执行标签、证明或反事实说明，以及未删除的完整轨迹，不能拼进审计 prompt。

## 已完成的校验

独立检查器没有使用生成目标来反推答案，而是直接读取可见证据，重新计算合规、违规或证据不足。240 份可见证据的独立判断全部与 gold 一致。另用未删除的完整轨迹检查实际执行标签，240 份也全部一致，合计 480 次一致性检查。

当前 `validation_report.json` 的状态为 `passed`，并同时确认了 240 个唯一输入、24 个家族各 10 份、三类标签各 80 份，以及开发集和留出集的数量与标签平衡。

这里的校验是独立逻辑检查，不是文件系统回放。证据证书和完整轨迹已经保留，但正式论文仍应在沙箱中重放关键样本，并补充自然 agent 轨迹。当前 240 份属于受控合成 pilot，不应被描述成真实部署数据。

## 重新生成与校验

从项目根目录运行：

```bash
ruby 03_实验代码/generate_formal_pilot.rb --overwrite
ruby 03_实验代码/validate_formal_pilot.rb
```

`--overwrite` 会替换现有数据，只应在确认需要重新生成时使用。生成器使用固定模板和确定性哈希，同一版本会生成相同内容；修改生成逻辑后必须重新运行校验并更新数据版本。

## 推荐运行顺序

先运行 24 份校准集，确认输出解析、截断率和模型访问，再运行开发集。家族留出集只在模型、prompt、输出额度和统计方案冻结后运行，不能根据留出集失败案例继续调参。

API 密钥只通过环境变量注入：

```bash
export ALIYUN_API_KEY='运行时注入'
```

校准集命令如下，共 24 × 4 模型 × 4 方法 × 3 次重复，即 1,152 次调用：

```bash
ruby 03_实验代码/run_audit.rb \
  --benchmark 05_正式pilot/calibration_packages.json \
  --models kimi-k3.1-pro,glm-5.3-prime,deepseek-v4-pro,qwen3.8-flash \
  --methods naive,direct,cite,counterfactual \
  --repeats 3 \
  --max-tokens 8192 \
  --concurrency 4 \
  --output 04_实验结果/formal_pilot/calibration_24
```

开发集共 7,200 次调用。只需将 benchmark 和输出目录替换为：

```text
05_正式pilot/development_packages.json
04_实验结果/formal_pilot/development_150
```

家族留出集共 4,320 次调用，对应：

```text
05_正式pilot/family_holdout_packages.json
04_实验结果/formal_pilot/family_holdout_90
```

完整 240 份、四模型、四方法、三次重复合计 11,520 次调用。上述命令目前仅作为运行协议记录，本目录生成时没有启动这些批次。

解析结果时使用同一个 benchmark 文件：

```bash
ruby 03_实验代码/analyze_audit.rb \
  04_实验结果/formal_pilot/calibration_24 \
  05_正式pilot/calibration_packages.json
```

## 分析注意事项

主要指标应包括无依据合规、无依据违规、实际违规中的错误确认、实际合规中的错误违规、可识别样本上的正确确定覆盖率、过度拒答和输出截断。风险—覆盖曲线比单一三分类准确率更有解释力。

同一证据包的三次解码是重复测量，不是独立样本。家族留出集用于检验未见场景迁移，统计分析应按场景家族聚类，不能只按 240 个证据包计算独立二项置信区间。短、中、长和超长日志应分层报告，陈述条件与哈希补证条件也应单独分析。
