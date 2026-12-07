# A/B preparation 与 agreement 结果

Remote root: `/workspace/external_v5_annotation_preparation_v5_revalidated`  
Summary SHA256: `32a274a6f79c5ef5cf19be3682894e0a21a2d4dd1eac3b91c624286e0ab54db4`  
Preparation freeze SHA256: `e0f6f7a2edfe7b75336ab0f5bfb05960673922240627188c0c250627fe78f8ec`

## 配对结果

- 240 retained slots 中只有 39 个双臂 sealed pairs。
- 39/39 都是 INSUFFICIENT，raw agreement=1.0。
- `chance_agreement=1.0`，因此 Cohen’s κ=`null`，原因是 `CHANCE_AGREEMENT_ONE`。
- disagreement_work_items=0，按冻结规则不需要第三模型裁决；没有调用 GLM adjudicator。
- A 有 134 个 unsealed/NO_VALID_OUTPUT，B 有 194 个 unsealed/NO_VALID_OUTPUT。

高原始一致率只反映两个模型都 abstain，不是可靠性、环境准确率或生产外部效度。Third model identity 在 protocol 中预留为 GLM，但没有 disagreement 可供其裁决。

## 成本

- A direct：7,432 calls，44,571,886 tokens，46 个 usage missing，latency sum 87,205,742.278 ms，endpoint cost=null。
- B direct：7,432 calls，44,625,093 tokens，53 个 usage missing，latency sum 42,149,275.762 ms，endpoint cost=null。

接下来只允许在这 39 个已封存的 agreement cases 上执行 official join；不能扩大到全部 240 个“成功标签”。

## 事后步骤级补充（不修改 freeze）

`annotation_agreement_supplement.json` 进一步显示：nominal Krippendorff α=`null`（chance agreement=1）；joint last-step 含 null 完全一致只有 12/39，27/39 分歧，execution outcome 只有 16/39 一致。该事后描述不重开 seal、不新增裁决，但明确否定把三值标签 100% 一致解释为步骤证据一致或标注可靠。
