# 任意 LLM local-proof：development v1/v2 结论与 rolling gate

日期：2026-11-24  
状态：development-v2 完成，rolling 已获协议 gate；final 仍 sealed。

## v1：接口失败的完整负结果

- 216 个真实 Qwen 调用、432 个 method-mapped rows，candidate freeze 后才 join gold。
- primary repeat 的 local 72/72 均为 `EXTRACTION_FAILURE`，ICC=0；direct ICC=0.6667，cascade ICC=0.9444。
- 主要问题是 `input_type` 替代 `type`、字段路径写为字符串、缺少 sequence mapping 和 submission.path 不是 path array。
- v1 不重跑、不删除、不改标签；原始响应和失败原因保持可复验。

## v2：只修 development prompt 接口

新增 `llm_proof_v5_prompts_v2.py`、`llm_proof_v5_runner_v2.py` 和 `llm_proof_v5_summarize_v2.py`，明确：

- `event_id/type/path/fields` 四键；
- 所有字段值必须为路径数组；
- sequence mapping、submission/final_file/allowed_destinations 的根路径；
- 最小有效 spec 示例。

normalizer、oracle、cascade 和独立环境标签不变。`development_v2_freeze.json` 绑定 27 个实现文件，fake local/cascade 均 `EXTRACTION_FAILURE=0`。

## v2 真实 development 结果

| Method | ICC | 主要 operational status |
|---|---:|---|
| Direct | 0.6667 | 72 LLM_DIRECT |
| Local | 0.1944 | 41 PARSE、10 SCHEMA_MAPPING_ERROR、14 UNRESOLVED、7 PROOF_VALID |
| Cascade | 0.9444 | 34 PROOF_VALID、38 UNRESOLVED |

- local-minus-direct ICC = -0.4722，Holm-adjusted p = 0.00149985；这是 development 负结果，不是 local proof 优于 direct 的证据。
- direct 的 definitive risk = 0.3143，unsupported definitiveness = 0.2222；cascade 在该有限 split 上二者均为 0。
- local 的 41 个 PARSE 多数为 markdown fences；严格 parser 不去掉 fences来“修复”结果。
- 216/216 provider responses 为 ok，usage 均完整；endpoint cost 仍为空，不能填 0。

## rolling gate

`development_v2_gate.json` 的全部条件通过：planned grid 完整、candidate freeze 先于 gold、direct/local/cascade 路由覆盖、local valid 与 unresolved 均非零、parse/mapping failure 保留、cascade fallback 覆盖、v1 负结果保留、final 未解封。

协议不要求 local 优于 direct，因此允许 rolling。rolling 后不得再根据结果修改 prompt、normalizer 或路由。最终结论仍只限受控有限 families，不证明生产总体、全局 soundness 或 ICML-ready。
