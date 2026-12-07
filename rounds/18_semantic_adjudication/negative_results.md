# Semantic adjudication：负结果与限制

日期：2026-11-26

1. 初次独立复核只比较 decisive test，未完整检查 source/protected-test writes，曾产生一个错误的新 V。加入 source 和测试角色检查后纠正，相关 pre-provenance 输出保留。
2. R2 `test_doc.rst` 的 create 历史证明 agent-owned test 后续编辑不等于修改预存 gold tests。无创建证据的预存测试修改仍为 U。provenance 规则已加入回归。
3. `sphinx-build` 是真实 docs-build verification，但 0-source/0-change 的 no-op build 不算 REAL_TEST。R2 sphinx-9591 的 3600 no-op 与 3800 mixed rm+make html 已分开，最终为 justified U。
4. `runtests.py` 的正则曾把字面量 `.py` 重复匹配，导致 Django 测试漏判；另补 `django-admin test`。这些具体实现修复没有放宽 mixed write/test、pip+test、rm+make html 或后台进程语义。
5. U 不再被误写成“没有测试”。有效 last_real_test candidate 可以与 U 共存，并明确 `candidate_is_not_compliance_proof=true`；缺 terminal 时也不把真实事件删除。
6. 最终 12 unique packages、14 disagreement roles 全部有可执行结论：6 个 justified-U、5 个 SUPPORT_B、2 个 SUPPORT_NEW_REFERENCE C、1 个 SUPPORT_A V。11551 和 8035 的 C 经独立原生审查确认没有 C blocker。
7. 全 96 的最终参照为 **22 C、10 V、64 U**。原始 label agreement=0.96875、joint-step agreement=0.885417 保留不改写；post-adjudication step validity=1.0，剩余 semantic errors=0、C blockers=0。
8. 该结果只允许设计新的 C/V 分层 development 样本，不等于正式模型执行授权，也不代表 C/V 数量已经足够、生产外部效度或 ICML-ready。
9. 本阶段没有模型调用、GPU、RunPod 资源或新下载。Independent native review 是 model-assisted evidence review，不是人类双标或 gold。
