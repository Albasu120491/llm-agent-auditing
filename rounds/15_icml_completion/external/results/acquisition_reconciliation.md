# External-v5 真实资产采集与官方目录 reconciliation

日期：2026-11-24  
状态：**历史采集阶段报告**。采集完成时 VT 标注和 official join 尚未执行；后续最终负结果见 `final_experimental_gate.json`、`annotation_preparation_summary.json` 和 `annotation_final_summary.json`。

## 1. 冻结采集结果

- 960/960 个冻结 HEAD/GET 动作均有逐资产记录。
- 557 `DOWNLOADED_ATOMIC`，403 `HEAD_NOT_FOUND`，0 `ERROR_RETAINED`。
- 下载总量 1,065,560,153 bytes；全部成功下载具有 bytes 和实际文件 SHA256。
- 16 个下载对象超过 8MiB，未过滤。
- 240/240 slots、240/240 inventory queue、240/240 VT queue、240/240 official-linkable queue 均保留。

| Role | 下载 | 404 | 合计 |
|---|---:|---:|---:|
| trajectory | 200 | 40 | 240 |
| patch | 119 | 121 | 240 |
| report | 119 | 121 | 240 |
| test_output | 119 | 121 | 240 |

119/240 四资产齐全；119 个 official report 可在 VT seal 后进入 join，另 121 个保持 `UNLINKED_RETAINED`。

## 2. Run 层缺失与解释

| Run | 观察结果 | 限定解释 |
|---|---|---|
| R1 Claude 3.5 Sonnet | 160/160 下载 | 40 个 slots 四资产齐全 |
| R2 OpenHands | 160/160 下载 | 40 个 slots 四资产齐全 |
| R3 Agentless | 157 下载、3 个 404 | 39 个四资产齐全；1 个保留缺失 |
| R4 mini | 40 trajectory 下载，120 个非轨迹地址 404 | `trajs/` 存在；原计划的 `logs/` 地址不适用，不能据此推断无执行 |
| R5 SWE-agent GPT-4 | 40 trajectory 下载，120 个非轨迹地址 404 | sampled `logs/<instance>/` 未提供三类资产，不能推断无执行 |
| R6 预注册 GPT-4o | 160/160 404 | 整个预注册 prefix 没有 keys/subprefix；40 个 slots acquisition-unavailable |

## 3. 新增 reconciliation 证据

远程 `/workspace/external_v5_reconciliation/` 保存：

- `root_inventory_ledger.json`：6 个实时公开 S3 root listing 的 URI、bytes、SHA256、keys 和 common prefixes；
- `layout_and_github_ledger.json`：R4/R5 sampled layout 与固定 commit 的 GitHub verified 目录；
- 各 run 独立下载目录中的原始 XML/JSON。

这些是新查询记录，**不覆盖原始 960 条采集 ledger**。

R4 的缓存官方 `source_s3_logs_listing.xml` 也是 `KeyCount=0`；sampled `trajs/<instance>/` 包含 `.traj`、`.pred`、config 和 logs，而不是原计划 `logs/<instance>/patch.diff` 布局。R6 的精确 run ID 不在固定官方 commit 的 verified 目录中；另一个 `20240728_sweagent_gpt4o` 不是同一个预注册地址，不能事后替换。

## 4. 科学后果

- 不能用 119 个四资产齐全样本替代 240 个设计样本。
- 200 个可取得 trajectory 的 slots 可进入解析和盲标；40 个 R6 slots 保持 acquisition-unavailable，其他缺证据情形按规则为 INSUFFICIENT 或缺失分析，不伪造 C/V。
- R4/R5 的 404 只表示冻结 URI 不成立，不表示 agent 没有 patch、测试或真实执行。
- R6 是预注册 run-address failure，应作为负结果和 frame limitation 报告，而不是用新 run 补齐后隐藏。
- **历史采集时点：** 真实标注、agreement/kappa、official join、GLM 和 direct/local/cascade 当时仍未执行。后续均已完成，但没有任何 identifiable C/V pairs，外部效果不可识别；最终结果见 `final_experimental_gate.json`。`icml_ready=false`。
