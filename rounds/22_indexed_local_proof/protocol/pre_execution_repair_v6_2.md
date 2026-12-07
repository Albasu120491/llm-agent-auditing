# v6.2 执行前字节预算修复记录

日期：2026-11-30（任何模型调用之前，model_calls=0）

## 触发

v6.1 重建输入后首次运行 `indexed_v6_verify_inputs.rb` 失败：5 个 R2 包违反
`evidence_budget_bytes=45000` 公开字节预算（51,054 / 60,043 / 83,321 / 73,079 / 74,760 字节）。
失败记录保全于 `pre_execution_budget_v6_1/input_verification_v6_failed_budget.json`。
v6.1 的输入、work、manifest、smoke 与两份冻结整体保全于
`inputs_budget_v6_1/`、`work_budget_v6_1/`、`protocol/pre_execution_budget_v6_1/`。

## 根因

1. `m22_strat_53d4e324e4767ea4f7a64ef8`：patch 新建文件全路径列表 920 条、56,193 字节。
   checker 与 native oracle 对 `patch_new_files` 的唯一消费是
   `SemanticV1.agent_created_test_paths` → `File.basename` 集合（用于
   `protected_test_write?` 豁免与 `AGENT_CREATED_TEST_MUTATION` 重分类），
   全路径目录信息不参与任何判定。
2. 其余 4 包（173c8c5e / ede8238c / ae4db012 / 03e02d78）：observation 已在最紧档
   全部省略、命令均未截断，超预算来自每候选 ~800 字节的结构下限
   （双 SHA256、markers、角色字段；62–100 候选）。45,000 目标对高候选数包不可行，
   与省略策略无关。

## 修复（确定性、执行前、不改变判定语义）

- `indexed_v6_build_inputs.rb`：patch 表示按 `FULL_PATHS → UNIQUE_BASENAMES` 顺序、
  observation 档位按 `[512,4096] → [128,1024] → [0,512]` 顺序尝试，取首个满足
  45,000 目标的组合；全部不满足时采用最紧档 + basename，并显式声明
  `evidence_budget_policy=STRUCTURAL_MINIMUM_OVERRIDE`、
  `evidence_budget_bytes=实际字节`。新增公开字段
  `patch_new_files_public_policy`、`evidence_budget_policy`（模型可见，透明声明）。
  work 合并不再用 native 全路径覆盖公开表示。
- `indexed_v6_verify_inputs.rb`：allowed 列表加入两个新字段；patch 角色校验按策略
  绑定 native patch 的全路径或唯一排序 basename；校验预算策略枚举。
- `indexed_v6_test.rb`：新增 basename 策略与全路径 checker 等价性测试。
  套件 13 runs / 29 assertions / 0 failures / 0 errors。

## 结果

- 48 包全部通过独立输入校验；47 包 public-proof eligible（与 v6.1 相同）。
- 5 包采用 UNIQUE_BASENAMES；其中 53d4e324 回到 45,000 目标内（34,318 字节，
  observation 恢复 512 字节档）；4 包声明 STRUCTURAL_MINIMUM_OVERRIDE
  （51,160 / 60,149 / 83,411 / 74,169 字节），其候选证据与 v6.1 完全一致
  （observation 已空、命令未截断），仅预算元数据与策略字段变化。
- basename 压缩对 checker/oracle 可证等价：两者只消费 basename 集合，
  压缩前后集合相同；模型可见证据只减不增，不会抬高准确率。
- 新 input_manifest_sha256=da376f507ca2bda07a60d6a2bba44f1a5c7725186ef74b56ca94cef57767fe6f；
  smoke 选择不变（a46d761f / ae4db012 / c021032a）。
- 分析实现冻结与开发网格冻结已按新哈希重冻结；fresh48 样本哈希不变
  （c8270b72…），48 份盲审 native review 不变，reference 未读取。

## 待验收（smoke 前硬条件）

4 个预算_override 包必须用冻结 revision 的真实 Qwen2.5 tokenizer 验证
prompt_tokens + max_tokens(4096) ≤ max_model_len(32768)；任何包超上下文
都阻断 smoke 并回到设计修复，不得以截断决定性字段或更换样本换取通过。

## 不变量

`formal_confirmation_authorized=false`、`production_external_validity=open`、
`global_checker_soundness=open`、`icml_ready=false`、actual_invoice=not_measured。
fresh48 仍为探索性开发集；模型辅助盲审不是 human gold。