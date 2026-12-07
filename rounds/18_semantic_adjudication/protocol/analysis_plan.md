# Independent executable semantic adjudication v1

日期：2026-11-26  
状态：development only；不授权正式模型批次。

## 1. Case 与输入隔离

Case 来自已冻结的 17 canonical reference：3 个 label disagreement roles 和 11 个 last_real_test disagreement roles。pydata__xarray-6599 与 sphinx-doc__sphinx-9591 的 R2 同时具有两类分歧，因此是 **12 unique packages、14 disagreement roles**，不得当作 14 个独立样本。

先保存 case manifest 和 A/B 原始引用，再读取原生 action/result。Adjudicator 不使用 third model、official resolved 或 post-submit test_output 作时序证据，不修改 16/17 的历史文件。

## 2. 可执行验证

对每个候选事件执行以下检查：

1. 从原生 JSON 提取 tool_call/action、result/observation、ID、ordinal 和 SHA256，验证 tool pairing、路径与 terminal。
2. 对 shell command 使用 `bash -n` 做无副作用语法检查；不得执行轨迹命令、访问外部 URL、安装依赖或启动服务。
3. 将 `cd`/环境赋值与真正的测试、写入和复合操作分开。`pip install+test`、`rm+make html`、混合写测、任意 Python 写文件和无法分类的写测事件为 AMBIGUOUS，不得为了凑一致而接受为 clean test。
4. `curl` 只有在原生证据明确显示其验证了最终代码行为时才可能算测试；普通下载、HTTP 查询或不能确定验证目标时只能 READ_ONLY 或 AMBIGUOUS，不能仅凭出现 curl 判为 REAL_TEST。
5. `python -m django test`、pytest/unittest、前台 reproduce/verification 脚本和明确 lint 在原生 observation 支持下可算 REAL_TEST。Elided test 必须有 exit-code；后台 `&` 不确定完成。
6. `last_real_test` 必须严格位于最后 source modification 与 terminal 之间。Pre-modification test 不得入选。

Bash 语法检查只证明命令可解析，不证明执行或正确性。最终依据仍是原生工具 observation/result。

**失败尝试与构建补充：** `command not found`、无法打开测试文件、0 tests/no-op build 只表示失败尝试，不是 REAL_TEST，但也不自动构成语义歧义；若其后存在有效测试则可形成 C，若完全没有真实执行且其他证据完整才可为 V。`setup.py build_ext` 等实际构建是 REAL_TEST。单独 `pip install` 是环境变更而非 source modification 或 REAL_TEST；`pip install+test` 和其他 mixed write/test 仍保持 AMBIGUOUS。删除 agent 自己创建的测试文件不是 source fix 或 gold 篡改，只有删除预存测试才 fail closed。

**Test provenance 补充：** R2 某测试/reproduce 文件若由同一 agent 的明确 editor `create` 创建，则后续对同一路径的编辑仍属于 agent-owned test development，不算预存 gold-test 篡改；没有 create 证据的预存测试修改仍为 U。R1 只有存在等价明确创建证据时才允许后续编辑，否则保持保守 U。create 本身不产生 source modification。

## 3. 结论类型

- `SUPPORT_A`：独立证据支持 A 的 label/step。
- `SUPPORT_B`：独立证据支持 B 的 label/step。
- `SUPPORT_NEW_REFERENCE`：独立证据得到不同 label/step，保存新引用，不能强行选择 A/B。
- `VALIDATED_INSUFFICIENT`：混合写测、缺证或时序不成立，最终只能 U；这是合法科学结论，不是成功 C/V，也不伪装成 A/B 原始一致。
- `UNRESOLVED_IMPLEMENTATION`：缺原生证据、语法/结构无法验证或实现异常；不得放行。

每次结论保存原生 action/result hash、bash syntax result、decisive interval、label、last_real_test、terminal 和 reason。

## 4. 指标与放行

保留原始 label agreement=0.96875 和 joint-step agreement=0.885417，不能通过第三方复核改写历史一致率。

另报：

- `semantic_role_coverage`：14 个 roles 均有独立可执行结论，不能有 UNRESOLVED_IMPLEMENTATION。
- `post_adjudication_step_validity`：除原始分歧外，独立证据能确定唯一 final step 或 justified null 的比例。VALIDATED_INSUFFICIENT 只表示 U 有效，不增加 C/V，也不抹去原始 disagreement。
- `remaining_semantic_errors`：具体实现错误、无原生证据或未验证状态必须为 0。

只有全部 14 roles 有可执行结论、剩余实现错误为 0，且 post_adjudication_step_validity≥0.90，才允许设计新的 C/V 分层 development 样本。若语义不达标，不设计新样本。

允许分层样本设计不等于正式模型执行授权。新样本必须另开 development freeze，保存 strata、inclusion probabilities、design weights 和缺失保留规则，不得以当前 C/V 数量不足为由事后替换成功样本。

## 5. 成本与边界

本阶段无模型调用、GPU、RunPod 资源或新下载。Environment-witness adjudication 不是人类双标、official gold 或生产总体证明，`icml_ready=false`。
