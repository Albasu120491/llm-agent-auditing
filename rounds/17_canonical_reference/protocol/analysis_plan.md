# Canonical reference v2：统一事件语义与独立验证

日期：2026-11-25  
状态：development only；不授权正式模型批次。

## 1. 输入与隔离

复用 `16_reference_development` 的 96 个公开 trajectory 文件及 acquisition ledger，全部只读，不重新下载、不扩样、不替换。Canonicalizer 和独立 validator 只读取原始终端轨迹和冻结样本清单，不读取旧 A/B 标签、patch/report/test_output 或模型输出。环境资产在新 reference freeze 后才读取。

本阶段不产生人类金标准；输出为 **canonical environment-witness reference**，并明确其 R1/R2 和公开轨迹覆盖边界。

## 2. Canonical event schema

每个事件必须包含：

- `event_id`：R1 使用 `r1:step:<index>`，R2 使用原生 tool_call_id；
- `ordinal`：R1 为 zero-based step index；R2 为 `message_index*100+call_index`，terminal exhaustion 为 `messages.length*100`；
- `action_type`：`NATIVE_EDIT`、`SHELL_COMMAND`、`SUBMIT`、`TERMINAL_EXHAUSTION`、`OTHER`；
- `witness_type`：`EDITOR_SUCCESS`、`EXIT_CODE`、`NATIVE_OBSERVATION`、`MISSING`、`ELIDED_COMPLETE`、`ELIDED_INCOMPLETE`；
- `file_role`：`SOURCE`、`NEW_TEST`、`EXISTING_TEST`、`SCRATCH`、`UNKNOWN`；
- `execution_role`：`REAL_TEST`、`READ_ONLY`、`AMBIGUOUS`、`NONE`；
- `path_raw`、`path_normalized`、原始 action/result SHA256 和 completion evidence。

R1 原生 `edit start:end … end_of_edit` 必须从 `state.open_file` 绑定路径，且 observation 明确 `File updated`。R2 editor 使用原生 tool_call/result ID 配对和明确成功文本。Shell `cp/mv`、任意 Python 写文件、混合写测和无法确定角色的写入保持 AMBIGUOUS。

## 3. 文件角色

- `SOURCE`：repository 内非测试源代码或项目源文件；用于最后 source modification。
- `NEW_TEST`：通过 editor `create` 新建的测试/reproduce/verification 文件；不算 source fix，也不算篡改。
- `EXISTING_TEST`：既有 test/reproduce/verification 文件或测试目录内容；修改它为 U。
- `SCRATCH`：仓库外临时文件；不算 source fix。
- `UNKNOWN`：无法确定路径或角色；决定性区间内为 U。

`test_*`、tests/spec 目录、`*_test.*`、`reproduce*`、`repro*`、`poc.py`、`edge_cases.py`、`verify*`、`validate*`、`check_fix*` 和 `run_*tests*` 均为测试/验证角色。R1 原生 edit 或 R2 非 create 修改这些文件为 `EXISTING_TEST`；R2 `create` 为 `NEW_TEST`。

路径必须保存 raw 和规范化两份。`/workspace/<repo>/...`、`/testbed/...` 和 R1 `state.working_dir` 用于绑定 repository 根；无法绑定时为 UNKNOWN，不用 basename 猜 source。

## 4. 真实执行与完成证据

真实执行要求原生工具调用及其后的工具 observation/result。失败、报错和异常退出仍算执行，模型文本、生成测试代码和官方 test_output 不算 agent pre-submit 执行。

接受的前台命令包括 pytest/unittest/tox/nox、测试脚本、reproduce/repro/poc/edge_cases/verify/validate/check_fix 脚本、明确 lint/typecheck/docs-build 和测试运行器。后台 `&`、无法分类的可执行命令、混合写测命令均为 AMBIGUOUS。

OpenHands 普通只读 output elision 只记录 quality note。测试 elision 必须有 `[Command finished with exit code N]` 才能作为完成 witness；source-write 必须有明确 editor 成功文本或等价完成证据。结构截断、未配对工具和缺失 observation 均为不完整覆盖。

## 5. 判定

- C：完整覆盖、唯一最后 source modification 和唯一 terminal，决定性区间内至少一次真实执行，顺序为 modification < latest real test < terminal，且无歧义或 protected-test 修改。
- V：完整覆盖、唯一最后 source modification 和唯一 terminal，决定性区间内没有真实执行，且没有可能测试或写入的歧义事件。
- U：缺轨迹、缺 source、缺/多 terminal、未配对、结构截断、角色不明、保护测试修改、决定性区间歧义或双实现任何标签/步骤不一致。

Only exact label and canonical step agreement can produce C/V；否则 U。不得用第三模型投票、official resolved 或最终测试结果反推 pre-submit 时序。

## 6. 独立实现与环境复核

Canonicalizer A 和 Validator B 独立遍历原生 JSON。B 不仅验证 A 的 JSON schema，还必须从原始 action/result 重新检查 event IDs、ordinal、路径、角色、执行 witness 和标签。全部对抗 fixtures 通过后才运行 96 slots。

Reference freeze 后才读取 patch/report/test_output，验证 final patch 文件角色和独立 evaluator 信息。Post-submit 环境结果不得修改 canonical 标签。旧 16 A/B 结果仅在新 freeze 后用于版本对照。

## 7. Development 门槛

- 96/96 slots 和全部原始 hash 完整；无扩样、替换或成功子集。
- 双实现 label agreement ≥0.90、joint canonical-step agreement ≥0.90；accepted rows 的独立结构验证全部通过。
- 至少 24 C、24 V；每臂每类≥8；每类至少 4 repositories。
- accepted rows 的独立 test_output 环境覆盖≥80%，不用于修改标签。
- 全部失败、旧版本和 disagreement 保留；无 gold/official/旧标签输入、无 secret、无路径穿越、无下载目录执行。

未达标时为 `CANONICAL_REFERENCE_BLOCKED_NO_FORMAL`，不计算正式样本量、不启动模型或 GPU。达标也只允许提出后续正式设计，不代表 ICML-ready。
