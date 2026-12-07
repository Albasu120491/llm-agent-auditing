# B direct revalidation 全量结果

Remote root: `/workspace/external_v5_direct_B_v5_revalidated`  
Summary SHA256: `e32db2fefc4b73e600db76c29ebc89ae3ab39cfb43b1c4b012e20d16f3564887`

## 原始与复核对照

- 原始 B：63 C、46 INSUFFICIENT、131 operational failure。
- Revalidated：46 SEALED（全部 INSUFFICIENT），194 OPERATIONAL FAILURE。
- **没有任何 C/V 被接受。** 所有 63 个原始 C 均被完整候选时序复核拒绝；46 个 INSUFFICIENT 原样保留。

主要拒绝原因（一个 package 可有多个原因）：

- 131：source annotation 或完整 candidate grid operational invalid。
- 62：存在未解决 candidate warnings。
- 45：C 在完整决定性区间内没有真实执行。
- 29：缺少唯一 submit/final boundary。
- 21：所选修改不是最新修改候选。
- 7：submit/final boundary 未严格晚于最后修改。
- 5：决定性区间包含 ambiguous test event。
- 3：最新修改是 ambiguous event kind。

## 科学后果

B-only reference 仅有 46 个 UNRESOLVED，没有 identifiable C/V pairs。外部 direct/local/cascade 的 ICC、false-C/V 或“准确率提升”不可定义，不能通过把 NO_VALID_OUTPUT 当 UNRESOLVED 来制造一致率。后续只能报告 operational failure、UNRESOLVED agreement、missingness 和全 slot 保守界。此结果也是 direct model annotation 在公开自然轨迹上的重要负结果。
