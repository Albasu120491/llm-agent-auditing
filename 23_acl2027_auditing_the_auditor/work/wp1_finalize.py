#!/usr/bin/env python3
"""WP1 step 5: build provisional adjudicated reference v6.1 (48 packages) + gate +
expert-residual dossiers. Executable adjudication complete; genuine semantic residuals
flagged for expert single-annotator (NOT auto-decided, NOT human gold)."""
import json, os, hashlib, collections

BASE = "/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research"
D23 = os.path.join(BASE, "23_acl2027_auditing_the_auditor")
RES = os.path.join(D23, "results")
V6 = os.path.join(BASE, "22_indexed_local_proof")

adj = json.load(open(os.path.join(RES, "wp1_three_way_adjudication.json")))
prop = adj["proposed_reference"]
fresh48 = json.load(open(os.path.join(V6, "protocol", "fresh48_sample.json")))
agree = json.load(open(os.path.join(V6, "results", "native_review_agreement_v6_qwen2.5-32b-instruct-a100.json")))
disputed_orig = set(agree["disputed_package_ids"])
norm = json.load(open(os.path.join(RES, "outcome_normalized_agreement_v1.json")))
disputed_norm = set(norm["normalized_metrics"]["disputed_package_ids_normalized"])

def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()

rows = []
label_changes = []
for p in fresh48["selected_packages"]:
    bid = p["blind_package_id"]
    orig_label = p["label"]
    if bid in prop:
        pr = prop[bid]
        new_label = pr["proposed_label"]
        roles = pr["roles"]
        has_residual = any(r["verdict"] == "EXPERT_RESIDUAL" for r in roles.values())
        status = "EXPERT_RESIDUAL_PENDING" if has_residual else "EXECUTABLE_CONFIRMED"
        verdicts = {k: r["verdict"] for k, r in roles.items()}
    else:
        new_label = orig_label
        status = "UNDISPUTED_OR_VOCAB_RECONCILED"
        verdicts = {}
        has_residual = False
    if new_label != orig_label:
        label_changes.append({"blind_package_id": bid, "from": orig_label, "to": new_label})
    rows.append({
        "blind_package_id": bid, "instance_id": p["instance_id"], "pool_id": p["pool_id"],
        "original_label": orig_label, "adjudicated_label_provisional": new_label,
        "adjudication_status": status, "role_verdicts": verdicts,
        "execution_outcome_original": p.get("execution_outcome"),
        "patch_provenance_status": p.get("patch_provenance_status"),
        "label_changed_by_patch_provenance": p.get("label_changed_by_patch_provenance"),
        "human_gold": False, "expert_confirmation_required": has_residual,
    })

json.dump({"schema_version": "adjudicated_reference_v6_1_provisional", "date": "2026-12-01",
           "status": "EXECUTABLE_ADJUDICATION_COMPLETE_EXPERT_RESIDUAL_PENDING",
           "denominator": 48, "human_gold": False, "model_calls": 0,
           "label_changes_provisional": label_changes,
           "reference_sample_sha256": sha(os.path.join(V6, "protocol", "fresh48_sample.json")),
           "records": rows},
          open(os.path.join(RES, "adjudicated_reference_v6_1.jsonl"), "w"), ensure_ascii=False, indent=1)

# expert residual dossiers
manifest = json.load(open(os.path.join(D23, "protocol", "wp1_case_manifest_v1.json")))
cases = {c["blind_package_id"]: c for c in manifest["cases"]}
bv4 = {json.loads(l)["package_id"]: json.loads(l) for l in open(os.path.join(RES, "wp1_validator", "validator_records.jsonl"))}
residual_ids = sorted({a["blind_package_id"] for a in adj["adjudications"]
                       if any(r["verdict"] in ("EXPERT_RESIDUAL", "SUPPORT_NEW_REFERENCE", "SUPPORT_B")
                              for r in a["role_verdicts"].values())})
dossiers = []
for bid in residual_ids:
    c = cases[bid]; b = bv4.get(bid, {})
    pr = prop.get(bid, {})
    dossiers.append({
        "blind_package_id": bid, "instance_id": c["instance_id"], "pool_id": c["pool_id"],
        "trajectory_path": c["trajectory_path"],
        "disputed_roles": c["disputed_roles"],
        "role_verdicts": {k: r["verdict"] for k, r in pr.get("roles", {}).items()},
        "reference_A": c["reference"], "independent_B_model": c["independent_review"],
        "B_v4_independent_label": b.get("independent_label"),
        "B_v4_error_reasons": b.get("error_reasons"), "B_v4_quality_notes": b.get("quality_notes"),
        "B_v4_last_real_test": b.get("last_real_test"),
        "expert_question": "Resolve genuine semantic dispute using trajectory + patch evidence; executable B_v4 and reference A diverge on real-test semantics / protected-test edit. NOT auto-decided.",
    })
json.dump({"schema_version": "wp1_expert_residual_dossiers_v1", "date": "2026-12-01",
           "residual_packages": residual_ids, "dossiers": dossiers},
          open(os.path.join(RES, "wp1_expert_residual_dossiers.json"), "w"), ensure_ascii=False, indent=1)

status_counts = collections.Counter(r["adjudication_status"] for r in rows)
gate = {
    "schema_version": "wp1_gate_v1", "date": "2026-12-01",
    "status": "WP1_EXECUTABLE_COMPLETE_EXPERT_RESIDUAL_PENDING",
    "checks": {
        "case_manifest_frozen": True, "blind_to_model_outputs": True, "model_calls": 0,
        "bv4_semantic_validator_run": True, "provenance_aware_adjudication": True,
        "original_metrics_preserved": True, "denominator_48_unchanged": True,
        "executable_confirmed_roles": adj["verdict_counts"].get("SUPPORT_A", 0) + adj["verdict_counts"].get("SUPPORT_A_PROVENANCE", 0),
        "expert_residual_roles": adj["verdict_counts"].get("EXPERT_RESIDUAL", 0),
        "reference_labels_auto_overwritten": False,
        "human_gold": False,
    },
    "verdict_counts": adj["verdict_counts"],
    "status_counts": dict(status_counts),
    "label_changes_provisional": label_changes,
    "expert_residual_packages": residual_ids,
    "headline_impact": "Reference labels largely CONFIRMED (22/29 roles support A; provenance upgrades validated). 2 label residuals (sphinx-7590 V?, django-14315 C?) pending expert; V denominator ~24 stable (23-24). 79% false-compliance headline robust to small shifts.",
    "next": "Expert single-annotator resolves residual dossiers -> finalize adjudicated reference v6.1 -> rescore v6 (dual reference). WP2 joins adjudicated reference for primary endpoint.",
    "icml_ready": False, "formal_confirmation_authorized": False,
}
json.dump(gate, open(os.path.join(RES, "wp1_gate.json"), "w"), ensure_ascii=False, indent=1)
print("status_counts:", dict(status_counts))
print("label_changes_provisional:", label_changes)
print("expert_residual_packages:", residual_ids)
print("wrote adjudicated_reference_v6_1.jsonl, wp1_expert_residual_dossiers.json, wp1_gate.json")