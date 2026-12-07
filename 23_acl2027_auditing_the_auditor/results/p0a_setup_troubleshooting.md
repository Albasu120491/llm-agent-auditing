# P0-A Pod Setup 故障排查记录（复现性）

日期：2026-12-05
Pod：`0xr2mwx668t9yv`（A100-80GB，US-WA-1，$2.19/h，image runpod/pytorch:1.4.1-cu1281-torch280-ubuntu2404）

## 关键发现：stop/start 重置 container disk
- v6 停止时"120GB 盘保留"保留的是 volume 配额，**container disk（/workspace 在 overlay 上）内容被重置**。重启后 /workspace 空（16M），vLLM/32B 模型全失。需重新安装 + 下载。
- 教训：RunPod pod stop/start 不保留 container disk 内容；持久化需 network volume。后续 P0-A 模型下载在 container disk，完成后若 stop 会再丢失。

## torch 残留混合损坏 bug
- 镜像预装 torch **2.8.0+cu128**；`pip install vllm==0.32.0` 硬 pin **torch==2.13.0**（+torchaudio==2.11.0, torchvision==0.28.0, triton==3.7.1），升级 torch 但**未清除 2.8.0 残留文件**。
- 症状 1：`import vllm` → `AssertionError: duplicate template name`（torch._inductor flex_attention）。根因：2.13.0 把 flex_attention 移到 `kernel/flex/`，残留旧 `kernel/flex_attention.py` 被 lowering.import_submodule 双重导入注册同名模板。
- 症状 2：删旧 flex_attention.py 后 vllm import OK（ModuleNotFoundError 被 except ImportError 捕获），但 serve 崩于 `torchaudio/lib/_torchaudio.so` 加载失败（torchaudio 也是 2.8/2.13 混合）。
- **修复**：清洁重装——rm torch/torchaudio/torchvision/functorch/torchgen/torchcodec 目录 + dist-info，`pip install torch==2.13.0 torchaudio==2.11.0 torchvision==0.28.0`。
- v6（2026-11-30）成功是因当时 pip 解析的 torch 残留状态不同；本次全新装触发混合损坏。

## serving 配置（复刻 v6）
- vLLM 0.32.0 guided decoding（response_format=work['response_format'] json_schema，候选 const 绑定）。
- max_model_len 32768, gpu_memory_utilization 0.92, dtype bfloat16, port 8000, --api-key 临时 token（/workspace/p0a_key，chmod 600，不落工件）。
- 模型按 HF snapshot 路径 serve（revision 记录于 /workspace/p0a_7b_revision）。
- 本地 guided runner（work/p0a_run_grid.py）经 RunPod proxy 调用；prompts 留本地。

## 自治 orchestration
- watch_7b.sh：等 7B 下载完 → 生成 key → 起 vLLM。
- reinstall_torch.sh：清洁重装 torch 栈 → VLLM_IMPORT_OK 标记。
- watch_serve.sh：等 VLLM_IMPORT_OK → 重启 serve 7B。
- 磁盘管理：7B/14B/32B 顺序 download→run→delete（120GB 盘）。

## 待验证
- 重装后 vllm import + serve 7B 正常 → proxy 可达 → guided smoke → 48 包网格。
- proxy URL 格式：https://0xr2mwx668t9yv-8000.proxy.runpod.net（待 serve 起来后核实）。

## 解决方案（已验证）
1. **torch 清洁重装**：rm torch/torchaudio/torchvision/functorch/torchgen/torchcodec + dist-info，`pip install torch==2.13.0 torchaudio==2.11.0 torchvision==0.28.0` → VLLM_IMPORT_OK 0.32.0。
2. **HF 下载**：CLI 是 `hf` 非 `huggingface-cli`（首次静默失败根因）。**xet 大文件未认证静默失败**（blobs 仅 12M，safetensors 是指向 xet chunk 缓存的符号链接）→ 必须 `HF_HUB_DISABLE_XET=1` + `snapshot_download(force_download=True)` 经纯 HTTP 下载真实权重（7B blobs 16G）。
3. **Cloudflare 1010**：RunPod proxy 对 Python-urllib 默认 UA 的 POST 返回 403 error 1010（浏览器完整性检查）→ runner 加浏览器 User-Agent 头绕过。GET /v1/models 不受影响。
4. **pkill 自匹配**：`pkill -f 'vllm serve'` 会杀含该字符串的 exec 自身 → 用括号正则 `pkill -f 'vllm[ ]serve'` 避免。
5. **proxy 验证**：https://0xr2mwx668t9yv-8000.proxy.runpod.net/v1/models 本地可达；7B guided smoke 成功（vt=V, schema_valid=True, comp=503, finish=stop）。
6. **7B serving**：revision a09a35458c702b33eeacc393d103063234e8bc28，max_len 32768，gpu_mem 0.92，BF16，guided json_schema（复刻 v6）。