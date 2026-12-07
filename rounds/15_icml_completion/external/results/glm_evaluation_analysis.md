# GLM 60-package descriptive evaluation

Remote root: `/workspace/external_v5_glm_evaluation_v1`  
Summary SHA256: `635962171f8bf2bf755f9b6cc88af7f91e79dd0dc0a973c6ca411e06b05ebdc8`

## 可用参照与主要结论

- B revalidated reference 在本 60-package 子集上只有 13 个 UNRESOLVED；其余 47 个 missing。
- Direct/cascade：19 个 method-valid rows，只有 2 个 paired reference；41 个 `DIRECT_OPERATIONAL_FAILURE`。
- Local：6 个 method-valid rows，只有 1 个 paired reference；54 个 NO_VALID_OUTPUT（20 CHUNK_FAILURE、11 PARSE、22 SCHEMA_MAPPING_ERROR、1 PROVIDER）。
- `identifiable_n=0`，因此 ICC、direct−local、cascade−direct 和 bootstrap differences 全部为 `null`。

Direct/cascade 的 `correct_rate=1.0` 只来自 2 个 U-reference rows；local 的 1.0 只来自 1 个 U-reference row。它们不是 GLM 有效率、审计准确率或 cascade 提升的证据。

## 全 slot 保守界

- Direct/cascade：lower = 2/60 = 0.033333；upper = 1.0。
- Local：lower = 1/60 = 0.016667；upper = 1.0。
- Direct/cascade 的 6 个 COMPLIANT 全部缺 B reference，因此 `definitive_risk_reference_available=null`，all-definitive risk upper bound=1.0。
- 权重为常数 47.7，加权与未加权点估计相同；Kish weight-only ESS=60 不表示 60 个独立实例（实际为 48 instances、8 repositories）。

## 成本与限制

- 125 calls，122 usage-complete、3 missing；9,070,918 tokens；endpoint-reported cost $7.11636804（非发票）。
- 该评估使用早期 600KB/v3 大窗口 GLM arm，不是 Qwen 的 guided v5/v6 同实现比较；GLM direct determinate labels 没有经过 Qwen 同等级 complete-catalog revalidation。
- 结果只能作为不完整 operational negative result，不能声称 GLM cascade 成功、planned grid 完整或生产外部效度。
