# Qwen 240-package direct/local/cascade evaluation

Remote root: `/workspace/external_v5_qwen_evaluation_v1`  
Summary SHA256: `cf7cd78191575adb42b67ab75486bb0d705179c4b76aaa1638738a3adeed177c`

## 主要结果

- Direct/cascade：106 个 method-valid rows，39 个 U-reference pairs；134 个 DIRECT_OPERATIONAL_FAILURE。Cascade paths：106 direct fallback、134 direct unavailable。
- Local：89 个 method-valid rows，只有 7 个 U-reference pairs；151 个 NO_VALID_OUTPUT（103 PARSE、37 PROVIDER、8 SCHEMA_MAPPING_ERROR、3 DIRECT_CHUNK_INCOMPLETE）。
- `identifiable_n=0`，所以 ICC、direct−local、cascade−direct 和 bootstrap differences 全部为 `null`。
- Direct/cascade 的 correct_rate=1.0 只来自 39 个 U rows；local 的 1.0 只来自 7 个 U rows。它们不是审计准确率、proof 有效性或 cascade 提升。

## 全 slot 保守界与聚类

- Direct/cascade：lower=39/240=0.1625，upper=1.0。
- Local：lower=7/240=0.029167，upper=1.0。
- Reference missing=194；method missing 分别为 direct/cascade 134、local 151。
- 权重为常数 11.925，所以加权与未加权点估计相同。80 instances、10 repositories 的聚类汇总同样没有 identifiable pairs，不能产生有意义的效果区间。

## 成本与失败分布

- 237 个实际 local calls；1,068,841 tokens（886,413 prompt + 182,428 completion）。
- Usage complete=200，usage missing=37；latency known sum=12,737,938.426 ms；endpoint cost=null。
- 所有 direct/local/cascade decisions 均为 UNRESOLVED，没有 valid C/V proof，也没有错误确定性 C/V。

该结果只能作为公开自然轨迹上的 operational negative result。A/B revalidated 没有 C/V，Qwen local 没有任何有效 proof，不能把 UNRESOLVED 的一致性当作外部有效性或生产可用性。
