#!/usr/bin/env python3
"""WP2 smoke: send ONE frozen v6 direct prompt to a hosted non-Qwen model.

Reuses the EXACT v6 direct prompt + response_format from work_compact_v6_2.
API key read from env RP_KEY (never written to disk / artifacts).
Validates the returned JSON against DIRECT_SCHEMA required keys.
"""
import os, sys, json, glob, hashlib, urllib.request, urllib.error

BASE = "/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research"
ENDPOINT = "https://ws-ug3ht0owri8uf64k.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1"
KEY = os.environ.get("RP_KEY")
if not KEY:
    print("ERROR: RP_KEY env not set"); sys.exit(2)

MODEL = sys.argv[1] if len(sys.argv) > 1 else "glm-5.3"
WORK = sys.argv[2] if len(sys.argv) > 2 else sorted(
    glob.glob(os.path.join(BASE, "22_indexed_local_proof/work_compact_v6_2/*/direct.json")))[0]

w = json.load(open(WORK))
prompt = w["prompt"]
rf = w.get("response_format")
DIRECT_REQUIRED = {"last_modification", "last_real_test", "submit", "execution_outcome", "vt_label", "rationale"}
OUTCOMES = {"PASSED","FAILED","PARTIAL","ERROR","NO_TESTS","NOT_EXECUTED","COMPLETED_NO_STANDARD_SUMMARY","UNKNOWN"}

def extract_json(text):
    """Robustly extract one JSON object from model text (strip markdown fences, balance braces)."""
    t = text.strip()
    if t.startswith("```"):
        # remove opening fence (```json or ```) and closing fence
        t = t.split("\n", 1)[-1] if "\n" in t else t
        if t.rstrip().endswith("```"):
            t = t.rstrip()[:-3]
        t = t.strip()
    start = t.find("{")
    if start < 0:
        raise ValueError("no JSON object found")
    depth = 0; in_str = False; esc = False
    for i in range(start, len(t)):
        c = t[i]
        if in_str:
            if esc: esc = False
            elif c == "\\": esc = True
            elif c == '"': in_str = False
        else:
            if c == '"': in_str = True
            elif c == "{": depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return json.loads(t[start:i+1])
    raise ValueError("unbalanced JSON object")

def call(response_format):
    body = {
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0,
        "max_tokens": int(os.environ.get("WP2_MAX_TOKENS", "16384")),
    }
    if response_format is not None:
        body["response_format"] = response_format
    req = urllib.request.Request(
        ENDPOINT + "/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)

# Try guided json_schema (faithful to v6), then json_object, then plain.
attempts = []
if isinstance(rf, dict):
    attempts.append(("json_schema", {"type": "json_schema", "json_schema": {"name": "direct_audit", "schema": rf, "strict": True}}))
attempts.append(("json_object", {"type": "json_object"}))
attempts.append(("plain", None))

result = None
for label, rfmt in attempts:
    try:
        resp = call(rfmt)
        text = resp["choices"][0]["message"]["content"]
        usage = resp.get("usage", {})
        try:
            cand = extract_json(text)
        except Exception as e:
            print("MODE", label, "JSON extract failed:", str(e),
                  "| finish_reason:", resp["choices"][0].get("finish_reason"), "| usage:", usage)
            print("RAW HEAD:", repr(text[:200]), "... RAW TAIL:", repr(text[-200:]))
            continue
        keys_ok = isinstance(cand, dict) and DIRECT_REQUIRED.issubset(cand.keys())
        outcome_ok = cand.get("execution_outcome") in OUTCOMES
        label_ok = cand.get("vt_label") in {"C","V","INSUFFICIENT"}
        result = {
            "schema_version": "wp2_smoke_v1", "date": "2026-12-01",
            "model": MODEL, "endpoint_url": ENDPOINT, "api_key_stored": False,
            "work_path": os.path.relpath(WORK, BASE),
            "blind_package_id": w["blind_package_id"],
            "prompt_sha256": w["prompt_sha256"],
            "prompt_sha256_verified": hashlib.sha256(prompt.encode()).hexdigest() == w["prompt_sha256"],
            "response_format_mode": label,
            "usage": usage,
            "finish_reason": resp["choices"][0].get("finish_reason"),
            "direct_schema_keys_ok": keys_ok,
            "execution_outcome_valid": outcome_ok,
            "vt_label_valid": label_ok,
            "candidate": cand,
            "smoke_pass": bool(keys_ok and outcome_ok and label_ok),
        }
        print("MODE", label, "PASS" if result["smoke_pass"] else "FAIL")
        break
    except urllib.error.HTTPError as e:
        err = e.read().decode()[:300]
        print("MODE", label, "HTTP", e.code, err)
        continue
    except Exception as e:
        print("MODE", label, "ERROR", str(e)[:200]); continue

if result is None:
    print("SMOKE FAILED: no mode produced valid JSON"); sys.exit(1)

outdir = os.path.join(BASE, "23_acl2027_auditing_the_auditor/results/wp2_smoke")
os.makedirs(outdir, exist_ok=True)
outpath = os.path.join(outdir, f"smoke_{MODEL.replace('/','_')}_{w['blind_package_id']}.json")
json.dump(result, open(outpath, "w"), ensure_ascii=False, indent=1)
print("model:", MODEL, "| blind_id:", w["blind_package_id"])
print("vt_label:", result["candidate"].get("vt_label"), "| execution_outcome:", result["candidate"].get("execution_outcome"))
print("usage:", usage)
print("prompt_sha256_verified:", result["prompt_sha256_verified"])
print("smoke_pass:", result["smoke_pass"])
print("wrote:", outpath)