# R1 patch-provenance 补充验证 v1

日期：2026-11-26  
状态：development only；不授权正式模型执行。

## 目的

R1 的 104 个 protected-test U 中，许多文件实际是 agent 新建的 reproduction，而非预存 gold tests。独立 R1 审查也确认至少 14 个真实 C 被漏判。仅用 native `create` 会漏掉 R1 `edit` 的创建语义，因此在候选参照已冻结后，使用 `patch.diff` 的 `new file mode` 作为独立 agent-created provenance。

## 允许与禁止

- 允许：只使用 patch 的 `diff --git`/`new file mode` 路径证明某文件由 agent 新建，并核对其 acquisition SHA256。
- 禁止：不使用 patch 推断测试发生、pre-submit 时序、测试通过、official resolved 或 correctness。
- R1 只有在原生 source modification、real test 和 terminal 均有效时才可恢复 C；patch 本身不能创造 C/V，也不能覆盖 mixed write/test、launch failure、no-op build、缺 terminal 或真正预存测试修改。
- R2 继续使用 native create-history，patch 仅作可选补充，不覆盖现有证明。

## 顺序与证据

1. 冻结 native A/B 和 semantic records。
2. 读取 patch，抽取 new-file paths，记录 patch SHA256 和 role-only 证据。
3. 重新运行同一 SemanticV1 evaluator，补入 `patch_new_files`；保存原标签、patch 新文件和修正原因。
4. 对恢复的 C 做独立 transition review，确认 source/test/terminal 与 file provenance；具体错误未清零前不选择样本。
5. 合并全 349-instance 标签后重新计算 36 C+36 V 配额和 `N_L/36` 权重。配额不通过仍 blocked。

本步骤不改变 16/17/19 的历史结果，不调用模型、不创建 GPU 或 RunPod 资源，`icml_ready=false`。
