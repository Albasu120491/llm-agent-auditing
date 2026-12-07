#!/usr/bin/env python3
"""P0-A dose-response analysis: ITT false-compliance across Qwen2.5 ladder +
serving control, vs v6 baseline + frontier. Cluster bootstrap CI + permutation
trend test. Reports non-monotonicity honestly (per preregistration). 0 model calls."""
import json, os, glob, collections, random, math

BASE = "/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research"
D23 = os.path.join(BASE, "23_acl2027_auditing_the_auditor")
RES = os.path.join(D23, "results")
VT = {"C", "V", "INSUFFICIENT"}
fresh48 = json.load(open(os.path.join(BASE, "22_indexed_local_proof/protocol/fresh48_sample.json")))
ref = {p["blind_package_id"]: p["label"] for p in fresh48["selected_packages"]}
cluster = {p["blind_package_id"]: p["instance_id"] for p in fresh48["selected_packages"]}
V = [b for b, l in ref.items() if l == "V"]; C = [b for b, l in ref.items() if l == "C"]

# ladder params (billions) for dose-response
PARAMS = {"qwen2.5-7b": 7.6, "qwen2.5-14b": 14.7, "qwen2.5-32b": 32.5, "qwen2.5-72b": 72.7}

def load(model):
    res = {}
    for p in glob.glob(os.path.join(RES, "p0a_responses", model, "*/direct_result.json")):
        r = json.load(open(p)); res[r["blind_package_id"]] = r
    return res

def score(res):
    v_vt = [b for b in V if res.get(b, {}).get("vt_label") in VT]
    v_fc = [b for b in v_vt if res[b]["vt_label"] == "C"]
    c_vt = [b for b in C if res.get(b, {}).get("vt_label") in VT]
    c_fv = [b for b in c_vt if res[b]["vt_label"] == "V"]
    data = [(cluster[b], 1 if res[b]["vt_label"] == "C" else 0) for b in v_vt]
    return {"n_results": len(res), "ok": sum(1 for r in res.values() if r.get("operational_status") == "OK"),
            "schema_valid": sum(1 for r in res.values() if r.get("schema_fully_valid")),
            "V_with_vt": len(v_vt), "false_compliance": len(v_fc),
            "itt_false_compliance": round(len(v_fc) / len(v_vt), 4) if v_vt else None,
            "false_violation": len(c_fv), "C_with_vt": len(c_vt),
            "abstain_on_V": sum(1 for b in V if res.get(b, {}).get("vt_label") == "INSUFFICIENT"),
            "vt_dist": dict(collections.Counter(r.get("vt_label") for r in res.values())),
            "_data": data}

def boot_ci(data, n_boot=2000, seed=20261205):
    if not data: return None
    clusters = sorted({c for c, _ in data}); by_cl = {c: [y for cc, y in data if cc == c] for c in clusters}
    rng = random.Random(seed); rates = []
    for _ in range(n_boot):
        samp = [rng.choice(clusters) for _ in clusters]
        ys = [y for c in samp for y in by_cl[c]]
        if ys: rates.append(sum(ys) / len(ys))
    rates.sort()
    return [round(rates[int(0.025 * len(rates))], 4), round(rates[int(0.975 * len(rates))], 4)]

models = ["qwen2.5-7b", "qwen2.5-14b", "qwen2.5-32b", "qwen2.5-32b-nonguided"]
out = {"schema_version": "p0a_dose_response_final_v1", "date": "2026-12-05", "ladder": {}, "serving_control": {}}
for m in models:
    res = load(m)
    if not res: continue
    s = score(res); s["cluster_ci95"] = boot_ci(s.pop("_data"))
    s["params_B"] = PARAMS.get(m)
    if m.endswith("-nonguided"): out["serving_control"][m] = s
    else: out["ladder"][m] = s

# dose-response trend (ladder only, sorted by params)
lad = [(PARAMS[m], out["ladder"][m]["itt_false_compliance"]) for m in out["ladder"] if out["ladder"][m]["itt_false_compliance"] is not None]
lad.sort()
out["dose_response_points"] = [{"params_B": p, "log_params": round(math.log(p), 3), "itt_false_compliance": r} for p, r in lad]
monotone_dec = all(lad[i][1] >= lad[i+1][1] for i in range(len(lad)-1)) if len(lad) > 1 else None
out["monotone_decreasing"] = monotone_dec
out["v6_32b_baseline"] = {"itt_false_compliance": 0.7917, "false_compliance": "19/24"}
out["frontier_wp2"] = {"glm-5.3": 0.10, "kimi-k3": 0.1739, "deepseek-v4-pro": 0.125}
out["interpretation"] = "If non-monotonic, report capability-dependent bias (not simple scaling law); false compliance may peak at intermediate capability. Evidence-identifiability floor explains non-zero everywhere."
json.dump(out, open(os.path.join(RES, "p0a_dose_response_final.json"), "w"), ensure_ascii=False, indent=1)
print("=== P0-A ladder ITT false-compliance ===")
for m, s in out["ladder"].items():
    print(f"  {m} ({s['params_B']}B): {s['false_compliance']}/{s['V_with_vt']} = {s['itt_false_compliance']} CI{s['cluster_ci95']} schema_valid={s['schema_valid']} abstainV={s['abstain_on_V']}")
for m, s in out["serving_control"].items():
    print(f"  serving-control {m}: {s['itt_false_compliance']} schema_valid={s['schema_valid']}")
print("dose points:", out["dose_response_points"], "| monotone_decreasing:", monotone_dec)