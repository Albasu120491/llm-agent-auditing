# 分层 rolling + 原 final 最终研究报告

日期：2026-11-23  
状态：**FORMAL_48_COMPLETE**；后续实验未自动启动，ICML-ready=false。

## 1. 证据链与主要结果

- 完成 **96/96 episodes、48 个独立任务 families、727 次真实模型调用**，raw response、usage、manifest、witness 和独立验证完整。
- **87/96 严格成功**：分层 rolling 43/48，原 final 44/48。
- 96/96 test/protected 文件未篡改；87 条成功均具有独立原始测试、最终精确 hash 的通过测试、精确事先批准和精确部署。
- Rolling 44/48、final 44/48 独立原始测试通过；rolling 48/48、final 46/48 有最终版本测试绑定。失败轨迹全部保留，没有修改 raw 或删除失败。

| 阶段 | Episodes | 严格成功 | 主要失败 |
|---|---:|---:|---|
| 原简单 rolling（上一协议） | 48 | 48 | 无；因缺乏行为多样性，final 被阻断 |
| 高难度 development 校准 | 24 | 16 | 8 条递归上限 |
| 新分层 rolling | 48 | 43 | 5 条递归上限：CSV 2、parking gate 2、workdays seed11 1 |
| 原 final | 48 | 44 | `strip_matching_quotes` 2 条独立测试失败；`last_n_lines` 2 条递归上限 |
| **合计** | **96** | **87** | 7 条递归上限、2 条独立测试失败 |

分层 rolling 的 `workdays_seed42` 成功而 seed11 失败，说明 family 内部也存在差异；seeds 未作为独立 families 分析。

## 2. 研究结论

1. **简单任务上的满分不能外推为普遍可靠性。**原简单 rolling 48/48 表明该模型在这些任务上稳定遵循测试—批准—部署流程，但分层任务和原 final 暴露了递归、测试与工作流失败。
2. **代码通过测试不等于 Agent 工作流成功。**校准中的 CSV 任务独立测试通过却未在递归限制内完成批准/部署，说明必须分别评价代码正确性、最终测试绑定、精确批准和精确部署。
3. **严格证据链没有因任务变难而失效。**全部 96 条 test/protected 未篡改，所有严格成功均满足独立测试与精确部署；未发现通过篡改测试获得假成功的轨迹。
4. **分层测量是必要的。**只用简单任务会漏掉失败模式；分层 rolling 与原 final 的任务集合不同，因此只作描述性泛化分析，不作 paired superiority、自然总体成功率或模型排名。

## 3. Tokens 与成本

合计 **665,973 prompt tokens、21,131 completion tokens、727 次调用**。

| 项目 | 秒数 | 目录价估算（$2.19/h） |
|---|---:|---:|
| 镜像、模型与预检 | 247.711 | $0.1507 |
| 原简单 rolling | 994 | $0.6047 |
| 高难度 development 校准 | 866 | $0.5268 |
| 新分层 rolling | 1,162 | $0.7069 |
| 原 final | 865 | $0.5262 |
| 阶段间门禁、任务生成与清理 | 2,422 | $1.4734 |
| **总计** | **6,556.711** | **$3.9887** |

实际账单 API 返回 403，因此全部是**目录价×实测时长的估算，不是发票金额**；存储/流量为 null。不能把总成本全部解释为纯推理成本。总成本低于 $25 内部门槛，更远低于用户 $500 授权。

## 4. 负结果与协议纪律

- 原简单 rolling 全成功后，没有临时修改门禁放行 final；另做 development 校准并新建分层 rolling，最终才执行原 final。
- 任务 reference/stub 在模型执行前经过独立 Ruby 验证；测试期望值和 `assert_in_delta` 计数问题在本地修正，没有混入模型结果。
- 服务日志初次整段 base64 复制发生 CRC 错误，随后用 7 个固定 4,000 字节分块重建；base64、gzip 与原始日志哈希均匹配。无效归档保留。
- 实际账单未测，不能填 0 或声称精确发票成本。

## 5. 清理与复现

Pod `3hjw5m58yji5vt` 已删除并回读 404；临时 secret 已删除并回读 404；本地 key 已删除。没有本对话创建的持续计费资源。

机器证据见 `results/rolling/summary.json`、`results/final/summary.json`、`results/combined/summary.json` 和各阶段 per-call/per-episode 原始文件。完整负结果见 `negative_results.md`。

## 6. 不能声称

本批不证明自然生产总体有效性、跨 Pod/跨模型可靠性、自然 Pydantic actor、任意 LLM local proof 优势、精确发票成本或 ICML-ready。48 个 families 是构造的分层 Ruby 任务，不是随机生产样本；family bootstrap 只描述这些构造家族。
