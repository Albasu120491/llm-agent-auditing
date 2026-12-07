# A direct revalidation 全量结果

Remote root: `/workspace/external_v5_direct_A_v5_revalidated`  
Summary SHA256: `b7754a621a93ac4c5737d1b5919298c95be243d75b57a1d27bf0a50a5f575cc5`

## 原始与复核对照

- 原始 A：53 C、2 V、106 INSUFFICIENT、79 operational failure。
- Revalidated：106 SEALED（全部 INSUFFICIENT），134 OPERATIONAL FAILURE。
- **没有任何 C/V 被接受。** 原始 53 C 和 2 V 全部被拒绝；106 个 INSUFFICIENT 原样保留。

主要拒绝原因（可重叠）：

- 79：source annotation 或 candidate grid operational invalid。
- 55：存在未解决 candidate warnings。
- 37：C 在完整决定性区间内没有真实执行。
- 30：缺少唯一 submit/final boundary。
- 12：所选修改不是最新修改候选。
- 8：决定性区间包含 ambiguous test event。
- 4：最新修改为 ambiguous event kind。
- 4：submit/final boundary 未严格晚于最后修改。
- 2：所选测试不是决定性区间内最后真实执行。
- 1：V 与决定性区间测试候选矛盾。

## 科学后果

A/B revalidated 均没有 identifiable C/V pairs。外部 direct/local/cascade 的 ICC、false-C/V 或“准确率提升”不可定义。不能把 NO_VALID_OUTPUT 当 UNRESOLVED 制造一致率，只能报告 operational failure、UNRESOLVED agreement、missingness 与全 slot 保守界。原始 A/B direct labels 不能作为环境 VT 真值。
