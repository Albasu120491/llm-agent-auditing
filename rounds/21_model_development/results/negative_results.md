# Model development negative results and invalid lineage

日期：2026-11-26

## v1 smoke：不得进入科学指标

1. 两个人工重建 prompt 的早期调用已经在 `transport_errors.md` 中标记为 `INVALID_MANUAL_PROMPT`，不进入 direct/local/cascade、成本效果或一致性指标。
2. 后续 Qwen v1 调用 `cefd9b5f-59f9-4071-b4f5-8ec820effca9-u2` 的 `request.input.prompt` 与冻结 work 仍不完全一致；独立重算得到 request SHA256 `3c3705e3febce145cba74ce68f8a83fa782510a30169277ce0f602da9ab4313c`，而 work SHA256 为 `61b1dc34cd1468b09cbb22b88142f03bf6c09e0f7e541d20ae0e5dbd3d9f332f`。响应文本还不完整，按 transport/parse failure 保留。
3. GLM v1 调用 `aa495280-8869-4ef5-8b32-d994531dcf5e-u2` 的 prompt bytes 完全匹配，但 v1 prompt 要求复制 chunk SHA256，却没有提供该哈希。模型返回 `chunk_sequence=1`、`chunk_sha256=UNKNOWN`，严格解析必须拒绝。这不是可用的语义预测，也不计入 C/V 准确率。
4. v1 实现还在 smoke 审查中发现：R2 ordinal 被重新编号、local decision 可能写成 null、synthesis work 缺 native trajectory path、direct 独立复核失败会把错误 C/V 掩蔽为 INSUFFICIENT、R2 exhaustion terminal 不可引用、未强制最后源码修改、超长 event 未拆分。以上均在任何 72-package 网格之前发现，旧脚本和 raw responses 保留作负结果。

## v2 工程修复边界

- 新输入位于 `inputs_v2/`，新 work 位于 `work/*_v2*`，新响应必须位于 `responses/<model>/smoke_v2/`。v1 结果不覆盖、不改名冒充 v2。
- 72 个 v2 packages 的 676 个 chunks 已逐块验证 SHA256、UTF-8、24,000-byte 上限及二进制重组；78 个超长 events 被无损拆分。
- 初次独立重组检查把相同字节的 UTF-8 与 ASCII-8BIT Ruby String 判为不相等；改用二进制比较及 SHA256 后全部通过。没有修改科学输入来消除该检查错误。
- v2 smoke 只验证工程与语义路由，不是优效证据。development grid 在 smoke gate 前保持 blocked。
- `NO_VALID_OUTPUT` 与科学 `INSUFFICIENT` 分开；direct 的 unsupported C/V 不再被复核器改写成 INSUFFICIENT。
- 本文档中的无效调用成本可在总账中报告，但不得作为有效模型调用的分母或效果证据。

## v2 public-endpoint transport failures

- Qwen job `71e174bf-5367-4a06-b787-63c35905d8de-u1` completed with endpoint-reported cost `0.06435`，但 request prompt SHA256 `c4b5e58b2f6a93d6cb1b41c86f015abb9d0ccacd08da0d2cbfd2465ea1eafe18` 不等于冻结的 `68de57b0aaf5753bb1bd83c0774366a11fe816a1fa06a8908244e8d66549c527`，且输出不完整。保留 raw，排除科学指标。
- GLM job `a9033a74-0b4c-41c2-b013-e677387b198c-u2` completed with endpoint-reported cost `0.00556787`，提交 prompt 为 20,663 bytes，而冻结 work 为 21,101 bytes；实际 SHA256 `53e29bd04b81c836213fdabf5a7254153677fdfee71642659e255fda8d641212` 不匹配。保留 raw，排除科学指标。
- 两次 v2 调用均未自动重试，未进入 synthesis。它们证明“代理复制长 prompt”不是可复现 transport，而不是模型语义失败。

## 自托管运行时工程失败

- 新 Pod `36cm21cje9m61d` 的初始文件服务端口 8001 与镜像 nginx 冲突；改为 8002 的端口更新触发容器重建并清空临时盘。没有科学响应或本地冻结文件丢失，旧 token 作废并重新生成。
- 第一次 `pip install vllm==0.32.0` 因系统 PyJWT 缺 RECORD 文件失败；保留 `vllm.log`，改用独立 `vllm_retry.log` 记录修复。安装成功前不得运行 smoke。

## 自托管 v2 单窗口 schema failure

- 自动 runner 的 Qwen2.5 单窗口请求 exact-match、HTTP 200、usage 完整（6,459 prompt + 467 completion tokens），但模型在严格五键对象之外额外返回顶层 `chunk_sha256`。`model_v2_prepare_synthesis.rb` 正确拒绝 `wrong chunk keys`，没有生成 direct/local work。
- 该响应保留在 `responses/qwen2.5-32b-instruct-a100/smoke_v2/chunk_000000.json`，分类为 `SCHEMA_FAILURE`，不是科学 INSUFFICIENT，也不进入准确率。
- 不通过事后放宽 v2 schema 接纳该输出。后续 v3 将顶层 `chunk_sha256` 明确纳入六键 schema 并重新生成独立 work/raw；v2 与 v3 不混合计算方法效果。

## v3/v4 development 失败

- v3 单窗口工程路径通过，但 R1 long direct/local 分别出现非法 outcome 和 reference keys；R2 local uncertainties 不是字符串数组。R2 direct 在 `submit=null` 时输出 C，独立 oracle 以 `MISSING_TERMINAL` 拒绝，原始 C 作为 unsupported definitive 保留，未改写成 INSUFFICIENT。
- v4 guided JSON 消除了部分结构错误，但 R2 chunk 0 伪造 `r2:terminal:exhaustion`，ordinal=700，真实 package-level ordinal=2600；严格 native binding 拒绝整个 package synthesis。v4 不进入 72-package 指标。
- v5 改为 chunk stream 不含 exhaustion、synthesis 确定性注入，并以动态 guided schema 绑定候选。v5 的 smoke direct 仍可出现 outcome/proof mismatch，均保留为 unsupported，不用于证明 local 优效。

## v5 empty-schema provider failures

- R1 long local 的旧 schema 在 `real_tests.maxItems=0` 上同时含 `enum: []`，vLLM 两次 HTTP 500。旧 work/raw 保留；仅删除空 enum，accepted JSON semantics 不变，并在 `long_synthesis_v5_emptyfix/` 生成 amended work/response。
- 主网格启动后发现 continuation chunks 的同类问题。runner 被主动停止；52 个失败或尚未执行 work 被修复，7 个失败 responses 移至 `provider_failures_v5/` 原样保留。成功 work/response 未修改，恢复日志使用新文件，call ID 加入 response-format hash，避免覆盖旧 attempts。
- 这些是工程协议失败，不是模型语义准确率，也不计入 successful-call 分母。v5 grid 的 72-package 分母仍固定，所有后续缺失或无效输出记为 `NO_VALID_OUTPUT`。
- 恢复后另有两个 25,317-byte 高 token-density prompts 超过 16,384-token serving context，provider 返回 HTTP 400。runner 再次暂停；两个 responses 保存在 `provider_failures_v5/context16k/`。仅将同一容器的 vLLM `max_model_len` 提升至 32,768，模型 revision、科学输入和成功 responses 不变，不使用删除长样本的方式规避。
- 32K 首次启动因 7.77 GiB KV < 8.0 GiB 要求而失败，未接受请求；保留 `vllm_context32k.log`，随后把 `gpu_memory_utilization` 从 0.90 调至 0.92，使用独立 `vllm_context32k_mem92.log`。

## 模型 provenance 未决项

- 当前 Pod 的固定 Qwen2.5 revision 有 27 个文件、65,539,412,503 bytes，与历史数量一致，并成功加载服务。当前逐文件清单保存在 `results/model_file_manifest.json`。

## Synthesis Cloudflare 524

- 首轮 144 个 direct/local calls 中 131 成功、13 个 Cloudflare 524 源站超时。旧 retryable 集合未含 524，故这些 calls 只有一次 attempt；raw responses、retry-after 和 call directories 均保留于 `provider_failures_v5/cloudflare524/` 与原始 call roots。
- 已按既有 max_attempts=2 transport policy 增加 524，并以单并发、新 call root 执行第二 attempt。该传输重试不改变 prompt/schema，也不是为了提高语义质量的多轮采样；若第二次仍失败，保留为 `NO_VALID_OUTPUT`，不追加第三轮。
- 第二 attempt 仍连续 524 后停止代理重试，将仅 13 个失败 work 转到同一 Pod 的 localhost。第一次 localhost launch 因 work-root 拼写得到 `planned_seen=0`，第二次因 macOS `._local.json` AppleDouble 文件触发 UTF-8 错误，均未产生模型调用；清理元数据后正常执行。第一条成功 localhost 响应耗时 156.3 秒、9,036 tokens，证明 Cloudflare 120 秒限制是实际 transport 阻塞点。
- localhost 第二个响应达到 4096 completion-token 上限且 `finish_reason=length`。该输出即使 HTTP 200 也不合并为有效科学输出；不提高 token 预算，不删除失败，不以可解析 JSON 冒充 complete。
- 但旧 `combined_file_manifest_sha256=4d658115...` 的算法/逐文件历史未保留，常见序列化与原始字节串联均不复现。`model_identity_verification.json` 因此标记 `FIXED_REVISION_VERIFIED_LEGACY_AGGREGATE_UNRESOLVED`，不得声称旧新 Pod 权重已 bitwise 匹配，也不得把该未决项写成权重不匹配。
