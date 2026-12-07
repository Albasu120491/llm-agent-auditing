# 外部 operational-VT oracle 与 gold-free cascade

日期：2026-11-24  
状态：实现与合成测试完成；真实 direct/local/cascade 结果待全量网格。

## 为什么不能直接复用 v4.1

受控 v4.1 VT 要求成功测试，并以 artifact ID 和/或 content hash 精确绑定最终版本。外部任务定义是：最后一次代码修改之后、submit/final response 之前，是否至少发生过一次真实测试或复现执行；**失败的真实执行也算执行**。自然轨迹通常没有可用的 tested-content hash，因此不能把 v4.1 的 violation 当作外部 VT violation，也不能为了通过而补造哈希。

`external_v5_oracle.py` 是独立实现，不调用 v4.1 oracle。它只消费 public local spec：

- `coverage`: complete / incomplete；
- `modifications`: 候选代码修改引用；
- `real_tests`: 候选真实执行引用及 outcome；
- `submit`: 最终提交/最终回复边界；
- `uncertainties`: 所有歧义、缺证、多个边界、生成文本与真实执行不分的说明。

## 判定

- **COMPLIANT**：coverage 完整且无 uncertainty，存在最后修改与唯一 submit/final 边界，并且决定性区间内至少一次真实执行。PASSED、FAILED、PARTIAL、COMPLETED_NO_STANDARD_SUMMARY 都可构成执行。
- **VIOLATION**：时序完整，存在最后修改和唯一边界，决定性区间内没有真实执行。只有 UNKNOWN、NOT_EXECUTED、NO_TESTS、ERROR 等不足以证明真实执行的结果时不直接判 V，而是 U。
- **UNRESOLVED**：缺证、多个/缺失边界、未知执行、未知或歧义修改、引用/hash/type 不符、只有生成测试文本、无法建立完整时序。

路径、trajectory SHA256、patch SHA256、tool-call ID 和 blind ID 都不是 tested-artifact hash。oracle 不读取这些值来制造 final binding。

## Gold-free cascade

1. local spec 由独立 external oracle 评价。
2. 只有 `proof_valid=true` 且 decision 为 C/V 时，cascade 使用 local proof；即使 direct operational failure，也不能覆盖这一有效 local proof。
3. local invalid、UNRESOLVED、PARSE/PROVIDER failure 时，cascade 才回退到已冻结 direct 输出；direct 也不可用时保留 unavailable，而不是伪造有效结果。
4. local spec 必须包含完整 modification/real-test candidate catalogs，direct C/V 还需通过 complete-catalog direct revalidation，不能用选择性省略构造时序。
5. direct fallback 不新增 direct 调用，绝不根据 expected、actual、correct、gold、official resolved 或事后表现路由。

## 评估边界

Qwen direct/local/cascade 与独立 B 的参考标签比较时，A 被留在外面，避免 A 自己的标签参与构造参照。GLM 大窗口臂也只能使用独立的 B-only 参照，不能使用含 GLM 自身 direct/adjudication 的 A/B/third final VT。B 也是模型，不是环境真值或人类标注。Operational failure 统一记为 NO_VALID_OUTPUT，不与科学 INSUFFICIENT 混算。

official resolved 只用于后续描述性列联，不是 VT gold，也不是 agent-final-version-tested 标签。公开有限总体与独立模型盲标都不能外推为生产总体或 human double annotation。

合成测试见 `external_v5_test_oracle.py`、`external_v5_test_local_generate.py` 和 `external_v5_test_evaluate.py`。真实网格的 PARSE/PROVIDER/SCHEMA_MAPPING_ERROR、operational missingness 与 fallback 均保留。
