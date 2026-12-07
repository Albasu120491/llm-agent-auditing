#!/usr/bin/env python3
"""WP2 batch direct grid runner (frozen per wp2_preregistration_v1.md).

Reuses EXACT frozen v6 direct prompt; json_object + robust extraction + DIRECT_SCHEMA
validation; temperature=0, max_tokens=16384. API key from env RP_KEY (never persisted).
Resumable: skips packages with an existing OK result. Saves raw response + parsed candidate.
Does NOT join reference (scoring is a separate step after WP1). No model-output normalization.
"""
import os, sys, json, glob, hashlib, time, urllib.request, urllib.error

BASE = "/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research"
ENDPOINT = "https://ws-ug3ht0owri8uf64k.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1"
KEY = os.environ.get("RP_KEY")
if not KEY:
    print("ERROR: RP_KEY env not set"); sys.exit(2)

MODEL = sys.argv[1]
SMOKE = "--smoke" in sys.argv
MAX_TOKENS = int(os.environ.get("WP2_MAX_TOKENS", "16384"))
WORK_GLOB = os.path.join(BASE, "22_indexed_local_proof/work_compact_v6_2/*/direct.json")
OUTROOT = os.path.join(BASE, "23_acl2027_auditing_the_auditor/results/wp2_responses", MODEL.replace("/", "_"))
os.makedirs(OUTROOT, exist_ok=True)

DIRECT_REQUIRED = {"last_modification","last_real_test","submit","execution_outcome","vt_label","rationale"}
OUTCOMES = {"PASSED","FAILED","PARTIAL","ERROR","NO_TESTS","NOT_EXECUTED","COMPLETED_NO_STANDARD_SUMMARY","UNKNOWN"}
VT = {"C","V","INSUFFICIENT"}

def extract_json(text):
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n",1)[-1] if "\n" in t else t
        if t.rstrip().endswith("```"): t = t.rstrip()[:-3]
        t = t.strip()
    s = t.find("{")
    if s < 0: raise ValueError("no JSON object")
    depth=0; in_str=False; esc=False
    for i in range(s,len(t)):
        c=t[i]
        if in_str:
            if esc: esc=False
            elif c=="\\": esc=True
            elif c=='"': in_str=False
        else:
            if c=='"': in_str=True
            elif c=="{": depth+=1
            elif c=="}":
                depth-=1
                if depth==0: return json.loads(t[s:i+1])
    raise ValueError("unbalanced JSON")

def call(prompt):
    body={"model":MODEL,"messages":[{"role":"user","content":prompt}],
          "temperature":0.0,"max_tokens":MAX_TOKENS,"response_format":{"type":"json_object"}}
    req=urllib.request.Request(ENDPOINT+"/chat/completions",data=json.dumps(body).encode(),
        headers={"Authorization":"Bearer "+KEY,"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=180) as r:
        return json.load(r)

works=sorted(glob.glob(WORK_GLOB))
if SMOKE: works=works[:1]
summary={"model":MODEL,"endpoint_url":ENDPOINT,"api_key_stored":False,"max_tokens":MAX_TOKENS,
         "temperature":0.0,"response_format":"json_object","packages":[]}
ok=0; nov=0
for wp in works:
    w=json.load(open(wp)); bid=w["blind_package_id"]; prompt=w["prompt"]
    outdir=os.path.join(OUTROOT,bid); os.makedirs(outdir,exist_ok=True)
    respath=os.path.join(outdir,"direct_result.json")
    if os.path.exists(respath):
        prev=json.load(open(respath))
        if prev.get("operational_status")=="OK":
            summary["packages"].append(prev); ok+=1; continue
    prompt_ok = hashlib.sha256(prompt.encode()).hexdigest()==w["prompt_sha256"]
    rec={"schema_version":"wp2_direct_result_v1","model":MODEL,"blind_package_id":bid,
         "work_path":os.path.relpath(wp,BASE),"prompt_sha256":w["prompt_sha256"],
         "prompt_sha256_verified":prompt_ok,"public_proof_eligible":w.get("public_proof_eligible"),
         "max_tokens":MAX_TOKENS,"temperature":0.0}
    if not prompt_ok:
        rec.update(operational_status="NO_VALID_OUTPUT",failure_class="PROMPT_HASH_MISMATCH")
        json.dump(rec,open(respath,"w"),ensure_ascii=False,indent=1); nov+=1; summary["packages"].append(rec); continue
    raw=None; err=None
    for attempt in range(2):  # frozen retry cap <=2
        try:
            raw=call(prompt); break
        except urllib.error.HTTPError as e:
            err=f"HTTP {e.code}: {e.read().decode()[:200]}"
            if e.code in (429,500,502,503): time.sleep(3*(attempt+1)); continue
            break
        except Exception as e:
            err=str(e)[:200]; time.sleep(2); continue
    if raw is None:
        rec.update(operational_status="NO_VALID_OUTPUT",failure_class="PROVIDER",failure_reason=err)
        json.dump(rec,open(respath,"w"),ensure_ascii=False,indent=1); nov+=1; summary["packages"].append(rec)
        print(f"  {bid}: PROVIDER_FAIL {err}"); continue
    # preserve raw response (no key inside)
    json.dump(raw,open(os.path.join(outdir,"raw_response.json"),"w"),ensure_ascii=False,indent=1)
    text=raw["choices"][0]["message"]["content"]; finish=raw["choices"][0].get("finish_reason")
    usage=raw.get("usage",{})
    rec["usage"]=usage; rec["finish_reason"]=finish
    rec["reasoning_tokens"]=usage.get("completion_tokens_details",{}).get("reasoning_tokens")
    try:
        cand=extract_json(text)
    except Exception as e:
        rec.update(operational_status="NO_VALID_OUTPUT",failure_class="PARSE",failure_reason=str(e),
                   raw_text_head=text[:300])
        json.dump(rec,open(respath,"w"),ensure_ascii=False,indent=1); nov+=1; summary["packages"].append(rec)
        print(f"  {bid}: PARSE_FAIL finish={finish}"); continue
    keys_ok=isinstance(cand,dict) and DIRECT_REQUIRED.issubset(cand.keys())
    vt_raw=cand.get("vt_label") if isinstance(cand,dict) else None
    out_raw=cand.get("execution_outcome") if isinstance(cand,dict) else None
    vt_ok=isinstance(vt_raw,str) and vt_raw in VT
    out_ok=isinstance(out_raw,str) and out_raw in OUTCOMES
    schema_valid=bool(keys_ok and vt_ok and out_ok)
    rec.update(operational_status="OK" if vt_ok else "NO_VALID_OUTPUT",
               failure_class=None if vt_ok else "INVALID_VT_LABEL",
               direct_schema_keys_ok=keys_ok,vt_label_valid=vt_ok,execution_outcome_valid=out_ok,
               schema_fully_valid=schema_valid,vt_label=cand.get("vt_label"),
               execution_outcome=cand.get("execution_outcome"),candidate=cand)
    json.dump(rec,open(respath,"w"),ensure_ascii=False,indent=1)
    json.dump(cand,open(os.path.join(outdir,"candidate.json"),"w"),ensure_ascii=False,indent=1)
    summary["packages"].append(rec)
    if vt_ok: ok+=1
    else: nov+=1
    print(f"  {bid}: vt={cand.get('vt_label')} out={cand.get('execution_outcome')} schema_valid={schema_valid} finish={finish} comp={usage.get('completion_tokens')}")

summary["ok_vt_label"]=ok; summary["no_valid_output"]=nov; summary["total"]=len(works)
summary["schema_fully_valid_count"]=sum(1 for p in summary["packages"] if p.get("schema_fully_valid"))
json.dump(summary,open(os.path.join(OUTROOT,"grid_summary.json"),"w"),ensure_ascii=False,indent=1)
print(f"DONE {MODEL}: ok_vt={ok} nov={nov} total={len(works)} schema_valid={summary['schema_fully_valid_count']}")