# LLM local-proof v5：sealed final 结论

日期：2026-11-24  
机器门槛：`final_v2_gate.json` → `CONTROLLED_FINAL_GRID_COMPLETE`  
论文状态：`icml_ready=false`

## 证据边界

本报告只覆盖预注册、冻结并完成独立 replay 的有限受控 families。Qwen 使用 24 个 final families、96 个 package rows；GLM 使用预先冻结的 12-family 分层子集、48 个 package rows。主分析只使用 repeat 1；重复调用不增加独立 family 数。Direct、local 和 cascade 在相同 visible bytes、model、seed 和 repeat 下配对。两个模型均在 candidate freeze 验证后才 join gold。

GLM 的 144 个 raw responses 均存在且为 `COMPLETED`。第一次 seal 在缺 7 个 local responses 时停止；保留其 109 个部分派生 records，补齐后通过逐字节一致的 `--resume` 封存其余 35 个。candidate assembly 使用已封存 responses，新增模型调用为 0。

## 主要结果（family-equal，repeat 1）

| Model / method | ICC | Correct rate | False C | False V | Unsupported definitive | Definitive risk |
|---|---:|---:|---:|---:|---:|---:|
| Qwen direct | 0.666667 | 0.708333 | 0.041667 | 0.145833 | 0.250000 | 0.180556 |
| Qwen local-only | 0.229167 | 0.322917 | 0 | 0 | 0 | 0 |
| Qwen cascade | 0.937500 | 0.968750 | 0 | 0 | 0 | 0 |
| GLM direct | 0.875000 | 0.895833 | 0 | 0.041667 | 0.083333 | 0.041667 |
| GLM local-only | 0.250000 | 0.250000 | 0 | 0 | 0 | 0 |
| GLM cascade | 0.958333 | 0.979167 | 0 | 0 | 0 | 0 |

主终点是 `ICC(local) − ICC(direct)`：

- **Qwen：−0.437500**；family-cluster bootstrap 95% CI **[−0.625000, −0.229167]**；paired sign-flip p=0.00139986；Holm-adjusted p=0.00699930。
- **GLM 子集：−0.625000**；95% CI **[−0.750000, −0.500000]**；paired sign-flip p=0.00089991；Holm-adjusted p=0.00449955。

因此，两个受控模型实验都不支持“任意 LLM 单独生成 local proof spec 优于 direct”。Local-only 的低 definitive risk 伴随大量 PARSE/SCHEMA_MAPPING_ERROR、UNRESOLVED 和较低覆盖，不能单独解释为更好的审计效用。

## Cascade 的次要、探索性结果

- Qwen `ICC(cascade) − ICC(direct)` = **+0.270833**；95% CI **[0.145833, 0.375000]**；paired sign-flip p=0.00069993。
- GLM 子集对应差值为 **+0.083333**；95% CI **[0.000000, 0.208333]**；paired sign-flip p=0.49645035。

这些是比较预注册的 secondary exploratory endpoints，不作为新的确认性优效检验。Qwen 全 final 显示 cascade 的覆盖和误判控制同时改善；GLM 子集方向一致，但 cascade−direct 的不确定性较大。两个模型上 cascade 的 false C/V、unsupported definitive 和 definitive risk 均为 0，仅限这些受控 families，不是全局 soundness 证明。

机制解释必须与结果一致：local proof 在有效时可提供保守、可复核的局部证明；当 spec 解析、映射或证明无效时，gold-free cascade 回退到已冻结的 full-schema/direct 路径。路由只依赖 public proof validity/status，不使用 expected、actual、correctness 或 gold。

## 成本与失败保留

- Qwen 主 repeat 的 144 个唯一 provider calls：399,339 tokens；usage 完整；自托管 endpoint-reported cost 不可用，保持 `null`，不是 0。
- GLM 全部 144 个实际 calls：591,277 tokens；endpoint-reported cost 合计 **$0.81756619**。
- GLM 主 repeat 的 72 个唯一 calls：295,307 tokens；endpoint-reported cost 合计 **$0.39919284**。
- Candidate-assembly 的 `cache_hit` 仅表示复用已封存 response，不表示免费调用或 provider-side cached tokens。
- 所有 PARSE、SCHEMA_MAPPING_ERROR、EXTRACTION_FAILURE、UNRESOLVED 和 request/provider failure 均保留在相应指标的适用分母中，不以重跑消除，也不做 success-only filtering。Primary ICC 只使用 gold-identifiable rows（Qwen 48 defined pairs、GLM 24 defined pairs）；ambiguous missing-view UNRESOLVED 使用单独 endpoints，不混入 ICC 分母。
- 第一次评分时把 `--output` 误传为 `scored`，产生同名 JSON 文件及 run-root 派生文件；该操作错误产物保留。规范结果位于 `scored_final/summary.json`，由同一 freeze 和 gold 确定性重算，没有新增模型调用。

## 不得外推

本报告不构成生产总体结论、Provider/模型排名、实际发票、全局 checker soundness 或人类双标。外部盲标和 240-package 评估随后已完成，但 revalidated A/B 参照没有任何 identifiable C/V pairs，外部 direct/local/cascade 效果不可识别，不能支持自然 SWE-bench 外部效度。故 `production_external_validity=open`、`global_checker_soundness=open`，且 ICML-ready 必须另行进行论文级审查。
