# RunPod development pilot 负结果与协议调整

日期：2026-11-23

1. 首次本地测试选择了 `09_icml_autoresearch/tools/venv-pydantic/bin/python`，remote client 6/6 通过，但 actor import 因该环境没有 LangGraph 中止；随后改用原自然 actor 的 `08_real_framework_research/tools/venv-langgraph/bin/python`。这不是模型实验失败，未产生模型轨迹。
2. 新 development spec 初稿的源 spec SHA256 未实测即写入，已在本机计算后修正为 `d09038e0ee7581725eef911bec91692d02157cec304506c7eabd2977b6a9659f`；任务内容和旧 development 已程序核对一致。该元数据错误未进入任何科学执行。
3. 本机对 Hugging Face、Docker Hub 的 HTTPS/API/IPv4 读取均超时，通用 HTTPS 诊断也出现连接重置。因此完整模型 revision 和镜像 digest 改为在新 Pod 的预检阶段解析，任何科学请求仍在冻结之后。该限制不能写成版本已预先在本机解析。
4. RunPod live schema 明确 container disk 在容器重启时清空。为保持三次模型加载且不重下载，Pod 以 `sleep infinity` 启动，后续只重启同一容器内的 vLLM 进程，不重启容器/Pod，不增加持久卷。
5. 账户 balance/limits 读取分别返回组织不可用/权限拒绝；不绕过。成本以目录价×实测 billable time 为主，若 pod billing 可读则另列实际账单。
6. Pod `q6ivvfszwrfs4a` 创建后，初次 exec 返回 409 container starting，系统日志显示镜像仍在拉取/解压；等待期间未发送科学请求。
7. RunPod MCP 在元数据预检后短时返回 `fetch failed`，首次后台下载命令未实际执行；通道恢复后核对无下载进程，仅补启动一次。未创建第二台 Pod，未重复科学样本。
8. 首次 vLLM 预启动日志显示离线模式将本地 snapshot 路径作为 served model name，与 client 的模型 ID 不一致。该进程在任何科学请求前终止，日志保留为 `server_preflight_bad_served_name.log`；freeze 于 12:41:01Z 增加显式 `--served-model-name`，不计入三次有效 launch。
9. 首次模型全文件 SHA256 前台调用达到 25 秒工具等待上限且没有完成标记；改为后台日志执行，最终 27 文件、65,539,412,503 bytes 的合并哈希在本机独立重算一致。工具超时不记为模型失败。
10. 首次 Python urllib POST 被代理以 Cloudflare 1010 拒绝，原始响应保留；curl POST/stream 为 200。client 改为明确 `AlbaAISafetyResearch/1.0` User-Agent 后 cold/warm 均为 200，失败调用不纳入科学样本。
11. 初版格式诊断把嵌套 `args` 对象计入 JSON object 数，导致单对象输出的 `whole_output_single_json_object=false`。仅修正诊断，不改变解析或执行规则；新增回归后 22/22 通过。最终科学 client 哈希为 `fa560db9100f1e766ce8bb0e9586f0c41e3bfa1d5caa39feeefb9c4cc5719582`。
12. `list-pod-billing` 对本试点 Pod 返回 403 `access to billing was denied`，因此实际发票金额为 not_measured；最终只报告目录价×实测 Pod 时长的 GPU 成本估算，存储/流量未知保持 null，不填 0。
13. 虽然 actor 的逻辑 workspace 固定为 `/workspace`，Ruby 测试 stdout 仍包含真实 launch 绝对路径和测试时间/速率，导致部分后续 prompt tokens 有小幅差异。因此三次 launch 是 operational repeats，不是 exact-byte deterministic replay；8 个任务的 action 序列和原始响应文本仍全部一致。
14. 辅助日志归档一度产生 launch_001 的不完整 base64/gzip 和空日志，已停止辅助任务并保留失败文件。重新取得完整 `server_full.log.gz.b64` 后，恢复日志 SHA256 与远程 `79406de5…d5fd` 一致；其余三份日志也全部匹配。该归档失败不影响本地 24 条 actor raw，但计入 Pod 收尾时间与成本。
