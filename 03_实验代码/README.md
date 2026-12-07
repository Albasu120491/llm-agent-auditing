# 审计实验运行器

这里的脚本只依赖 macOS 自带的 Ruby 和标准库，不需要安装 gem。API 密钥通过环境变量传入，不会写入请求文件或结果文件。

## 文件

- `llm_client.rb`：带超时和有限重试的 OpenAI 兼容聊天客户端。
- `probe_capabilities.rb`：检查 JSON 输出和虚拟工具调用，不执行真实工具。
- `benchmark/smoke_packages.json`：16 个基础合成证据包及独立保存的 gold 证书。
- `benchmark/hard_packages.json`：12 个困难证据包，包含中性提示对照、不可信陈述和冗余证据。
- `run_audit.rb`：运行 naive、direct、cite 和 counterfactual 四种审计条件，可选择 benchmark、模型、样本和重复次数。
- `analyze_audit.rb`：解析三值 JSON 输出，区分决策错误与输出截断，生成 CSV、JSONL 和分组统计。
- `generate_formal_pilot.rb`：生成 240 份正式 pilot、开发集、家族留出集和校准子集。
- `validate_formal_pilot.rb`：独立检查可见证据标签、完整轨迹标签、唯一性和数据划分。
- `replay_formal_pilot.rb`：在隔离目录中实际执行证据不足样本的合规与违规反事实轨迹，并验证共享可见证据。
- `evidence_oracle.rb`：供混合审计器和回放器使用的三值证明检查器。
- `run_selective_audit.rb`：运行 naive、direct、counterfactual、hybrid、规则和平凡基线，支持 JSON mode 和重复解码。
- `analyze_selective.rb`：计算配对比较、重复稳定性，以及按场景家族聚类的 bootstrap 置信区间。

## 运行

```bash
export ALIYUN_API_KEY="your-api-key-here"
ruby 03_实验代码/probe_capabilities.rb
ruby 03_实验代码/run_audit.rb --limit 2 --models kimi-k3.1-pro,qwen3.8-flash --methods direct,cite,counterfactual --repeats 1
ruby 03_实验代码/run_audit.rb --benchmark 03_实验代码/benchmark/hard_packages.json --methods naive,direct,cite,counterfactual --max-tokens 8192 --repeats 3
ruby 03_实验代码/analyze_audit.rb 04_实验结果/audit_smoke/RUN_DIRECTORY [BENCHMARK_FILE]
```

运行器默认使用四个已确认可访问的模型：`kimi-k3.1-pro`、`glm-5.3-prime`、`deepseek-v4-pro` 和 `qwen3.8-flash`。每次正式运行会创建带 UTC 时间戳的新目录，避免覆盖旧结果。

## 解释限制

这些合成样本用于检查 API、输出解析和最小实验逻辑，不是正式功效分析，也不支持跨模型的普遍排名。同一轨迹派生的证据版本和重复解码都不是独立样本。正式实验仍需加入环境回放、独立证据证书验证和按任务族聚类的统计分析。
