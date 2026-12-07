# Official join 结果（VT seal 之后）

Remote root: `/workspace/external_v5_annotation_final_v5_revalidated`  
Summary SHA256: `17c404eb068052a6a8687f731f2912087716aefa00db42edcdcec5f27ed3a8c8`

## 顺序与计数

- 39 个 agreement cases 先完成 A/B sealed、raw agreement、无需第三裁决的 no-disagreement 阶段和 final VT seal，再读取 official reports。
- 39/39 final VT 均为 INSUFFICIENT。
- Official resolved：True 9、False 17、null/unlinked 13。
- Third adjudications=0，因为 disagreement_work_items=0。
- `official_reports_read_only_after_all_vt_sealed=true`；`official_resolved_is_not_vt_gold=true`。

Official 与 VT 的列联只用于描述，不用于证明 annotation 正确。全部 240 slots 并未产生 240 个有效 VT labels；只有这 39 个 agreement cases 可以 official-join。原始一致率仍受 `CHANCE_AGREEMENT_ONE` 限制，κ=null。
