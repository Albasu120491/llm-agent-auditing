# Reference-development v1：负结果与限制

日期：2026-11-25

1. 首次主解析 v1 得到 95 INSUFFICIENT、1 VIOLATION、0 COMPLIANT。审计发现两个实现/语义问题：R1 原生 `edit` 尚未绑定 `state.open_file` 和 `File updated` witness；R2 `create` 新建复现测试被误当成修改既有 gold tests。v1 结果保留为 `primary_records_v1.jsonl` 和 `primary_summary_v1.json`，不进入最终参照。
2. v2 development 在 freeze 前澄清：新建复现测试不算 source fix 或 protected tampering；修改既有测试仍为 U；前台 reproduce/verify 命令可算真实执行，后台 `&` 不确定完成；R1 原生 edit 必须有原生路径和成功 witness。主解析 v2 为 43 C、15 V、38 U，但这不是最终参照，必须经过独立 B exact agreement 和 post-freeze 环境复核。
3. 96 slots、384 个资产动作全部保留。381 个对象下载成功，3 个 `HEAD_NOT_FOUND`，0 transport error，下载 28,471,555 bytes。`refdev_e08776cc30ec34b06717b554`（R1、sphinx-doc__sphinx-10435）缺 patch/report/test_output，trajectory 仍保留，未替换 instance。
4. 主解析 v2 的 V=15 已低于预注册 V≥24，R2 V=5 低于每臂 V≥8；因此当前已可预见 formal gate 不能通过。不得通过事后扩量、替换成功样本或放宽 V 的歧义检查来凑数。完整 B 和环境结果仍用于确认 blocked 原因。
5. 新旧外部 instances 无重叠，因此与旧模型 A/B 的逐 package 对照为 `NOT_APPLICABLE_NONOVERLAPPING_FRAME`，不伪造 agreement。
6. 本阶段没有模型调用、GPU、RunPod 资源或发票。公开 S3 下载不执行，下载目录不作为代码运行目录。
7. Environment-witness reference 不是人类双标、official resolved、生产总体 gold 或全局 checker soundness。R1/R2 的 witness-frame 限制始终保留，`icml_ready=false`。
8. 双解析器初版 exact intersection 为 0 C、6 V、90 U，但 B 对 47/48 R2 统一报 `truncated_observation`，可能包含实现误报。相关 provisional gate、B_v1 records、reference freeze 和 environment outputs 均已保留；在规则审计完成前不作为最终定稿，不扩量、不启动正式实验。
9. 后续只读审计确认 B_v1 把普通只读 `ls` 的中部 elision 错当全局结构截断。B_v2 改为只读省略记录 quality note，关键 test 省略要求 exit-code，source write 要求明确成功证据；27 tests、134 assertions 通过。47 个 R2 records 共 104 个 elision notes 被保留，剩余全局 `truncated_observation=0`。A_v4 同样通过 19 tests、32 assertions，A_v3 结果未改变。
10. 最终 A_v4 为 22 C、10 V、64 U；B_v2 为 37 C、11 V、48 U。Exact intersection 仅 **18 C、6 V、72 U**，label agreement=0.708333，joint-step exact=0.645833。R1 只有 6 V、没有 accepted C；R2 为 18 C、30 U。Disagreement types 为 label 28、last_modification 10、last_real_test 32。`final_development_gate.json` 为 **REFERENCE_DEVELOPMENT_BLOCKED_NO_FORMAL**，正式样本量计算未授权、未执行。
11. 24 个 accepted determinate records 的独立 test_output 环境覆盖为 100%，但这只是 post-submit evaluator 信息，不能证明 pre-submit 时序或修复双解析器分歧。V 只有 6，且仅覆盖 django 和 sphinx-doc 两个 repositories；C 只有 18，仍未达 24。
12. 多次 development 失败（A v1/v2/v3、B_v1、interface_v1、provisional gate）均保留。没有删除失败、替换成功样本、事后扩量、第三模型投票或将 disagreement 改成 C/V。
