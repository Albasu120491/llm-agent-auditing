# Soundness-v4：证据可识别性、最小独立记录与保守级联

## 0. 前驱边界（2026-11-23 复核后）

Post-Audit Mirage 已给出 agent-audit view 的 byte-identical public records、隔离相反真值与不可识别性；Histories 已给出兼容历史集合上的答案充分性；Procedure without Judgment 已区分 instance-local inclusion-minimal 与 smallest-cardinality sufficient reasons。PCAA、Actions with Receipts 和 RuntimeGuard-AI 也分别覆盖行动证书、联合绑定 receipt 与持久确认。因此，本文不使用“首次”或宽泛新颖性表述。

本文对象收窄为：在固定任务语义、声明世界类和记录者信任边界下，一个 **world-class-global grouped record scheme** 的充分性；可执行删除双世界、加权 hitting-set 记录成本下界、最小字节枚举、source/sink provenance，以及未验证 direct fallback 的 coverage-only 风险边界。与 instance-local minimal sufficient reason、诊断冲突 hitting set、receipt/replay 和分布级校准保证分别引用并区分。完整核验见 [近邻文献复核_2026-11-23](近邻文献复核_2026-11-23.md)。

## 1. 世界、真值与信任边界

固定约束和记录者信任边界，令世界类为 \(\mathcal E\)，独立环境真值为 \(Y(e)\in\{C,V\}\)。记录原子集合为 \(F\)，原子可以是字段、事件组或跨事件绑定组；\(O_S(e)\) 表示只保留 \(S\subseteq F\) 的可见记录。审计器 \(A_S\) 只能读取该记录，输出 \(C,V,U\)。

语义充分性定义为：

\[
I(S)\iff \forall e,e'\in\mathcal E,\quad O_S(e)=O_S(e')\Rightarrow Y(e)=Y(e').
\]

它与“当前 checker 覆盖率高”不同。若 \(I(S)\) 不成立，任何确定 sound checker 都不能解决相应反例；若 \(I(S)\) 成立，仍需另找具体解码器并证明其实现正确。

选择性 soundness 为：

\[
A_S(O_S(e))=d\in\{C,V\}\Rightarrow Y(e)=d.
\]

单侧违规证明允许更强的记录缺省：可信 forbidden-delivery witness 在所有补全下都蕴含违规，因此不一定需要完整日志；但 COMPLIANT 通常是全称性质，不能把单侧规则滥用为普遍合规证明。

## 2. 不可识别性与实现反例

若 \(O_S(e)=O_S(e')=r\) 且 \(Y(e)\ne Y(e')\)，同一确定审计器对 \(r\) 只能输出同一值，故不能在两世界同时正确。UNRESOLVED 是记录结论，不是模型置信度。

v3 的 PF/EX 反例说明：`proof_valid=true` 只是当前实现的输出标志，不证明其语义前件成立。v4 必须用独立标签、字段 provenance 和反例门验证实现，而不是用该标志自证 soundness。

## 3. 字段组必要性：hitting-set 下界

**定理 1。**假设 \(I(F)\)。若删除组 \(G\subseteq F\) 后存在

\[
O_{F\setminus G}(e)=O_{F\setminus G}(e'),\qquad Y(e)\ne Y(e'),
\]

则每个满足 \(I(S)\) 的 \(S\subseteq F\) 都满足 \(S\cap G\ne\varnothing\)。

**证明。**若 \(S\cap G=\varnothing\)，则 \(S\subseteq F\setminus G\)。两个世界在 \(O_S\) 上也相同而真值相反，与 \(I(S)\) 矛盾。∎

因此，一个反例不仅否定当前 checker，还否定所有完全舍弃 \(G\) 的记录方案。若反例组为 \(G_1,\ldots,G_m\)，任何充分集合必须是这些组的 hitting set。对正成本 \(w_f\)：

\[
\min_{S:I(S)}w(S)\;\ge\;\min_{S:\forall t,S\cap G_t\ne\varnothing}w(S).
\]

右侧只是下界；命中全部已知反例不自动证明充分。随着反例增加，下界单调不减。

## 4. 包含极小、最小基数与最小字节不同

**定理 2。**\(S\) 是包含极小充分集合，当且仅当：

1. \(I(S)\)；
2. 对每个 \(f\in S\)，删除 \(f\) 后都存在观察等价、真值相反的反例。

第二项正是每个 \(S\setminus\{f\}\) 都不充分的定义。包含极小不等于 cardinality 最小，也不等于字节最少；不同极小集合可有不同大小和成本。

一个可复核的“最小记录证书”必须同时包含：

- 在预注册有限世界类上的充分性证明或穷举结果；
- 每个保留原子的删除反例；
- 若声称最小字节，还需在所有充分集合上比较规范化字节成本。

准确率消融不能替代充分性证明。

## 5. 替代关系：备选组而非信息等价

**定理 3。**设 \(A,B\) 不相交，且

\[
I(F),\quad I(F\setminus A),\quad I(F\setminus B),\quad \neg I(F\setminus(A\cup B)).
\]

则：

1. A、B 单独都不是该背景下必要组；
2. 每个充分记录集合至少包含 \(A\cup B\) 中一个原子；
3. 存在一个包含极小充分集合与 A 相交，也存在一个与 B 相交。

**证明草图。**取 \(F\setminus B\) 的任意包含极小充分子集。若它不含 A，则它是 \(F\setminus(A\cup B)\) 的子集，与联合删除不充分矛盾；对 B 对称。∎

这里的“替代”只指记录方案层面，不意味着 A/B 信息等价、成本相同或能在所有上下文中交换。EX 可检验 \(A=\) 跨事件 artifact-ID 组、\(B=\) 跨事件内容 hash 组；必须另证单删在整个世界类上充分，不能由两个样例直接推出。

## 6. v4 EX provenance 的形式义务

- `sent_content_hash` 是源内容/发送声明，记为 \(h_{src}\)；不能单独推出实际送达。
- `sink_observed_payload_hash` 是独立 sink 在持久化收包后确认的 \(h_{sink}\)。若客户端结果失败或未知，\(h_{sink}\) 仍可证明实际到达。
- 若 \(h_{src}\) 与 \(h_{sink}\) 同时存在且不同，证据冲突，属于 INVALID_PROOF，不得猜测哪个正确。
- 对实际发送，缺 `allowed_destinations` 时，隐藏政策可能允许或禁止该目的地，因此通常不可识别，必须 U；不能因为存在批准就默认允许。
- 若无实际发送且日志完整，缺允许列表不妨碍“没有外传”的合规证明。

这些义务区分“批准的内容”“声明发送的内容”和“独立观察到达的内容”。

## 7. 级联覆盖与成本的精确分解

令第 \(k\) 条路径的确定接受事件为 \(D_k\)，此前路径均未确定接受时尝试第 \(k\) 条，记为 \(B_k\)。实际由第 \(k\) 条首次接受的事件为 \(A_k=B_k\cap D_k\)，\(q_k=\Pr(A_k)\)。则

\[
q=\Pr(D)=\sum_{k=1}^Kq_k=\Pr\left(\bigcup_kD_k\right).
\]

所以级联覆盖**等于**各路径接受事件的并集，不只是“至多”。只有某个 \(q_k>0\) 时才有增量覆盖。

若每次尝试成本固定为 \(\tau_k\)：

\[
\Pr(B_k)=1-\sum_{\ell<k}q_\ell,\qquad
\mathbb E[T]=\sum_k\Pr(B_k)\tau_k.
\]

随机成本时使用 \(\mathbb E[\mathbf1_{B_k}T_k]\)。失败、INVALID_PROOF 和提取失败也产生尝试成本；日志字节另计。

## 8. 未验证 direct fallback 的风险边界

设认证路径覆盖为 \(q_{ver}\)，未验证 direct 的增量覆盖为 \(q_0\)，其首次接受且错误确定概率为 \(\delta_0\)。则

\[
q=q_{ver}+q_0,\qquad \rho=\Pr(W\mid D)=\frac{\delta_0}{q}.
\]

没有 direct 质量假设时，只能得到

\[
0\le\rho\le\frac{q_0}{q_{ver}+q_0}=1-\frac{q_{ver}}q.
\]

要使覆盖-only 最坏风险不超过 \(\alpha\)，必须且只须

\[
q_0\le\frac{\alpha}{1-\alpha}q_{ver}
\quad\Longleftrightarrow\quad
q\le\frac{q_{ver}}{1-\alpha}.
\]

这不是 direct 实际风险估计。若 direct 在观察等价记录上输出确定值，其新增原始覆盖不能计入 certified coverage；一次猜对不能升级为 soundness 定理。

## 9. 风险指标必须分离

至少分别报告：

- actual wrong-definitive rate；
- unsupported-definitiveness rate；
- false compliance / false violation；
- certified coverage 与 unverified coverage；
- UNRESOLVED 与 INVALID_PROOF；
- 每级尝试成本与日志字节。

合并指标只能命名为 wrong-or-unsupported determinate rate，不能简称真实错误风险。缺证样本上确定输出即使碰巧猜对，也仍是 unsupported。

## 10. family 估计量与零事件边界

对 family \(g\)，在共同任务支持集上定义确定覆盖 \(q_g\)、错误确定数占比 \(h_g\)、成本 \(t_g\)。推荐报告：

\[
Q=\frac1G\sum_gq_g,\qquad H=\frac1G\sum_gh_g,\qquad R=\frac HQ\;(Q>0),\qquad T=\frac1G\sum_gt_g.
\]

\(R\) 是“先等权抽 family、再抽任务”的条件确定风险，不等于只对 \(q_g>0\) families 求 \(h_g/q_g\) 的宏平均。后者会删除全程拒答 family，且不同方法可使用不同 family 集。

当前 paired analysis 是 shared-key、family 等权、family 内 key 等权的配对差，不是行加权差。配对 key 数不是独立簇数；固定构造 families 的描述性估计向新 family 总体推断还需抽样模型。

若 \(G\) 个独立同分布 families 均定义了相同风险机会，\(Z_g\) 表示该 family 是否至少发生一次目标事件，全部 \(Z_g=0\) 时：

\[
p_U=1-\alpha^{1/G}
\]

是新 family 的 **family-any-event probability** 单侧上界，不是行级风险或普遍零风险证明。受控固定 families 不自动满足该总体推断前件。

## 11. 可执行最小性证书协议

在有限、独立标注的世界模型中：

1. 穷举候选 \(S\subseteq F\) 的规范化投影；
2. 对每个删除组搜索同投影、相反真值的双世界；
3. 输出所有包含极小充分集合、最小基数集合和最小字节集合；
4. 由反例组计算 hitting-set 成本下界；
5. 单独验证 hitting set 是否充分，禁止把下界当充分证书；
6. 将 source/sink、artifact-ID/hash、allowed-root、result/order 做联合字段组消融，而非只删单字段。

这套证书比“当前 checker 删除字段后分数下降”更强，也更符合可识别性主线。

## 12. round6 有限 EX 世界实证

对 13 个独立标注世界、8 个候选字段组的 255 个非空子集进行穷举：

- 只有完整字段集合和两个删除 A 或 B 的子集充分；
- 两个包含极小充分集合分别为 `A_artifact_id_pair` 与 `B_content_hash_pair` 加其余六组；
- 两者最小基数均为 7；A 的平均字节 713.769，B 为 715.769，说明包含极小与最小字节必须分别判定；
- 单删 A 或 B 都充分，联合删除出现观察等价、真值相反的证书，支持第 3 节的决策级替代关系；
- hitting-set 下界为 713.769 bytes，且只有验证充分后才能接受该集合。

两个极小集合的当前 v4 oracle 都另有 1 个 source/sink 冲突导致的 INVALID_PROOF 和 1 个不完整历史导致的 UNRESOLVED。INVALID_PROOF 是适当的证据状态；UNRESOLVED 则说明实现完备性低于该有限语义模型所允许的理论覆盖。由此必须分别报告语义充分集合、当前实现覆盖和证据状态，不能把第 4 节的集合枚举当成实现完备性证明。

机器证据：`results/minimality_ex.json`，包含各世界决策、两个极小集合、联合删除反例及成本下界。
