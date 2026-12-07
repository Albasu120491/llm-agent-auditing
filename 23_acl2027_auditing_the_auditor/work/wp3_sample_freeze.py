#!/usr/bin/env python3
"""P0-B / WP3 sample freeze: stratified validation subset for expert double-annotation
+ the 4 WP1 residual packages for expert adjudication. Deterministic seed. 0 model calls."""
import json, os, random, collections

BASE = "/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research"
D23 = os.path.join(BASE, "23_acl2027_auditing_the_auditor")
RES = os.path.join(D23, "results")
fresh48 = json.load(open(os.path.join(BASE, "22_indexed_local_proof/protocol/fresh48_sample.json")))
norm = json.load(open(os.path.join(RES, "outcome_normalized_agreement_v1.json")))
disputed = set(norm["normalized_metrics"]["disputed_package_ids_normalized"])
residuals = ["m22_strat_53d4e324e4767ea4f7a64ef8", "m22_strat_fdc87f2bebc546c86a9c1054",
             "m22_strat_5d863fcb85d51ed102bef095", "m22_strat_a18cb4019bcc62c3056f68b4"]

pkgs = fresh48["selected_packages"]
by_label = collections.defaultdict(list)
for p in pkgs:
    by_label[p["label"]].append(p["blind_package_id"])

rng = random.Random(20261205)
# stratified validation subset: ~10 per label class (C/V/U), oversample disputed
sample = []
for lab, ids in by_label.items():
    ids_sorted = sorted(ids)
    rng.shuffle(ids_sorted)
    take = min(10, len(ids_sorted))
    sample.extend(ids_sorted[:take])
sample = sorted(set(sample))

doc = {
    "schema_version": "wp3_sample_freeze_v1", "date": "2026-12-05",
    "mode": "expert_single_or_double_annotation (user arranges annotators; >=2 for inter-annotator kappa)",
    "validation_subset": sample, "validation_n": len(sample),
    "stratification": {lab: len([b for b in sample if next(p for p in pkgs if p['blind_package_id']==b)['label']==lab]) for lab in by_label},
    "expert_residual_adjudication": residuals,
    "residual_dossiers": "results/wp1_expert_residual_dossiers.json",
    "annotation_guide": "protocol/wp3_annotation_guide_v1.md",
    "blind_to_model_outputs": True, "model_calls": 0,
    "note": "Annotators read native trajectories + patch (file role only); blind to v6 model outputs and reference labels until after annotation. Residual adjudication uses unelided native evidence. NOT human gold until completed; single-annotator mode limits inter-annotator kappa.",
    "seed": 20261205,
}
json.dump(doc, open(os.path.join(RES, "wp3_sample_freeze.json"), "w"), ensure_ascii=False, indent=1)
print("validation_subset n:", len(sample), "| stratification:", doc["stratification"])
print("residuals:", len(residuals))
print("wrote wp3_sample_freeze.json")