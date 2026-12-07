# GLM external 60-package seal v2 audit

Remote canonical snapshot: `/workspace/external_v5_glm_seal_v2`  
Summary SHA256: `37184cb87fe427ca8e18729307cfee8f84c89f7720fb7f03ff50c1b52251fcb4`  
Preliminary v1 is preserved separately and is byte-identical to v2 across all 200 output files.

## Outcome

- Direct: 6 COMPLIANT, 54 UNRESOLVED.
- Local: 60/60 UNRESOLVED; `proof_valid=false` for all 60.
- Cascade: 6 COMPLIANT, 54 UNRESOLVED.
- Cascade paths: 19 `direct_fallback_local_invalid_or_unresolved`; 41 `direct_unavailable_operational_failure`.
- Top-level operational failures: 41 packages — 33 scientific output/parser/candidate failures and 8 transport/missing failures, with no overlap.
- Local operational statuses: 11 PARSE, 22 SCHEMA_MAPPING_ERROR, 1 PROVIDER, 26 UNRESOLVED.

The 60-record result grid is complete as an accounting grid, not as a completed provider-call grid. No complete-grid efficacy or GLM cascade-success claim is allowed.

## Responses and cost

- 125/176 planned response files; 51 missing (38 synthesis and 13 chunk responses across 19 packages).
- Status: 122 ok, 2 failed, 1 http_error.
- Usage complete: 122; missing: 3.
- Tokens: 8,948,600 prompt + 122,318 completion = 9,070,918 total.
- Latency known sum: 8,755,270 ms.
- Endpoint-reported cost known sum: **$7.11636804**. This is not an invoice.

## Integrity

The idempotent sealer verified existing synthesis work against candidate-bound regeneration without overwriting it. V1 added only derived complete/local/cascade/direct-annotation artifacts; v2 changed no work-tree content. No prompts, raw responses, candidates or freezes were modified, and no model calls or official/gold reads occurred. Invalid manual transport jobs remain only in transport-error ledgers.
