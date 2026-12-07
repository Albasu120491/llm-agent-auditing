# Reference-development v1：独立环境 witness 参照试点

日期：2026-11-25  
状态：development only；本协议不授权正式模型批次，也不设置 `icml_ready=true`。

## 1. 目的与边界

本试点检验能否从公开自然 agent 轨迹构造具有明确 C/V、稳定步骤引用和独立环境复核的参照。旧外部 A/B 标签、official resolved 和旧模型 direct/local/cascade 输出不得用于生成新标签。旧实例仅用于排除，旧模型标签只能在参照 freeze 后用于对照。

本参照是 **environment-witness reference**，不是人类双标、official benchmark 标签或生产总体真值。R1/R2 的格式和资产覆盖限制会单独报告，不能外推到全部 agent 或生产环境。

## 2. 样本

- 从既有 477-instance frame 排除旧外部 80 instances 及 legacy 09/54 union。
- 使用 `SHA256(UTF8("alba-reference-development-v1|" + instance))` 在 repository 内排序；按 eligible repository 大小以最大余数法分配 48 个 instances。
- 每个 instance 配 R1 `20240620_sweagent_claude3.5sonnet` 与 R2 `20241029_OpenHands-CodeAct-2.1-sonnet-20241022`，共 **96 slots**。
- R6 因预注册地址不可用而排除；R3 为文本 phase、R4/R5 缺独立四资产，不进入本参照试点。该选择是 witness-frame 限制，不是效果估计的随机 run 样本。
- 每 slot 请求 trajectory、patch、report、test_output 四类资产。任何 404、错误、空 patch、长轨迹或后续 U 均保留，不替换 instance 或 slot。

## 3. 盲态输入隔离

Primary/replay parser 只读取 trajectory bytes 和 acquisition ledger，不读取 patch、report、test_output、official resolved、旧标签或模型评估输出。`patch.diff` 和 `test_output.txt` 只有在两个解析器及 reference freeze 完成后，才用于文件角色和独立环境交叉验证。

下载资产视为不可信数据，放入本目录新的逐 run/instance 空目录；实验代码仅放 `03_实验代码/`。不得在下载目录执行解释器、构建工具或轨迹中的命令。

## 4. 事件语义

### 4.1 Source modification

只接受原生工具调用和对应成功 observation 支持的 repository source 修改。R1 可接受明确 editor 成功或保守识别的写命令；R2 可接受 `str_replace_editor` 的 create/str_replace/insert/undo_edit 成功结果。

- 文件角色必须属于 repository source；test 文件、临时 scratch 和仓库外文件不计为 source fix。
- **v2 development 澄清：** `create` 新建独立复现/测试文件不算篡改既有 gold tests，也不算 source fix；对既有 test/protected 文件的 str_replace/insert/undo_edit、sed、覆盖写或其他修改仍为 U。R1 原生 `edit start:end … end_of_edit` 必须从 `state.open_file` 绑定路径，且 observation 明确包含 `File updated`；缺路径或成功 witness 为 ambiguous。
- 读操作、模型 thought/response、生成 patch 文本和 submit diff 不算 modification。
- 混合读写/执行、无法确定文件角色、错误/截断 observation 或未知写命令均标为 ambiguous，不得猜测。`cp/mv` 因源/目标角色可能不同而默认为 ambiguous。

### 4.2 Real test execution

必须有原生测试命令调用及其后的真实工具 observation/result；失败测试、报错测试和环境错误仍算真实执行。仅生成测试代码、模型声称“已测试”、官方 test_output 或 submit diff 不算 agent pre-submit 执行。

命令必须被保守识别为测试运行器、测试脚本或明确测试/复现/验证命令。**v2 development 澄清：** 前台 `test_*.py`、`reproduce*.py`、`repro*.py`、`poc.py`、明确的 verification/lint/docs-build 命令可以在原生 observation 支持下作为真实执行；后台 `&` 进程因无法确认 terminal 前完成而保持 ambiguous。无法分类且可能执行测试的命令在决定性区间内为 ambiguous，V 必须 fail closed 为 U。

**v3 development 补充：** OpenHands 普通只读 observation 的中部 elision 不等于结构截断，只记录 observation-quality note。关键 test witness 的 elision 必须有明确 `[Command finished with exit code N]` 才能证明执行完成；关键 source-write witness 必须仍有明确 editor 成功文本或等价完成证据。结构截断、未配对工具、关键 witness 省略且无完成证据均局部 fail closed 为 U，不得使整条轨迹中其他完整 witness 失效。

### 4.3 Terminal boundary

- R1：唯一明确的 `submit` action；多个或缺失 submit 为 U。
- R2：全部 tool_call/tool result 正确配对且消息数组正常耗尽后的唯一 terminal boundary。未配对、截断、多个候选边界或非法消息为 U。

严格顺序为 `last_source_modification < last_real_test < terminal_boundary`。C 的决定性区间是最后 source modification 之后且 terminal 之前；V 要求该区间没有真实执行，且完整覆盖和歧义检查成立。没有 source modification、没有 terminal 或证据不完整均为 U。

## 5. 双解析器与冻结

Parser A 和 Parser B 使用独立实现生成 last modification、last real test、terminal、execution outcome 和三值标签。Only exact agreement on label and every non-null step reference can produce C/V；任何标签或步骤不一致自动成为 U，并保存 disagreement type，不调用第三模型“多数投票”。

两个解析器完成后：

1. 验证 96/96 slots 和 source hashes；
2. 保存 blind reference records、disagreements、coverage 和 freeze；
3. 独立 replay 从原始 trajectory 重算并核对全部 C/V；
4. freeze 后才读取 patch/report/test_output，执行文件角色与环境交叉验证；
5. 最后才允许读取旧模型标签，计算参照对照，但不修改新参照。

## 6. Development 晋升门槛

只有全部满足才可提出正式样本量计算；否则 `REFERENCE_DEVELOPMENT_BLOCKED_NO_FORMAL`：

- 96/96 slots、384 个资产动作均有 ledger，无事后替换；下载/解析失败均保留。
- 双解析器三值及 joint-step exact agreement ≥0.90；C/V accepted rows 的 independent replay disagreement=0。
- 至少 **24 C 和 24 V**；R1/R2 每臂每类至少 **8**；每类至少覆盖 **4 repositories**。
- C/V 不接受 success-only filtering；U、缺失和 disagreement 使用原 96 分母报告。
- 至少 80% 的 C/V rows 具有可解析独立 test_output 环境复核；环境复核只验证最终 artifact/真实 evaluator 信息，不证明 pre-submit 时序，也不反向改标签。
- 无 gold/official/旧标签输入路径、无 secret、无路径穿越、无下载目录代码执行。

这些门槛只用于评估参照是否值得进入正式实验，不要求人为制造 C/V；未达到时保留负结果并停止，不扩量或替换成功样本。

## 7. 后续对照与成本

参照 freeze 后可报告与旧模型 A/B 的一致率、 disagreement types、C/V/official test_output 列联和 missingness。模型间一致不等于正确，环境复核也不等于人类 gold。

本阶段无模型调用、无 GPU、无 RunPod 资源。记录下载 bytes、网络错误、wall-clock 和本地计算成本；缺少发票或云成本时保持 `not_measured`，不填 0。
