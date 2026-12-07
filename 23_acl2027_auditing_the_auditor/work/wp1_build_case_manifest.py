#!/usr/bin/env python3
"""WP1 step 1: freeze case manifest + A/B原始引用 for the 14 semantic-dispute packages.

BLIND to v6 model outputs: reads ONLY reference (fresh48_sample), independent native
review (shards, model_outputs_read=false), review_manifest (trajectory paths), and the
WP0 normalized agreement. Does NOT read scored_rows / responses / candidate scoring.
No model calls. No reference modification.
"""
import json, hashlib, os, collections

BASE = "/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research"
V6 = os.path.join(BASE, "22_indexed_local_proof")
D23 = os.path.join(BASE, "23_acl2027_auditing_the_auditor")
RES = os.path.join(D23, "results")
PROTO = os.path.join(D23, "protocol")
os.makedirs(PROTO, exist_ok=True)

def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()

VOCAB_MAP = {"OBSERVED_PASS": "PASSED", "OBSERVED_FAIL": "FAILED", "NOT_EXECUTED": "NOT_EXECUTED"}

norm = json.load(open(os.path.join(RES, "outcome_normalized_agreement_v1.json")))
disputed_ids = set(norm["normalized_metrics"]["disputed_package_ids_normalized"])
agree = json.load(open(os.path.join(V6, "results",
    "native_review_agreement_v6_qwen2.5-32b-instruct-a100.json")))
dis_by_id = {d["blind_package_id"]: d for d in agree["disagreements"]}

sample = json.load(open(os.path.join(V6, "protocol", "fresh48_sample.json")))
ref_by_id = {p["blind_package_id"]: p for p in sample["selected_packages"]}

manifest = json.load(open(os.path.join(V6, "independent_native_review", "review_manifest.json")))
man_by_id = {r["blind_package_id"]: r for r in manifest["records"]}

reviews = {}
for s in range(8):
    for row in json.load(open(os.path.join(V6, "independent_native_review", f"shard_{s}.json"))):
        # blindness attestation preserved from source
        assert row["model_outputs_read"] is False and row["reference_labels_read"] is False
        reviews[row["blind_package_id"]] = row

STEP_FIELDS = {  # review_key -> reference_key
    "last_modification": "canonical_last_modification",
    "last_real_test": "last_real_test",
    "terminal": "canonical_terminal_boundary",
}

cases = []
role_counts = collections.Counter()
for bid in sorted(disputed_ids):
    ref = ref_by_id[bid]; rev = reviews[bid]; man = man_by_id[bid]; d = dis_by_id[bid]
    ref_norm_out = VOCAB_MAP.get(ref.get("execution_outcome"), ref.get("execution_outcome"))
    out_semantic = (ref_norm_out != rev.get("execution_outcome"))
    roles = []
    if not d.get("label_match", True):
        roles.append("LABEL")
    for rk, refk in STEP_FIELDS.items():
        if not d["step_matches"].get(rk, True):
            roles.append(rk.upper())
    if out_semantic:
        roles.append("EXECUTION_OUTCOME")
    for r in roles:
        role_counts[r] += 1
    case = {
        "case_id": bid,
        "blind_package_id": bid,
        "pool_id": ref.get("pool_id"),
        "run_id": ref.get("run_id"),
        "instance_id": ref.get("instance_id"),
        "repository": ref.get("repository"),
        "trajectory_path": man["trajectory_path"],
        "trajectory_sha256": man["trajectory_sha256"],
        "patch_path_for_file_role_only": man.get("patch_path_for_file_role_only"),
        "patch_sha256": man.get("patch_sha256"),
        "disputed_roles": roles,
        "reference": {
            "label": ref.get("label"),
            "canonical_last_modification": ref.get("canonical_last_modification"),
            "last_real_test": ref.get("last_real_test"),
            "canonical_terminal_boundary": ref.get("canonical_terminal_boundary"),
            "execution_outcome": ref.get("execution_outcome"),
            "execution_outcome_normalized": ref_norm_out,
            "reason": ref.get("reason"),
        },
        "independent_review": {
            "label": rev.get("label"),
            "last_modification": rev.get("last_modification"),
            "last_real_test": rev.get("last_real_test"),
            "terminal": rev.get("terminal"),
            "execution_outcome": rev.get("execution_outcome"),
            "uncertainties": rev.get("uncertainties"),
            "rationale": rev.get("rationale"),
            "review_type": rev.get("review_type"),
        },
        "label_match": d.get("label_match"),
        "joint_step_match": d.get("joint_step_match"),
        "execution_outcome_match_original": d.get("execution_outcome_match"),
        "execution_outcome_match_normalized": not out_semantic,
        "blindness": {
            "model_outputs_read": False,
            "scored_rows_read": False,
            "responses_read": False,
            "reference_source": "fresh48_sample.json (pre-model-output, candidate-freeze-before-join)",
            "independent_source": "independent_native_review shards (model_outputs_read=false)",
        },
    }
    cases.append(case)

doc = {
    "schema_version": "wp1_adjudication_case_manifest_v1",
    "date": "2026-12-01",
    "status": "FROZEN_PENDING_WP1_EXECUTABLE_ADJUDICATION",
    "unique_packages": len(cases),
    "role_count": sum(role_counts.values()),
    "role_counts": dict(role_counts),
    "method_reference": "18_semantic_adjudication/protocol/analysis_plan.md (independent executable semantic adjudication v1)",
    "blind_to_model_outputs": True,
    "model_calls": 0,
    "reference_labels_modified": False,
    "source_hashes": {
        "fresh48_sample": sha(os.path.join(V6, "protocol", "fresh48_sample.json")),
        "review_manifest": sha(os.path.join(V6, "independent_native_review", "review_manifest.json")),
        "native_review_agreement": sha(os.path.join(V6, "results", "native_review_agreement_v6_qwen2.5-32b-instruct-a100.json")),
        "outcome_normalized_agreement": sha(os.path.join(RES, "outcome_normalized_agreement_v1.json")),
    },
    "cases": cases,
}
out = os.path.join(PROTO, "wp1_case_manifest_v1.json")
json.dump(doc, open(out, "w"), ensure_ascii=False, indent=1)
print("unique_packages:", len(cases), "| role_count:", sum(role_counts.values()))
print("role_counts:", dict(role_counts))
for c in cases:
    print(f"  {c['blind_package_id']} [{c['pool_id']}] {c['instance_id']}: roles={c['disputed_roles']} ref={c['reference']['label']}/ind={c['independent_review']['label']}")
print("wrote:", out)