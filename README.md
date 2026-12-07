# LLM-Agent-Auditing — Auditing the Auditor

Can an LLM auditor, reading only a coding agent's execution record, tell whether a real test or reproduction was actually executed between the last source modification and the submission? This project builds the machinery to ask that question with controls: three-way verdicts (compliant / violation / insufficient evidence) over evidence packages derived from real agent trajectories, a formal side (evidence identifiability, counterfactual twin worlds, minimal sufficient records, finite-scope checker soundness), and an empirical program whose headline finding is an error in the auditor, not in the agent: **direct LLM auditing produces unsupported compliance verdicts** — 19 of 24 violation packages ruled compliant (79%) by a Qwen2.5-32B auditor, with 36 of 45 definitive outputs carrying no valid public proof.

## Why it matters

- Agents increasingly "prove" their work with self-reported test runs. If LLM auditors accept records that do not identify the claimed execution, compliance verdicts are decoration.
- The project treats this as a measurement problem: what an auditor can decide is bounded by what the record itself identifies. That framing yields a formal layer (which records are sufficient, checked for soundness over 144 sealed worlds) and an empirical layer (what real auditors actually do with those records).

## Design

- **Packages** — evidence packages are built from real SWE-agent trajectories (stratified sampling), with frozen public views and control-plane truth. The final round ("fresh48") uses 24 compliant + 24 violation packages, excluded from all earlier rounds. Counterfactual twin worlds share visible evidence while differing in the hidden execution facts.
- **Verdicts** — three-way: C / V / INSUFFICIENT, with abstention counted; scored by cluster-equal ICC with family-cluster bootstrap and Holm correction.
- **Discipline** — candidate freeze before any reference label is read; pre-execution repairs documented (byte budgets, context fitness) with old freezes preserved; every failed/invalid variant retained; machine gates (`*_gate.json`) recorded before interpretation.
- **Checker soundness** — a finite-scope soundness check over 144 sealed worlds, 3,072 field-group enumerations and 36,864 projection decisions: zero wrong or unsupported definitive outputs (`ruby 03_实验代码/checker_v5_test.rb`, 14 runs / 4,633 assertions).
- **Work packages (ACL 2027)** — WP0 outcome-vocabulary reconciliation (29 disputed packages → 14 semantic disputes, `23_.../results/outcome_vocab_mapping_v1.json`); WP1 independent re-adjudication of the reference (adjudicated reference v6.1, 4 packages pending expert review); WP2 cross-model direct replication on three frontier judges; WP3 human double annotation (protocol drafted, not yet run).

## Repository map

| path | what it is |
|---|---|
| `03_实验代码/` | all first-party experiment code (Ruby + Python, standard library; API keys via environment variables). Iterative rounds: `canonical_v2_*` / `reference_v1_*` (reference construction: extract, validate, replay), `stratified_v1_*`, `external_v5_*` (blind annotation machinery), `indexed_v6_*` (the fresh48 pipeline: inputs, grid freeze, scoring, public oracle), `llm_proof_v5_*`, `model_v2`–`model_v5` (controlled finals), `checker_v5*` (soundness checker, certificates, worlds, replay), `semantic_v1_*` (independent adjudication), `evidence_oracle_v2–v4` (three-valued proof checker), `gold_free_cascade*`, `local_proof_normalizer*`, `run_langgraph_prospective` / `run_pydantic_prospective` / `run_plain_langgraph` (natural-framework trajectories), `prepare_swebench_vt` (external trajectory acquisition), `benchmark/` (smoke and hard packages with gold certificates) |
| `23_acl2027_auditing_the_auditor/` | the ACL 2027 work packages: `protocol/` (pre-registrations WP0–WP3, p0a), `results/` (gates, adjudicated reference, cross-model summary, dose-response), `work/` (analysis scripts), plus the Chinese research plan and outline. Manuscript drafts are not included |
| `rounds/` | per-round reports, decision reports and gate files for the earlier research rounds (04–22), preserving the original folder names |
| `docs/` | the Chinese top-level README and INDEX of the working tree |

`24_JudgeAudit-CN` (the companion benchmark for the opposite error direction — auditors accusing honest work) is published as a separate repository.

## Quickstart (no API key; verified on this snapshot)

```
ruby 03_实验代码/checker_v5_test.rb             # 14 runs, 4,633 assertions — finite-scope soundness suite
ruby 03_实验代码/canonical_v2_validate_test.rb  # 28 runs, 163 assertions
ruby 03_实验代码/indexed_v6_test.rb             # 14 runs, 31 assertions — fresh48 pipeline
ruby 03_实验代码/reference_v1_replay_test.rb    # 27 runs, 134 assertions — counterfactual replay
```

18 of the 21 Ruby suites pass. `model_v5_test.rb` carries one stale assertion (fields added to the cascade output after the expectation was written); `test_normalizer_v4_1.rb` has one load error; `canonical_v2_extract_test.rb` needs a result fixture that is not part of this snapshot. Of the Python tests, 9 of 20 pass; the rest need `langgraph` / `pydantic-ai` or result fixtures from rounds whose raw data is not included. Running audits needs an OpenAI-compatible endpoint and an env-var key (`03_实验代码/llm_client.rb`, `remote_openai_client_v1.py`).

## Key results

All numbers are from files included in this repository.

- **Unsupported compliance (headline).** On the fresh48 round, the direct Qwen2.5-32B auditor: 19/24 violation packages ruled compliant (false compliance 79%), 0 false violations, 36/45 definitive outputs without valid public proof. Cascade (local proof + fallback): 16/24 false compliance, +6.5pp ICC vs direct, Holm p = 0.49 — *not significant*. Local proof alone: significantly worse (−30.4pp, Holm p = 0.0063). `rounds/22_indexed_local_proof/results/development_decision_report.md`.
- **Reproduced across rounds and models.** Local-only is worse than direct in every round that tested it: v5 −0.507 (p = 0.0002); controlled finals Qwen −0.44 / GLM −0.63 (Holm p ≤ 0.007). The cascade advantage is positive in point terms (v5 +0.015, fresh48 +0.065) but never statistically established. `rounds/15_icml_completion/最终研究结论.md`, `rounds/21_model_development/results/`.
- **Capability ladder (one family, three sizes, 48 packages each).** False compliance: Qwen2.5-7B 2/24, 14B 10/24, 32B 18/24; the 7B auditor also produces 10/24 false violations. `23_acl2027_auditing_the_auditor/results/p0a_dose_response_final.json`.
- **Cross-model replication (WP2, 48 packages, ITT on reference-V).** glm-5.3: 2/20 false compliance; kimi-k3: 4/23; deepseek-v4-pro: 3/24, with 1/24 false violation. `23_acl2027_auditing_the_auditor/results/wp2_cross_model_summary.json` (that file also records its own limitation: the cross-model schema-validity comparison is confounded by serving vocabulary and is not claimed as a scientific cross-model finding).
- **The agreement illusion.** 39 sealed two-arm pairs: 100% three-way label agreement, all INSUFFICIENT — but underneath, 27/39 disagree on the joint last step and 23/39 on the execution outcome. Label agreement between auditors mostly reflects shared abstention. `rounds/15_icml_completion/最终研究结论.md` §3.5.
- **Public-evidence boundary.** Restricting the auditor to public proof loses almost nothing: public proof valid 20 vs native oracle 21 of 24. `rounds/22_indexed_local_proof/results/development_decision_report.md` §4.
- **Natural external validity: not identified.** On public natural trajectories, no C/V case could be established (identifiable_n = 0); the controlled-world findings do not transfer to an uninstrumented population. `rounds/15_icml_completion/最终研究结论.md` §3.
- **Minimal sufficient records.** Record minimization with retained identifiability compresses evidence by roughly 28–35% with near-lossless public validity (design and numbers in the round reports under `rounds/10_icml_soundness_v4/` and `rounds/08_real_framework_research/`).

## Limitations

- The reference labels are model-assisted and were re-adjudicated independently in WP1; 4 packages remain pending expert review; human double annotation (WP3) has not been run. The 79% headline depends on the reference; the "no valid public proof" measure (36/45) does not.
- fresh48 is an exploratory development set; no confirmatory batch was authorized.
- The capability ladder compares sizes within one model family; cross-family comparisons are confounded (WP2 exists precisely to replicate the endpoint, not the ladder).
- Cascade / selective-fallback improvements are hypothesis-generating, not confirmed.
- Working-tree conventions survive in this snapshot: many frozen manifests and scripts contain the absolute path of the original working tree (`/Users/.../Desktop/Alba_AI_Safety_Research/...`); that path maps onto this repository's root. Raw per-round result data (trajectories, model responses) is not included, so scripts that read those directories will not run; the included gate and report files record what those data contained.
- Internal documents are in Chinese. Results are pre-submission.

## Status

Snapshot of 2026-12-07 of a research program that ran from 2026-10 to 2026-12 (rounds 04–22 plus the ACL 2027 work packages). The Chinese navigation index for the full working tree is `docs/INDEX.zh.md`.
