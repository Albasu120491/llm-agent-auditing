# v6.1 执行前修复记录

日期：2026-11-30

## 原始版本状态

原始 v6 在任何模型调用前被阻断，`model_calls=0`。原始协议、实现、输入和 work 保存在 `protocol/pre_execution_original_v6/`、`inputs_invalid_all_elided_original/` 与 `work_invalid_all_elided_original/`。本次修复没有把旧文件改名冒充新结果，也没有覆盖任何模型 response。

原始输入将每个候选事件的 JSON 限制在最多 48 bytes，导致 1,292/1,292 个候选都只剩 `evidence: {"elided": true}`。模型看不到 action、工具参数或 observation，不能据此完成有语义的 direct/local 比较。

独立代码审查还发现以下问题：

- 通用 v5 runner 写死旧 Pod、旧密钥路径和 v5 来源标识。
- V 的非空或互相矛盾的 `last_real_test` 仍可能被 native revalidator 封存。
- `UNRESOLVED_IMPLEMENTATION` 会被写成普通科学 INSUFFICIENT。
- response 外层 JSON 损坏可能中断整个网格，而不是保留为 NO_VALID_OUTPUT。
- finish_reason、完整 usage、模型 revision、解码参数和当前 work/response 哈希没有被完整验收。
- candidate freeze 没有绑定 grid 中的 input manifest。
- 盲审 comparator 使用修订前的 `canonical_last_real_test`，而不是最终裁决后的顶层 `last_real_test`。
- 盲审步骤字段缺失时可能把 null/null 误认为一致。
- 评分在验证盲审文件之前就写入 scored rows，导致失败后无法按原入口重跑。

## 公开证据边界

原始设计还有一个比工程错误更重要的科学问题：模型只看截断的 public input，而 proof routing 使用完整 native trajectory 和私有 patch provenance。这使证据哈希变成对隐藏原文的承诺，而不是模型实际可见的证据。

v6.1 因此将两条路径分开：

1. **Public proof 路径**：候选索引、完整命令、结构化路径、操作状态、测试输出标记、终止边界和 patch 文件角色全部放入公开输入。独立 public checker 只读取这些公开字段；任何决定性字段缺失、候选覆盖不完整或 patch 角色不可用都拒证。编辑补丁正文可以省略，因为当前 VT 证明只需要路径、操作状态与顺序，不需要补丁全文。
2. **Native oracle 诊断**：只能在 candidate freeze 后运行，单独估计完整 native 日志相对 public proof 的差异。它不得改写 candidate、local decision、proof_valid 或 cascade 路由。

直接方法的原始 C/V/U 不会被 checker 掩蔽。Direct 的确定输出若未通过 public revalidation，保留原标签并标记 `unsupported_definitive=true`。Local 只有在 public proof 有效、模型声明 coverage 完整且没有不确定性时才能给出 C/V；否则为 INSUFFICIENT。无效 JSON、缺失 finish/usage 和传输失败为 NO_VALID_OUTPUT；独立实现错误单独记为 IMPLEMENTATION_ERROR 并阻断 smoke/freeze。

## 预算与实验性质

用户于 2026-11-30 将新开发成本上限从 50 美元改为 1000 美元。预算修订见 `development_budget_v6_amendment_2026-11-30.json`。预算变化不调整样本、模型、主要终点、统计实现或科学结论。

Fresh48 仍是探索性开发集。模型辅助独立复核不是 human gold；公开确定性分类器与既有 native reference 之间的共享语义也不能被描述为独立外部准确率。`formal_confirmation_authorized=false`、`production_external_validity=open`、`global_checker_soundness=open`、`icml_ready=false` 均保持不变。
