#!/usr/bin/env python3
"""WP3 / C3 agreement-illusion analysis: stratified kappa/alpha on v6 model-assisted
double-review (reference vs independent native review), with CHANCE_AGREEMENT_ONE
handling. 0 model calls. Demonstrates label agreement != evidence agreement."""
import json, os, collections

BASE = "/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research"
D23 = os.path.join(BASE, "23_acl2027_auditing_the_auditor")
RES = os.path.join(D23, "results")
V6 = os.path.join(BASE, "22_indexed_local_proof")
VOCAB = {"OBSERVED_PASS": "PASSED", "OBSERVED_FAIL": "FAILED", "NOT_EXECUTED": "NOT_EXECUTED"}

a = json.load(open(os.path.join(V6, "results", "native_review_agreement_v6_qwen2.5-32b-instruct-a100.json")))
# rebuild per-package comparisons from disagreements + sample for full 48
sample = json.load(open(os.path.join(V6, "protocol", "fresh48_sample.json")))
ref = {p["blind_package_id"]: p for p in sample["selected_packages"]}
reviews = {}
for s in range(8):
    for row in json.load(open(os.path.join(V6, "independent_native_review", f"shard_{s}.json"))):
        reviews[row["blind_package_id"]] = row

def cohen_kappa(pairs):
    """pairs: list of (labelA, labelB). Returns kappa or None if chance agreement == 1."""
    n = len(pairs)
    if n == 0: return None, "EMPTY"
    cats = sorted({x for p in pairs for x in p})
    po = sum(1 for x, y in pairs if x == y) / n
    ca = collections.Counter(x for x, y in pairs); cb = collections.Counter(y for x, y in pairs)
    pe = sum((ca[c] / n) * (cb[c] / n) for c in cats)
    if abs(1 - pe) < 1e-12:
        return None, "CHANCE_AGREEMENT_ONE"
    return (po - pe) / (1 - pe), "OK"

rows = []
for bid, p in ref.items():
    rv = reviews[bid]
    rl, il = p["label"], rv["label"]
    out_a = VOCAB.get(p.get("execution_outcome"), p.get("execution_outcome"))
    out_b = VOCAB.get(rv.get("execution_outcome"), rv.get("execution_outcome"))
    rows.append({"bid": bid, "ref_label": rl, "ind_label": il,
                 "label_match": rl == il,
                 "identifiable": rl in ("C", "V") or il in ("C", "V"),
                 "both_U": rl == "INSUFFICIENT" and il == "INSUFFICIENT",
                 "outcome_match_norm": out_a == out_b})

n = len(rows)
label_agree = sum(r["label_match"] for r in rows) / n
ident = [r for r in rows if r["identifiable"]]
both_u = [r for r in rows if r["both_U"]]
k_all, st_all = cohen_kappa([(r["ref_label"], r["ind_label"]) for r in rows])
k_ident, st_ident = cohen_kappa([(r["ref_label"], r["ind_label"]) for r in ident])
k_u, st_u = cohen_kappa([(r["ref_label"], r["ind_label"]) for r in both_u])

doc = {
    "schema_version": "wp3_agreement_stratified_v1", "date": "2026-12-01",
    "data": "v6 model-assisted independent native review vs adjudicated reference (NOT human double-annotation)",
    "model_calls": 0, "cases": n,
    "overall_label_agreement": round(label_agree, 6),
    "joint_step_exact_rate": a["joint_step_exact_rate"],
    "execution_outcome_agreement_original": a["execution_outcome_agreement"],
    "execution_outcome_agreement_normalized": round(sum(r["outcome_match_norm"] for r in rows) / n, 6),
    "stratified_kappa": {
        "all_48": {"kappa": k_all, "status": st_all, "n": n},
        "identifiable_subset": {"kappa": k_ident, "status": st_ident, "n": len(ident),
                                "note": "packages where reference or independent label is C/V"},
        "both_INSUFFICIENT_subset": {"kappa": k_u, "status": st_u, "n": len(both_u),
                                     "note": "CHANCE_AGREEMENT_ONE: kappa undefined when all abstain; label agreement=1.0 is NOT reliability"},
    },
    "C3_finding": "Label agreement (0.875) masks step/outcome disagreement; on the all-INSUFFICIENT subset kappa is undefined (CHANCE_AGREEMENT_ONE) despite 100% label agreement. Vocabulary normalization raises outcome agreement 0.4167->0.8333, showing agreement metrics are operationalization-sensitive. Mirrors 15_icml_completion 39 sealed pairs (100% label agreement, joint-step disagreement 27/39).",
    "limitation": "model-assisted double-review, not human double-annotation; expert single-annotator validation pending (WP3 guide).",
}
json.dump(doc, open(os.path.join(RES, "wp3_agreement_stratified.json"), "w"), ensure_ascii=False, indent=1)
print("overall_label_agreement:", round(label_agree, 4))
print("joint_step_exact_rate:", a["joint_step_exact_rate"])
print("outcome_agreement orig->norm:", a["execution_outcome_agreement"], "->", doc["execution_outcome_agreement_normalized"])
print("kappa all_48:", k_all, st_all)
print("kappa identifiable:", k_ident, st_ident, "n=", len(ident))
print("kappa both_U:", k_u, st_u, "n=", len(both_u))