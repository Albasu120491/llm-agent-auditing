# External-v5 复现备份

## History 静态包：采用最小复现导出

原始远端全量包：

- 源：`xbr27x356tz76c:/workspace/external_v5_repro_history.tar.gz`
- bytes：`46,975,922`
- SHA256：`7a99a871af5b57a136cbd4d610d02578175e103b573ee4042f6d16940bc472f7`

直接下载该包时，700,000-byte chunk 的 base64 输出为 933,336 chars，超过 harness 的 `maxModelBytes=50000`，因此没有任何本地全量分片被接受或伪造。`history_parts/` 保持为空，不构成交付物。

改为 `external_v5_repro_history_minimal.tar.gz`（预期 **7,472,698 bytes**，SHA256 `dd77a3ffd1f6e4fafad9dbd8d0163ed2a3c557b2f46c8936190a95edfc90bc18`，共 **208 chunks**，最后一片 20,698 bytes）：

- 保留所有模型 responses、usage、annotations、候选引用、原始 source SHA256、成本和 freezes。
- 请求 prompt、message batches、canonical NDJSON 和 chunk text 仅在能由公开资产与冻结代码重建时省略，并替换为 UTF-8 bytes + SHA256 descriptors。
- 源文件不修改；省略项和转换项均写入 `minimal_manifest.json`。
- 下载 chunks 为 36,000 bytes（base64 48,000 chars），确保低于 harness 上限；每片和整包均校验 SHA256。

公开 S3 原始资产不重复打包；通过 acquisition ledger 的 URI、retrieval/ETag/SHA256 重新取得。API key、secret、账户凭据不得进入备份。

后续另有独立 final 最小复现包，包含完成后的 v5、Qwen local/cascade、GLM seal、agreement/official join 和最终成本/门槛文件。任何包在本地整包校验前均标记为未完成。

## B+GLM 静态包（本地验证完成）

- 远端归档：`external_v5_repro_B_GLM_minimal.tar.gz`，预期 **7,584,280 bytes**、SHA256 `264ce090bce1d18124896f723ff9fa709be5efc6936f9aafea4151ffc2d6ea94`。
- 211 chunks（`chunk_00000.bin`–`chunk_00210.bin`），本地目录 `B_GLM_parts/`。每片验证 remote/local SHA256 与 bytes，整体验证后才接受。
- 内容包括 B 原始 annotations/calls、B complete-catalog revalidation、GLM raw/seal/evaluation、实现代码与协议；7,557 个 raw responses、15,534 个 usage fields 保留。
- `B_GLM_verification.json`：211/211 chunks 重组一致，17,658 个 exported hashes 全部通过，7,379 个 response texts、7,554 个 usage-bearing records，secret findings=0，tar 路径/链接检查通过。

## History 本地验证完成（2026-11-24）

- `external_v5_repro_history_minimal.tar.gz` 已由 208/208 chunks 重组，bytes/SHA256 与远端完全一致。
- `history_minimal_verification.json`：20,624 个 exported hashes 全部匹配，240 个 `OMIT_RECONSTRUCTIBLE_CANONICAL` 记录完整，secret findings=0，tar 路径/链接安全检查通过。
- `history_minimal_extracted/` 仅用于只读验证；没有执行其中的代码。分片目录和原始失败历史均保留，不删除。

## 事后 agreement 补充与本地执行环境

- `annotation_agreement_supplement.json` 是在 A-final 导出后由冻结的 39 个 agreement cases 确定性生成的事后描述结果，不冒充归档内原始实验输出；代码为 `03_实验代码/external_v5_agreement_supplement.py`，0 模型调用、未读取 official。最终本地/远端 SHA256 均为 `5d9108335784f8fe332b3d18de9d570d0ad5509c0b882f57eb9c5c2e1a31c4bd`。
- 长 base64 手工复制产生过两个无效/失配版本，保存在 external results 的 `annotation_agreement_supplement_failed_transfer.json` 和 `annotation_agreement_supplement_failed_reassembly.json`。最终文件经分段和整包 hash 验收，失败版本不进入分析。
- 本机 `/usr/bin/python3` 是 Xcode stub；最终 external/campaign 门槛使用独立 Ruby 执行器，supplement 则在已有 Pod 的 CPython 3.12 上以 `-I` 执行。未安装新依赖或修改系统 Xcode。

## A-final complete 本地验证完成（2026-11-24）

- 原始传输归档 `external_v5_repro_A_final_minimal.tar.gz` 保持 **8,897,576 bytes**、SHA256 `d5752e04f4b5aceab5b71952b145ba9b5ee4ded53c412f2c8ef5b2c8052ee2ea`；248/248 chunks 均匹配。但原始包只有 19,241/19,246 manifest payload hashes，5 个 AppleDouble 文件缺失，不能作为 complete 交付；失败报告保存在 `A_final_original_verification.json`。
- 五个对应远端源文件均为 regular non-symlink、163 bytes，SHA256 均为 `dfd817bade7b5b04980b479023820becf96b25c683d2fbe6ecf12cb8d6ee6d4c`。按原路径补齐后，未修改原归档或 `minimal_manifest.json`，另生成 canonical **`external_v5_repro_A_final_minimal_complete.tar.gz`**：**8,596,432 bytes**，SHA256 **`7eba843c54c5c272fe20dac89a5d994e595ec5a71fc9a562461a2013654642a1`**。
- `A_final_verification.json`：19,246/19,246 payload hashes、19,247 regular files（含 manifest）、20,780 raw TAR entries、1,533 directories、9 AppleDouble entries；7,671 omitted-prompt records 的 responses/usage/descriptors 全部通过，7,588 successful complete usage、79 HTTP error、4 transport error 均保留；secret findings=0，独立 round-trip extraction 通过。
- 两次 rejected 打包 `...complete_failed_missing_appledouble.tar.gz` 和 `...complete_failed_appledouble_round2.tar.gz` 均保留。`bsdtar -t` 会抑制五个补充 AppleDouble 路径的显示，因此最终验收使用直接 raw TAR iteration 和独立 Ruby extraction，不依赖显示计数。

## 资源清理完成

- 在三套本地复现证据和总科学门槛通过后，四个本对话 Pod 均 delete 204/get 404，共享临时 secret 删除后列表为 0，本地 `/tmp/alba_icml_completion_qwen_key` 确认不存在。
- 实际清理证据：`../resource_cleanup.json`。其他 Pod、账户 SSH keys 和公共 GLM endpoint 未修改。
