# ICML completion campaign

日期：2026-11-23  
状态：执行中；internal budget cap $400，生产总体与全局 soundness 保持开放。

## 科学边界

本 campaign 分为 checker_v5、自然 Pydantic、任意 LLM local proof 和公开 SWE-bench 外部验证。目标是完成预注册 experimental gates，而不是保证录用或把有限实验写成生产总体/全局 soundness。

所有旧 raw/final 只读，不重跑或改名晋升。新实现、任务和 run 全部在本目录与新版本代码中。最终状态分为实际通过的 experimental gates、production_external_validity=open、global_checker_soundness=open 和单独论文级 icml_ready 审查。

## 当前 provider 证据

GLM-5.3 公共端点 smoke 已 COMPLETED：44 tokens（27 prompt + 17 completion，其中6 reasoning），`output.cost=$0.00006193`。后续保存逐调用 usage、endpoint-reported cost 和延迟，不把价格推导或目录价当发票。

## 晋升纪律

- 先本地 fake/unit tests 和真实 smoke，再执行 development、rolling 和 sealed final。
- 任何 rolling 后方法变化均另开 development；不删除失败、不用重跑消除错误、不按 gold/correctness 路由。
- 所有成本包含失败、重试、启动、空闲和清理；缺 usage/账单保持 null。
- 外部独立模型盲标不冒充人类双标，公开有限总体不外推生产总体。
