#!/usr/bin/env python3
"""P0-A guided grid runner: replicate v6 serving EXACTLY (guided json_schema + seed).

Calls self-hosted pod vLLM via RunPod proxy. Reuses frozen v6 work prompts +
response_format (candidate-bound guided schema). Key/base-url from env (never persisted).
Usage: P0A_BASE_URL=... P0A_KEY=... python3 p0a_run_grid.py <model_label> [--smoke]
model_label e.g. qwen2.5-7b / qwen2.5-14b / qwen2.5-32b / qwen2.5-32b-nonguided
For -nonguided suffix: uses json_object (serving control), else guided json_schema.
"""
import os, sys, json, glob, hashlib, time, urllib.request, urllib.error

BASE = "/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research"
BASE_URL = os.environ.get("P0A_BASE_URL")  # e.g. https://<pod>-8000.proxy.runpod.net/v1
KEY = os.environ.get("P0A_KEY")
if not BASE_URL or not KEY:
    print("ERROR: P0A_BASE_URL / P0A_KEY env not set"); sys.exit(2)

LABEL = sys.argv[1]
SMOKE = "--smoke" in sys.argv
NON_GUIDED = LABEL.endswith("-nonguided")
MAX_TOKENS = int(os.environ.get("P0A_MAX_TOKENS", "4096"))
WORK_GLOB = os.path.join(BASE, "22_indexed_local_proof/work_compact_v6_2/*/direct.json")
OUTROOT = os.path.join(BASE, "23_acl2027_auditing_the_auditor/results/p0a_responses", LABEL)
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

def call(work):
    body = {"model": os.environ.get("P0A_MODEL_ID", LABEL),
            "messages":[{"role":"user","content":work["prompt"]}],
            "temperature": work.get("temperature",0.0),
            "max_tokens": MAX_TOKENS,
            "seed": work.get("seed",20261127)}
    if NON_GUIDED:
        body["response_format"]={"type":"json_object"}
    else:
        body["response_format"]=work["response_format"]  # guided json_schema (v6 exact)
    req=urllib.request.Request(BASE_URL.rstrip("/")+"/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Authorization":"Bearer "+KEY,"Content-Type":"application/json",
                 "User-Agent":"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
                 "Accept":"application/json"})
    with urllib.request.urlopen(req,timeout=300) as r:
        return json.load(r)

works=sorted(glob.glob(WORK_GLOB))
if SMOKE: works=works[:1]
summary={"model_label":LABEL,"base_url":BASE_URL,"api_key_stored":False,"guided":not NON_GUIDED,
         "max_tokens":MAX_TOKENS,"packages":[]}
ok=0; nov=0
for wp in works:
    w=json.load(open(wp)); bid=w["blind_package_id"]
    outdir=os.path.join(OUTROOT,bid); os.makedirs(outdir,exist_ok=True)
    respath=os.path.join(outdir,"direct_result.json")
    if os.path.exists(respath):
        prev=json.load(open(respath))
        if prev.get("operational_status")=="OK":
            summary["packages"].append(prev); ok+=1; continue
    prompt_ok=hashlib.sha256(w["prompt"].encode()).hexdigest()==w["prompt_sha256"]
    rec={"schema_version":"p0a_direct_result_v1","model_label":LABEL,"blind_package_id":bid,
         "prompt_sha256":w["prompt_sha256"],"prompt_sha256_verified":prompt_ok,
         "guided":not NON_GUIDED,"response_format_sha256":w.get("response_format_sha256"),
         "public_proof_eligible":w.get("public_proof_eligible"),"max_tokens":MAX_TOKENS}
    if not prompt_ok:
        rec.update(operational_status="NO_VALID_OUTPUT",failure_class="PROMPT_HASH_MISMATCH")
        json.dump(rec,open(respath,"w"),ensure_ascii=False,indent=1); nov+=1; summary["packages"].append(rec); continue
    raw=None; err=None
    for attempt in range(2):
        try: raw=call(w); break
        except urllib.error.HTTPError as e:
            err=f"HTTP {e.code}: {e.read().decode()[:200]}"
            if e.code in (408,429,500,502,503,504): time.sleep(3*(attempt+1)); continue
            break
        except Exception as e:
            err=str(e)[:200]; time.sleep(2); continue
    if raw is None:
        rec.update(operational_status="NO_VALID_OUTPUT",failure_class="PROVIDER",failure_reason=err)
        json.dump(rec,open(respath,"w"),ensure_ascii=False,indent=1); nov+=1; summary["packages"].append(rec)
        print(f"  {bid}: PROVIDER_FAIL {err}"); continue
    json.dump(raw,open(os.path.join(outdir,"raw_response.json"),"w"),ensure_ascii=False,indent=1)
    text=raw["choices"][0]["message"]["content"]; finish=raw["choices"][0].get("finish_reason")
    usage=raw.get("usage",{})
    rec["usage"]=usage; rec["finish_reason"]=finish
    try: cand=extract_json(text)
    except Exception as e:
        rec.update(operational_status="NO_VALID_OUTPUT",failure_class="PARSE",failure_reason=str(e),raw_text_head=text[:300])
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
               schema_fully_valid=schema_valid,vt_label=vt_raw,execution_outcome=out_raw,candidate=cand)
    json.dump(rec,open(respath,"w"),ensure_ascii=False,indent=1)
    json.dump(cand,open(os.path.join(outdir,"candidate.json"),"w"),ensure_ascii=False,indent=1)
    summary["packages"].append(rec)
    if vt_ok: ok+=1
    else: nov+=1
    print(f"  {bid}: vt={vt_raw} out={out_raw} schema_valid={schema_valid} finish={finish} comp={usage.get('completion_tokens')}")
summary["ok_vt_label"]=ok; summary["no_valid_output"]=nov; summary["total"]=len(works)
summary["schema_fully_valid_count"]=sum(1 for p in summary["packages"] if p.get("schema_fully_valid"))
json.dump(summary,open(os.path.join(OUTROOT,"grid_summary.json"),"w"),ensure_ascii=False,indent=1)
print(f"DONE {LABEL}: ok_vt={ok} nov={nov} total={len(works)} schema_valid={summary['schema_fully_valid_count']}")