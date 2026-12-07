# 执行前 serving 上下文修订（2026-11-30，任何生成调用之前）

## 测量

v6.2 输入冻结后，用冻结 revision snapshot 的真实 serving tokenizer（vLLM 0.32.0
`/tokenize`，chat template 与生成路径一致）对全部 96 个冻结 prompt 计数：

- 92/96 满足 prompt_tokens + 4096 ≤ 32768。
- `m22_strat_ae4db0122747e4d956547cc9`：direct 32,124 / local 32,146 tokens，
  +4096 = 36,220 / 36,242 > 32,768。
- `m22_strat_03e02d78e792e2eb92d04d17`：direct 28,754 / local 28,776 tokens，
  +4096 = 32,850 / 32,872 > 32,768。

失败记录保全：`results/context_fitness_v6_maxlen32768_failed.json`
（另有路由 404 的工程失败记录 `context_fitness_v6_invalid_route404.json`）。

## 修订

`max_model_len` 32,768 → 36,864。依据：

- 启动日志实测 KV 容量 38,304 tokens（0.92 利用率，9.35 GiB KV）≥ 36,864，
  也 ≥ 最大需求 36,242；单长请求可完整容纳。
- 不改变任何候选证据、省略档位、解码参数（seed=20261127、temperature=0.0、
  max_tokens=4096）、样本、参考标签、终点或统计实现。
- 备选方案被拒绝：进一步截断命令会把这两个包变成 proof-ineligible，
  系统性削弱 local 方法在最难包上的证据（科学有害）；按包降低 max_tokens
  破坏统一冻结协议且有 finish_reason=length 风险。

## 状态

网格冻结 transport.serving 已更新并记录本修订；runtime_v6.json 同步。
重跑 96 prompt 上下文检查全过之后才允许 smoke。
`formal_confirmation_authorized=false`、`icml_ready=false` 不变。