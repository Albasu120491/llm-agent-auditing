# Direct/local/cascade development 评估协议 v1

日期：2026-11-26  
状态：conditional design only；分层和独立复核通过前不得执行模型调用。

## 1. 前置门槛

- 20 的全候选标签与独立 transition review 完成，`selected_packages=72`（36 C+36 V），没有 semantic errors 或 class quota failure。
- 72 个 development packages 的 native events、ordinal、path、source hashes 和 canonical inclusion weights 完整。
- 预先冻结 direct/local/cascade、abstention baseline、proof corruption 和统计代码；候选生成与 gold/reference join 分离。
- 先做单窗口与长轨迹 smoke。schema、dynamic event ID、raw usage、request/response 和 transport errors 全部通过后才执行 development grid。
- Development 内部成本上限为 **$100 endpoint-reported/目录价估算的已知合计**，不是发票；缺 usage/cost 保持 null，不填 0。超过上限立即停止，不扩量。

## 2. 配对方法

1. **Direct**：同一模型返回 package_id、last_modification、last_real_test、terminal、execution_outcome 和 C/V/INSUFFICIENT。
2. **Local proof**：同一模型只返回规范化 spec/event IDs，由独立 normalizer/oracle 判定，禁止模型自报 proof_valid 作为通过。
3. **Gold-free cascade**：仅在 public local proof valid=true 且 decision∈{C,V} 时采用 local；否则复用已冻结 direct fallback。绝不按 expected/actual/correct/gold/official resolved 路由。
4. **Coverage-matched direct abstention**：只用 public decision/coverage 信息构造基线，不根据 gold 选择删除哪些输出，检验“少判所以少错”的替代解释。
5. **Corrupted proof**：错 event ID、pre-modification test、缺 terminal、旧 artifact、no-op build、mixed write/test、protected edit 和 elided-without-completion，必须拒绝、回退或 U，不能产生 false C/V。

所有方法使用同一输入 bytes、event IDs、chunking、model/revision/seed/repeat、spec、normalizer 和 oracle。不得让不同模型使用不同 prompt/spec 版本后冒充同实现比较。

## 3. 终点

- 主终点：按 instance 聚类的 **ICC(cascade)−ICC(direct)**，只在 reference-identifiable rows 上计算；开发阶段为探索性，不冒充确认性优效检验。
- 次要终点：local−direct、false C/V、unsupported definitive、coverage、over-abstention、NO_VALID_OUTPUT、INVALID/U、token、latency、retry 和成本。
- NO_VALID_OUTPUT（PARSE/PROVIDER/SCHEMA/CHUNK failure）与科学 INSUFFICIENT 分开，失败不能算作正确 UNRESOLVED。
- 使用 instance-cluster bootstrap、paired sign-flip permutation 和 Holm 校正。36 C+36 V 是分层 development 样本，不用于估计自然类别比例或生产总体。

## 4. 稳健性与效率

- 比较 native/minimal/verbose logging 的 canonical bytes、prompt tokens、direct/local/fallback calls 和 wall-clock。
- 不把 eager 组件当成 lazy savings；串行 latency、batch wall-clock 和 endpoint-reported cost 分开。
- 保存 direct/local/fallback raw responses、usage、retry、transport ledger 和 candidate freeze。缺 usage 为 null。
- 对 direct/local/cascade 进行独立 replay 和 proof corruption review，错误 definitive 不能只报告成功子集。

## 5. 放行边界

Development 只用于估计方法方向、方差和工程可行性。只有在 reference freeze、grid 完整、无泄漏、主要 operational routes 覆盖和成本门槛通过后才设计更大的正式批次；不得自动设置 `icml_ready=true`、生产外部效度或全局 checker soundness。

## 6. v5 独立审查后的前置修订（grid synthesis 前）

- Coverage-matched direct abstention 只允许减少 direct definitive。若 cascade definitive 数大于 direct，则该 baseline 明确记为 `INFEASIBLE_CASCADE_EXCEEDS_DIRECT`，不得为了匹配覆盖率而按 gold 晋升输出，也不得静默保留一个不同覆盖率的“matched” baseline。
- 动态 guided schema 对所有候选保留精确 `anyOf` 绑定，不在候选数超过 64 时退化为独立 ID/hash enums。event ID、native ordinal、chunk hash 和 test outcome 必须继续保持绑定。
- `NO_VALID_OUTPUT` 与 `decision=NO_VALID_OUTPUT` 必须一致；只有 `operational_status=OK` 且 proof valid 的 local 才能进入 LOCAL_PROOF 路由，NVO 不进入 definitive 分母。
- usage 缺失只影响 accounting completeness，保持 null，不因此把可解析科学输出改成 NVO。
- 主要配对统计指标命名为 `cluster_equal_icc`，与 instance-cluster mean 的实际计算一致。
- `development_grid_v5_freeze.json` 前置记录 reference sample SHA256、36 C+36 V 和实现 freeze hash；scoring 在读取标签前验证 ID 集合、类别数和全部实现 hash。
