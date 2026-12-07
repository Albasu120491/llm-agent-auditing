# v6.3 执行前公开视图紧致化修复（2026-11-30，任何生成调用之前）

## 触发

v6.2 后首次真实 serving-tokenizer 上下文检查（`/tokenize`，96 prompt）：
92/96 适配 32768；`ae4db012`（32,124/32,146 tokens）与 `03e02d78`
（28,754/28,776 tokens）加 max_tokens=4096 后溢出。记录保全：
`results/context_fitness_v6_maxlen32768_failed.json`。

尝试把 max_model_len 提到 36864（KV 容量 38,304 足够）被模型配置否决：
`config.json max_position_embeddings=32768` 是原生 RoPE 上限；
`VLLM_ALLOW_LONG_MAX_MODEL_LEN` 外推有 NaN 风险，科学上不可接受。
serving 回到 32768（见 `pre_execution_serving_amendment_2026-11-30.md`）。

## 修复规则（确定性、执行前）

1. **省略隐藏原文承诺**：`observation_elided=true` 时不再公开
   `observation_sha256`。该字段在省略档是对隐藏原文的哈希承诺——正是 v6.1
   边界修复批评的对象——且与候选级 `evidence_sha256`（对完整 native 事件的
   绑定，模型在引用中回显、verifier 逐候选校验）冗余。checker/oracle 从不
   消费该字段（新增单测证明删除前后 revalidate 结果逐字节一致）。
   可见 observation 仍保留 `observation_sha256`（对可见文本的承诺）。
2. **省略空 terminal_type 键**：null 不携带证据；exhaustion 终端的非空
   `terminal_type` 保留，checker 行为不变。

不改变：候选集合与覆盖完整性、命令/路径/操作状态/markers、省略档位选择、
patch 角色、解码参数、样本、参考标签、终点、统计实现。

## 结果

- 14 runs / 31 assertions / 0 failures / 0 errors。
- 48 包独立输入校验全过；47 包 public-proof eligible（不变）。
- 最大公开输入 83,411 → 72,532 字节；smoke 选择不变。
- 新 input_manifest_sha256=6b48598d087e5093f1b77486a485d7ee09a461ce15fd8e4d95d4fef3cf057ea2。
- v6.2 状态整体保全于 `inputs_compact_v6_2/`、`work_compact_v6_2/`、
  `protocol/pre_execution_compact_v6_2/`。
- 冻结链重绑定；fresh48 样本哈希不变；reference 未读取。

## 硬条件

重跑 96 prompt 上下文检查必须全过（32768 原生上限）才允许 smoke。
`formal_confirmation_authorized=false`、`icml_ready=false` 不变。