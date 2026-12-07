# 最终文字—机器一致性复核

日期：2026-11-24  
范围：checker v5、自然 PydanticAI/A100/H100、受控 LLM local-proof final、外部 A/B revalidation、official join、Qwen/GLM direct/local/cascade、成本、负结果和复现清单。

## 独立复核结论

独立只读复核未发现高严重度数值不一致或科学过度声称。受控 final 的 family/repeat 范围、ICC、差值、bootstrap/permutation/Holm 结果、调用/token/cost，外部的 A/B 106/46、39 pairs、official 9/17/13、GLM 125/176 与 51 missing，以及 checker/natural 的机器计数均与对应 summary 一致。未发现把独立模型盲标写成人类双标、把 official resolved 当 VT gold、把公开有限总体写成生产总体、把有限 checker 写成全局 soundness 或自动设置 `icml_ready=true` 的问题。

## 发现的问题与处理

| 问题 | 处理 |
|---|---|
| `experiment_registry.json` 仍写 A direct running/local pending | 日期更新为 2026-11-24，external 改为完成但无可识别 C/V pairs 的负结果；delivery 在最终备份/清理期间保持 in-progress，最终状态由 registry 与 cleanup 文件共同给出。 |
| Natural 文档仍写 H100 未执行、variance `NOT_MEASURED` | `natural_pydantic/negative_results.md` 和 A100 `decision_report.md` 明确标为写作时点历史状态，并指向已完成的 hardware comparison；没有改写旧实验数值。 |
| Natural manifest 含上述叙述文件 hash | 原始 manifest 保存为 `reproducibility/natural_manifest_pre_delivery.json`；独立更新器只允许两份叙述文档和两份 Pod cleanup session 变化，其余文件变化即拒绝。第一次更新后 10,911/10,911 hashes 匹配、secret findings=0；cleanup 后再执行同一验收。 |
| Generic `external/results/summary.json` 保留预标注零值 | 原始文件逐字节保存为 `summary_prospective_historical.json`（SHA256 `1ff9e44cf39a34ef6f60d119e2d32028ebaae40c00c8651e0a42291259f656f6`）；当前入口增加 `historical_superseded=true` 和 final gate 指针，不把历史零值混入最终结果。 |
| GLM `UNRESOLVED` decision 可能被误读为科学 INSUFFICIENT | 顶层负结果明确区分 output decisions 与科学分解：direct/cascade 13 INSUFFICIENT + 41 NO_VALID_OUTPUT；local 6 INSUFFICIENT + 54 NO_VALID_OUTPUT。 |
| Acquisition、172/240 progress 和 controlled final 报告含历史 pending 表述 | 保留历史记录并加 superseded/写作时点说明和最终 gate 指针；不删除失败历史，不重跑旧 final。 |

主报告生成后又做了一次独立只读数值审查，修正了四点：抽样写成 80 instances × 3 cells=240，而不是误乘 6 runs；核心结论明确 GLM 仍有 6 个缺参照的 COMPLIANT，不泛称所有输出均 abstain；把“任意 LLM 不可靠”收窄为受控 Qwen/GLM 不支持 local-only 优于 direct；Qwen/GLM 外部 token 与 GLM cost 改为 incomplete-usage 下的 known sums。上述均是文字修正，没有改变机器数据。

## 事后 agreement 补充

冻结 analysis plan 的正式一致率指标是三值 Cohen κ；初始计划中的 α/last-step 描述项另以 `external/results/annotation_agreement_supplement.json` 补齐，明确标记 `POST_HOC_DESCRIPTIVE_NOT_FROZEN_CONFIRMATORY`，0 模型调用、未读取 official、未修改标签或裁决。

- 三值 raw agreement=39/39，但 κ 和 nominal Krippendorff α 均为 `null`，原因是 `CHANCE_AGREEMENT_ONE`，不是 1、0 或未测量。
- Joint last-step 含 null 完全一致为 12/39，27/39 分歧；六个引用均非 null 的 9 对中 5 对一致。
- Execution outcome 一致 16/39，分歧 23/39；last_modification/test/submit 分歧分别为 24/8/3。
- 因此三值标签 100% 一致不能解释为步骤证据一致、标注可靠或外部有效性。
- 最终补充文件 SHA256=`5d9108335784f8fe332b3d18de9d570d0ad5509c0b882f57eb9c5c2e1a31c4bd`。两个手工传输失败版本保留但不进入分析；最终文件经分段及整包 hash 验收。

## 备份验收与清理

A-final 原始包首次验收发现 5 个 manifest-recorded AppleDouble 文件缺失，只有 19,241/19,246 payload hashes；原包和失败报告未修改。五个远端源文件经 regular-file 和 SHA256 核验后按原路径补齐，另建 complete 包并重新执行全部检查。最终 complete 包为 8,596,432 bytes、SHA256 `7eba843c54c5c272fe20dac89a5d994e595ec5a71fc9a562461a2013654642a1`，19,246/19,246 payload、19,247 files、20,780 raw TAR entries、response/usage、round-trip 和 secret=0 全通过；两次 rejected 打包也保留。

备份与总科学门槛通过后，四个本对话 Pod 均 delete 204/get 404，共享临时 secret 删除后列表为 0，本地临时 key 不存在。Natural manifest 在 Pod session 更新后再次通过 10,911/10,911 hashes 和 secret=0。实际证据见 `resource_cleanup.json`。

## 最终边界

本复核不将 `EXPERIMENTAL_GATES_COMPLETE_WITH_NEGATIVE_EXTERNAL_RESULTS` 解释为外部有效性成功，也不将受控 cascade 的改善外推到自然轨迹或生产环境。`production_external_validity=open`、`global_checker_soundness=open`、invoice=`not_measured`，`icml_ready=false`。最终总门槛、资源清理和全量文件清单分别由 `final_campaign_gate.json`、`resource_cleanup.json`、`delivery_manifest_summary.json` 给出；这些机器文件不构成自动 ICML 录用或论文级 readiness 判定。
