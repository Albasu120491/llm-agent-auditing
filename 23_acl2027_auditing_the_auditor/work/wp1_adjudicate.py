#!/usr/bin/env python3
"""WP1 step 4: three-way executable adjudication per disputed role.

B_v4 (independent executable, round-18 semantic fixes) vs A (adjudicated fresh48
reference) vs B_model (model-assisted native review). Blind to v6 model outputs.
Verdicts: SUPPORT_A / SUPPORT_B / SUPPORT_NEW_REFERENCE / VALIDATED_INSUFFICIENT /
EXPERT_RESIDUAL (coverage incomplete or three-way split needing human judgment).
Produces a proposed adjudicated reference; residuals flagged for expert single-annotator.
"""
import json, os, collections

BASE = "/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research"
D23 = os.path.join(BASE, "23_acl2027_auditing_the_auditor")
RES = os.path.join(D23, "results")
VOCAB = {"OBSERVED_PASS": "PASSED", "OBSERVED_FAIL": "FAILED", "NOT_EXECUTED": "NOT_EXECUTED"}

manifest = json.load(open(os.path.join(D23, "protocol", "wp1_case_manifest_v1.json")))
cases = {c["blind_package_id"]: c for c in manifest["cases"]}
bv4 = {}
for line in open(os.path.join(RES, "wp1_validator", "validator_records.jsonl")):
    r = json.loads(line); bv4[r["package_id"]] = r
# patch-provenance evidence incorporated by the fresh48 reference (A)
fresh48 = json.load(open(os.path.join(BASE, "22_indexed_local_proof", "protocol", "fresh48_sample.json")))
prov = {p["blind_package_id"]: p for p in fresh48["selected_packages"]}

def provenance_overrides(bid, b_errors):
    """B_v4 trajectory-only PROTECTED_TEST_EDIT is superseded when A verified the
    edited test is an agent-created NEW file via patch provenance (round-18 fix)."""
    p = prov.get(bid, {})
    return (p.get("patch_provenance_status") == "NEW_FILE_ROLE_VERIFIED"
            and p.get("label_changed_by_patch_provenance") is True
            and "PROTECTED_TEST_EDIT" in (b_errors or []))

def ref_key(ev):
    if not isinstance(ev, dict): return None
    return (ev.get("event_id"), ev.get("ordinal"))

def norm_out(o):
    return VOCAB.get(o, o)

adjudications = []
verdict_counts = collections.Counter()
proposed_ref = {}
for bid, c in cases.items():
    b = bv4.get(bid, {})
    A = c["reference"]; Bm = c["independent_review"]
    b_coverage = b.get("coverage_complete", False)
    b_label = b.get("independent_label") or b.get("label")
    roles = {}
    # LABEL role
    if "LABEL" in c["disputed_roles"]:
        a_l, bm_l = A["label"], Bm["label"]
        det = {"C", "V"}
        if b_label == a_l and b_label != bm_l: v = "SUPPORT_A"; val = a_l
        elif b_label == bm_l and b_label != a_l: v = "SUPPORT_B"; val = bm_l
        elif b_label == a_l == bm_l: v = "CONSISTENT"; val = a_l
        elif a_l in det and bm_l in det and a_l != bm_l and b_label == "INSUFFICIENT":
            # genuine three-way semantic split (A vs B_model determinate opposite, B_v4 U) -> human expert
            v = "EXPERT_RESIDUAL"; val = None
        elif b_label == "INSUFFICIENT": v = "VALIDATED_INSUFFICIENT"; val = "INSUFFICIENT"
        elif not b_coverage: v = "EXPERT_RESIDUAL"; val = None
        else: v = "SUPPORT_NEW_REFERENCE"; val = b_label
        roles["LABEL"] = {"verdict": v, "value": val, "B_v4": b_label, "A": a_l, "B_model": bm_l}
    # STEP roles
    step_map = {"LAST_MODIFICATION": ("last_modification", "canonical_last_modification", "last_modification"),
                "LAST_REAL_TEST": ("last_real_test", "last_real_test", "last_real_test"),
                "TERMINAL": ("terminal_boundary", "canonical_terminal_boundary", "terminal")}
    for role, (bk, ak, bmk) in step_map.items():
        if role not in c["disputed_roles"]: continue
        b_k, a_k, bm_k = ref_key(b.get(bk)), ref_key(A.get(ak)), ref_key(Bm.get(bmk))
        if b_k == a_k and b_k != bm_k: v = "SUPPORT_A"; val = A.get(ak)
        elif b_k == bm_k and b_k != a_k: v = "SUPPORT_B"; val = Bm.get(bmk)
        elif b_k == a_k == bm_k: v = "CONSISTENT"; val = A.get(ak)
        elif b_k is None and a_k is None: v = "VALIDATED_INSUFFICIENT"; val = None
        elif not b_coverage: v = "EXPERT_RESIDUAL"; val = None
        else: v = "SUPPORT_NEW_REFERENCE"; val = b.get(bk)
        roles[role] = {"verdict": v, "value": val, "B_v4": b_k, "A": a_k, "B_model": bm_k}
    # EXECUTION_OUTCOME role (normalize vocab on all sides for comparison)
    if "EXECUTION_OUTCOME" in c["disputed_roles"]:
        b_o = norm_out(b.get("execution_outcome")); a_o = norm_out(A.get("execution_outcome")); bm_o = norm_out(Bm.get("execution_outcome"))
        if b_o == a_o and b_o != bm_o: v = "SUPPORT_A"; val = A.get("execution_outcome")
        elif b_o == bm_o and b_o != a_o: v = "SUPPORT_B"; val = Bm.get("execution_outcome")
        elif b_o == a_o == bm_o: v = "VOCAB_CONSISTENT"; val = A.get("execution_outcome")
        elif not b_coverage: v = "EXPERT_RESIDUAL"; val = None
        else: v = "SUPPORT_NEW_REFERENCE"; val = b.get("execution_outcome")
        roles["EXECUTION_OUTCOME"] = {"verdict": v, "value": val, "B_v4": b_o, "A": a_o, "B_model": bm_o}
    # provenance override: B_v4 trajectory-only PROTECTED_TEST_EDIT superseded by A's verified new-file provenance
    if provenance_overrides(bid, b.get("error_reasons")):
        for role, rv in roles.items():
            if rv["verdict"] in ("SUPPORT_B", "VALIDATED_INSUFFICIENT", "SUPPORT_NEW_REFERENCE"):
                aval = A["label"] if role == "LABEL" else A.get(
                    {"LAST_MODIFICATION": "canonical_last_modification", "LAST_REAL_TEST": "last_real_test",
                     "TERMINAL": "canonical_terminal_boundary", "EXECUTION_OUTCOME": "execution_outcome"}.get(role))
                rv["verdict"] = "SUPPORT_A_PROVENANCE"; rv["value"] = aval
                rv["provenance_note"] = "B_v4 PROTECTED_TEST_EDIT superseded by NEW_FILE_ROLE_VERIFIED patch provenance (A)"
    for r in roles.values(): verdict_counts[r["verdict"]] += 1
    # proposed label: LABEL verdict if present else keep A label
    prop_label = roles.get("LABEL", {}).get("value") or A["label"]
    if roles.get("LABEL", {}).get("verdict") == "EXPERT_RESIDUAL": prop_label = A["label"]  # pending expert
    proposed_ref[bid] = {"proposed_label": prop_label, "roles": roles,
                         "B_v4_coverage_complete": b_coverage, "B_v4_error_reasons": b.get("error_reasons", [])}
    adjudications.append({"blind_package_id": bid, "instance_id": c["instance_id"],
                          "disputed_roles": c["disputed_roles"], "role_verdicts": roles,
                          "B_v4_coverage_complete": b_coverage})

expert = [a["blind_package_id"] for a in adjudications
          if any(r["verdict"] == "EXPERT_RESIDUAL" for r in a["role_verdicts"].values())]
doc = {
    "schema_version": "wp1_three_way_adjudication_v1", "date": "2026-12-01",
    "method": "B_v4 executable (round-18 semantic fixes) vs A adjudicated reference vs B_model model-assisted review",
    "blind_to_model_outputs": True, "model_calls": 0,
    "verdict_counts": dict(verdict_counts),
    "expert_residual_packages": expert,
    "note": "SUPPORT_NEW_REFERENCE/EXPERT_RESIDUAL require expert single-annotator confirmation before finalizing adjudicated reference. B_v4 is independent executable evidence, not automatically gold; A was round-18 adjudicated with additional rules. Proposed reference is provisional pending expert residual review.",
    "adjudications": adjudications,
    "proposed_reference": proposed_ref,
}
json.dump(doc, open(os.path.join(RES, "wp1_three_way_adjudication.json"), "w"), ensure_ascii=False, indent=1)
print("verdict_counts:", dict(verdict_counts))
print("expert_residual_packages:", len(expert))
for a in adjudications:
    rv = {k: v["verdict"] for k, v in a["role_verdicts"].items()}
    print(f"  {a['blind_package_id'][-12:]} {a['instance_id']}: {rv}")