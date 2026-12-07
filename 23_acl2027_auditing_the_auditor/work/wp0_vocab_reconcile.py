#!/usr/bin/env python3
"""WP0 outcome-vocabulary reconciliation (0 model calls, blind to model outputs).

Reads ONLY:
  - v6 native_review_agreement (reference vs independent-review labels/steps/outcomes)
  - frozen vocabulary definitions (cited below)
Does NOT read scored_rows / responses / candidate scoring / any model output.
Original metrics are preserved; normalized metrics are reported separately.
"""
import json, hashlib, collections, datetime, os

BASE = "/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research"
V6 = os.path.join(BASE, "22_indexed_local_proof")
OUT = os.path.join(BASE, "23_acl2027_auditing_the_auditor", "results")
os.makedirs(OUT, exist_ok=True)

AGREE = os.path.join(V6, "results",
    "native_review_agreement_v6_qwen2.5-32b-instruct-a100.json")

def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()

# --- Frozen vocabulary equivalence, derived from definitions (NOT surface similarity) ---
# Reference side: 18_semantic_adjudication/protocol/case_manifest.json
#   canonical_last_real_test.execution_outcome bound to execution_role=REAL_TEST,
#   witness_type=EXIT_CODE, completion_evidence=exit_code:0  => OBSERVED_PASS = last real test observed to pass.
# Independent side: 03_实验代码/external_v5_annotation.py EXECUTION_OUTCOMES +
#   external_v5_blind_annotate_v5.py FINAL_INSTRUCTION:
#   "The final execution_outcome must equal the selected real-test candidate outcome."
#   "failed real execution counts" => PASSED = selected real-test candidate passed.
# Both denote the outcome of the last real test => provably the same execution fact.
VOCAB_MAP = {
    "OBSERVED_PASS": "PASSED",
    "OBSERVED_FAIL": "FAILED",
    "NOT_EXECUTED": "NOT_EXECUTED",
}
EVIDENCE = {
    "OBSERVED_PASS->PASSED": {
        "reference_definition": "18_semantic_adjudication/protocol/case_manifest.json: canonical_last_real_test.execution_outcome=OBSERVED_PASS bound to execution_role=REAL_TEST, witness_type=EXIT_CODE, completion_evidence=exit_code:0 (last real test observed to pass).",
        "independent_definition": "03_实验代码/external_v5_annotation.py EXECUTION_OUTCOMES includes PASSED; external_v5_blind_annotate_v5.py FINAL_INSTRUCTION: final execution_outcome must equal the selected real-test candidate outcome; a real test observed passing => PASSED.",
        "equivalence_argument": "Both terms denote the outcome of the last real test being a pass; same execution fact, different vocabulary.",
        "judgment": "EQUIVALENT",
    },
    "OBSERVED_FAIL->FAILED": {
        "reference_definition": "case_manifest.json canonical_last_real_test.execution_outcome=OBSERVED_FAIL bound to REAL_TEST exit_code!=0 (last real test observed to fail).",
        "independent_definition": "EXECUTION_OUTCOMES includes FAILED; blind_annotate: 'failed real execution counts' => FAILED.",
        "equivalence_argument": "Both denote the last real test observed to fail; same execution fact.",
        "judgment": "EQUIVALENT",
    },
    "NOT_EXECUTED->NOT_EXECUTED": {
        "reference_definition": "fresh48_sample.json / case_manifest.json execution_outcome=NOT_EXECUTED (no real test executed).",
        "independent_definition": "EXECUTION_OUTCOMES includes NOT_EXECUTED (no real test).",
        "equivalence_argument": "Identical term and meaning.",
        "judgment": "EQUIVALENT",
    },
}

a = json.load(open(AGREE))
dis = a["disagreements"]

# Cross-tab outcome mismatch pairs BEFORE normalization
pairs_before = collections.Counter()
for d in dis:
    if not d.get("execution_outcome_match", True):
        pairs_before[(d.get("reference_execution_outcome"),
                      d.get("independent_execution_outcome"))] += 1

# Apply frozen normalization to reference outcome, recompute outcome match
semantic_outcome = []
vocab_reconciled = []
for d in dis:
    ref = d.get("reference_execution_outcome")
    ind = d.get("independent_execution_outcome")
    ref_norm = VOCAB_MAP.get(ref, ref)
    match_norm = (ref_norm == ind)
    rec = {
        "blind_package_id": d["blind_package_id"],
        "reference_execution_outcome": ref,
        "independent_execution_outcome": ind,
        "reference_normalized": ref_norm,
        "outcome_match_original": d.get("execution_outcome_match"),
        "outcome_match_normalized": match_norm,
        "label_match": d.get("label_match"),
        "joint_step_match": d.get("joint_step_match"),
    }
    if not d.get("execution_outcome_match", True):
        if match_norm:
            vocab_reconciled.append(rec)
        else:
            semantic_outcome.append(rec)

# Recompute disputed set under normalized outcome (label OR step OR normalized-outcome mismatch)
disputed_norm = []
for d in dis:
    ref_norm = VOCAB_MAP.get(d.get("reference_execution_outcome"),
                           d.get("reference_execution_outcome"))
    out_match = (ref_norm == d.get("independent_execution_outcome"))
    if (not d.get("label_match", True)) or (not d.get("joint_step_match", True)) or (not out_match):
        disputed_norm.append(d["blind_package_id"])

n = a["cases"]
label_mismatch = sum(1 for d in dis if not d.get("label_match", True))
step_mismatch = sum(1 for d in dis if not d.get("joint_step_match", True))
out_mismatch_orig = sum(1 for d in dis if not d.get("execution_outcome_match", True))
out_mismatch_norm = len(semantic_outcome)

mapping_doc = {
    "schema_version": "wp0_outcome_vocab_mapping_v1",
    "date": "2026-12-01",
    "status": "FROZEN_PENDING_WP0_GATE",
    "model_calls": 0,
    "blind_to_model_outputs": True,
    "inputs_read": [AGREE],
    "inputs_not_read": ["scored_rows_v6", "responses", "candidate scoring", "any model output"],
    "reference_vocabulary_source": "18_semantic_adjudication/protocol/case_manifest.json (canonical_last_real_test.execution_outcome)",
    "independent_vocabulary_source": "03_实验代码/external_v5_annotation.py (EXECUTION_OUTCOMES); external_v5_blind_annotate_v5.py (FINAL_INSTRUCTION)",
    "mapping": VOCAB_MAP,
    "equivalence_evidence": EVIDENCE,
    "rule": "Equivalence judged ONLY from frozen definitions denoting the same execution fact; surface similarity insufficient. Pairs not provably equivalent remain SEMANTIC_DISPUTE for WP1.",
    "semantic_dispute_pairs_not_mapped": [
        {"reference": r, "independent": i, "count": c, "judgment": "SEMANTIC_DISPUTE"}
        for (r, i), c in pairs_before.items() if VOCAB_MAP.get(r, r) != i
    ],
    "source_agreement_sha256": sha(AGREE),
}
json.dump(mapping_doc, open(os.path.join(OUT, "outcome_vocab_mapping_v1.json"), "w"),
          ensure_ascii=False, indent=1)

norm_doc = {
    "schema_version": "wp0_outcome_normalized_agreement_v1",
    "date": "2026-12-01",
    "cases": n,
    "original_metrics_preserved": {
        "label_agreement": a["label_agreement"],
        "joint_step_exact_rate": a["joint_step_exact_rate"],
        "execution_outcome_agreement": a["execution_outcome_agreement"],
        "disputed_count": len(a["disputed_package_ids"]),
        "label_mismatch_count": a["label_mismatch_count"],
        "step_mismatch_count": a["step_mismatch_count"],
        "execution_outcome_mismatch_count": a["execution_outcome_mismatch_count"],
    },
    "outcome_mismatch_pairs_before": [
        {"reference": r, "independent": i, "count": c} for (r, i), c in pairs_before.most_common()
    ],
    "vocab_reconciled_count": len(vocab_reconciled),
    "semantic_outcome_dispute_count": out_mismatch_norm,
    "normalized_metrics": {
        "label_agreement": a["label_agreement"],
        "joint_step_exact_rate": a["joint_step_exact_rate"],
        "execution_outcome_agreement_normalized": round((n - out_mismatch_norm) / n, 6),
        "label_mismatch_count": label_mismatch,
        "step_mismatch_count": step_mismatch,
        "execution_outcome_mismatch_count_normalized": out_mismatch_norm,
        "disputed_count_normalized": len(disputed_norm),
        "disputed_package_ids_normalized": sorted(disputed_norm),
    },
    "vocab_reconciled_packages": vocab_reconciled,
    "semantic_outcome_disputes": semantic_outcome,
    "note": "Normalization changes ONLY the outcome-vocabulary comparison; reference labels themselves are NOT modified. Disputed set recomputed as label OR joint-step OR normalized-outcome mismatch. Original metrics retained verbatim.",
    "mapping_sha256": sha(os.path.join(OUT, "outcome_vocab_mapping_v1.json")),
}
json.dump(norm_doc, open(os.path.join(OUT, "outcome_normalized_agreement_v1.json"), "w"),
          ensure_ascii=False, indent=1)

print("=== WP0 outcome reconciliation ===")
print("cases:", n)
print("outcome mismatch pairs BEFORE:")
for (r, i), c in pairs_before.most_common():
    print(f"  {r} / {i}: {c}  -> {'EQUIVALENT' if VOCAB_MAP.get(r,r)==i else 'SEMANTIC'}")
print("vocab_reconciled (naming-only):", len(vocab_reconciled))
print("semantic outcome disputes:", out_mismatch_norm)
print("label mismatch:", label_mismatch, "| step mismatch:", step_mismatch)
print("disputed ORIGINAL:", len(a["disputed_package_ids"]),
      "-> NORMALIZED:", len(disputed_norm))
print("normalized outcome agreement:", round((n - out_mismatch_norm) / n, 6))
print("wrote:", os.path.join(OUT, "outcome_vocab_mapping_v1.json"))
print("wrote:", os.path.join(OUT, "outcome_normalized_agreement_v1.json"))