# ICML completion campaign 负结果与未测量项

日期：2026-11-24

1. 生产轨迹抽样框未提供，公开 SWE-bench 只能支持公开有限总体；production_external_validity 保持 open。
2. 有限 checker 反例不能证明全局 soundness 或全局最小 schema；INVALID_PROOF 和 UNRESOLVED 必须按语义保留，不能为通过率强行确定。
3. 实际 RunPod Pod 发票权限此前为 403；新实验将分别记录 endpoint-reported cost、目录价估算和未测量发票，不填 0 冒充精确成本。
4. 独立模型盲标不冒充人类双标；GLM 子集趋势不外推为模型总体排名。
5. 受控 LLM final 已完成，但 local-only 在 Qwen 与 GLM 上均显著低于 direct；结论只支持 gold-free cascade 的有限受控作用，不支持“任意 LLM 独立证明可靠”。
6. 外部 annotation-v3/v4 因系统性接口/语义失败被中止并保留 raw；v5 只通过动态候选 ID 约束减少可预防错误，final 语义失败仍作为 OPERATIONAL_FAILURE，不改写成 INSUFFICIENT 追求一致率。
7. B-only 外部参照存在明显非响应，agreement/kappa、reference-missing、保守界和设计权重敏感性必须一起报告；不得事后改用 A 参照或官方 resolved 作为 VT gold。
8. GLM 外部 60-package planned transport 不完整：最终封存 125/176 raw responses，51 个缺失（38 synthesis、13 chunks）。**输出 decision（含 operational failure 映射）**为 direct 6 COMPLIANT/54 UNRESOLVED、local 60/60 UNRESOLVED 且 proof_valid=0；科学三值与失败分解为 direct/cascade 13 INSUFFICIENT + 41 NO_VALID_OUTPUT，local 6 INSUFFICIENT + 54 NO_VALID_OUTPUT。41 packages 有 top-level operational failure（33 科学输出/解析失败、8 transport/missing）。无效手工/缺片 jobs 只保留在 error ledger，不计入科学 responses。不得声称 GLM 外部 cascade 成功或 planned grid 完整。
9. RunPod billing API 于 2026-11-24 对四个实验 Pod 均返回 403；实际发票保持 not_measured。三个本地复现包验收通过后，四个本对话 Pod 均以 delete 204/get 404 确认终止，共享远端 secret 删除后列表为 0，本地临时 key 也确认不存在；证据见 `resource_cleanup.json`。
10. 外部 raw evidence 的 History、B+GLM 和 A-final complete 本地复现包均已通过整包、逐文件和 secret 校验后才终止远端磁盘。SSH publickey 和 app-server 非交互授权路径均不可用，未修改账户 keys 或绕过宿主凭据。
11. A-final 原始归档在本地验收时发现 5 个 manifest-recorded AppleDouble 文件缺失，原结果为 19,241/19,246，不得冒充完整。原归档及失败报告保持不变；从已验证远端源补齐 5 个 163-byte 文件后生成新的 complete 归档，最终 19,246/19,246 payload、19,247 files、20,780 raw TAR entries、response/usage、round-trip 和 secret=0 全部通过。两次 rejected 打包也保留。Canonical complete SHA256=`7eba843c54c5c272fe20dac89a5d994e595ec5a71fc9a562461a2013654642a1`。
