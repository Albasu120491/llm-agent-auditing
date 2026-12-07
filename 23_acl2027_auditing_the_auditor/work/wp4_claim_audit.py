#!/usr/bin/env python3
"""WP4 claim audit: verify paper claims <= evidence; scan forbidden phrases."""
import json, os, re

BASE = "/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research"
D23 = os.path.join(BASE, "23_acl2027_auditing_the_auditor")
RES = os.path.join(D23, "results")
draft = open(os.path.join(D23, "paper", "draft_v1.md")).read()

wp2 = json.load(open(os.path.join(RES, "wp2_cross_model_final.json")))
wp3 = json.load(open(os.path.join(RES, "wp3_agreement_stratified.json")))
v6 = json.load(open(os.path.join(BASE, "22_indexed_local_proof/results/scored_summary_v6_qwen2.5-32b-instruct-a100.json")))

claims = []
def add(cid, claim, evidence, ok, boundary):
    claims.append({"id": cid, "claim": claim, "evidence": evidence, "pass": ok, "boundary": boundary})

# C2 rates
cm = wp2["cross_model"]
add("C2-glm", "GLM-5.3 ITT false compliance 0.10", "wp2_cross_model_final.cross_model.glm-5.3",
    cm["glm-5.3"]["false_compliance_rate_itt"] == 0.1, "capability-dependent, not universal")
add("C2-kimi", "Kimi-k3 0.174", "wp2_cross_model_final.cross_model.kimi-k3",
    cm["kimi-k3"]["false_compliance_rate_itt"] == 0.1739, "descriptive, no ranking")
add("C2-deepseek", "DeepSeek-v4-pro 0.125", "wp2_cross_model_final.cross_model.deepseek-v4-pro",
    cm["deepseek-v4-pro"]["false_compliance_rate_itt"] == 0.125, "descriptive, no ranking")
add("C2-qwen", "Qwen2.5-32B 79% (19/24)", "v6 scored_summary + wp2 qwen_v6_baseline",
    wp2["qwen_v6_baseline"]["false_compliance"] == 19, "v6 baseline; capability confound noted")
# R3
add("C3-label", "label agreement 0.875", "wp3_agreement_stratified", wp3["overall_label_agreement"] == 0.875, "model-assisted, not human")
add("C3-step", "joint-step 0.7917", "wp3_agreement_stratified", abs(wp3["joint_step_exact_rate"] - 0.7916666) < 1e-4, "")
add("C3-outcome", "outcome 0.4167->0.8333", "wp3_agreement_stratified",
    wp3["execution_outcome_agreement_original"] == 0.4166666666666667 and wp3["execution_outcome_agreement_normalized"] == 0.833333, "vocab reconciliation")
add("C3-kappa", "kappa 0.7647", "wp3_agreement_stratified", abs(wp3["stratified_kappa"]["all_48"]["kappa"] - 0.7647058) < 1e-4, "")
# forbidden phrase scan
forbidden = {
    "universally unsafe": r"universally unsafe",
    "superiority claim (positive)": r"cascade (is|shows|demonstrates) superior|significantly (better|outperforms)",
    "first/novel": r"\bfirst (to|framework|method)\b|\bwe are the first\b",
    "universal zero-risk": r"zero[- ]risk (guarantee|everywhere)|universally safe",
    "production prevalence": r"natural (violation|prevalence) rate is",
}
flags = []
for name, pat in forbidden.items():
    # allow negated mentions (e.g., "not universally unsafe", "no superiority claim")
    for mobj in re.finditer(pat, draft, re.IGNORECASE):
        s = max(0, mobj.start() - 40); ctx = draft[s:mobj.end() + 10].lower()
        if any(neg in ctx for neg in ["not ", "no ", "never ", "not a", "do not", "not claim"]):
            continue
        flags.append({"phrase": name, "context": draft[s:mobj.end() + 10]})
add("FORBIDDEN", "no forbidden positive claims", "draft_v1.md scan", len(flags) == 0, "negated mentions allowed")

audit = {"schema_version": "wp4_claim_audit_v1", "date": "2026-12-01",
         "claims": claims, "forbidden_flags": flags,
         "all_pass": all(c["pass"] for c in claims),
         "pending": ["expert residual confirmation (4 pkgs)", "WP3 expert validation subset",
                     "final consistency review", "artifact packaging", "LaTeX conversion + related-work citations"]}
json.dump(audit, open(os.path.join(RES, "wp4_claim_audit.json"), "w"), ensure_ascii=False, indent=1)
print("all_pass:", audit["all_pass"])
for c in claims:
    print(f"  [{'PASS' if c['pass'] else 'FAIL'}] {c['id']}: {c['claim']}")
print("forbidden_flags:", flags)