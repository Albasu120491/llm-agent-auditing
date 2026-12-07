#!/usr/bin/env python3
"""Select and acquire six additional paired public instances from actual S3 keys."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
import time
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research/10_icml_soundness_v4")
OUT = ROOT / "results/external_expansion"
DOWNLOAD = ROOT / "downloads/swe_external_v4_expansion"
RUNS = {
    "sweagent_claude35sonnet": ("20240620_sweagent_claude3.5sonnet", ".traj"),
    "openhands_codeact21": ("20241029_OpenHands-CodeAct-2.1-sonnet-20241022", ".json"),
    "agentless15_gpt4o": ("20241028_agentless-1.5_gpt4o", ".log"),
}
EXISTING = {
    "astropy__astropy-12907", "astropy__astropy-13033", "astropy__astropy-13453",
    "django__django-10097", "django__django-10554", "django__django-10880",
    "astropy__astropy-13236", "astropy__astropy-13398", "django__django-10914",
    "django__django-10973", "astropy__astropy-13579", "astropy__astropy-13977",
}
BASE = "https://swe-bench-submissions.s3.amazonaws.com/"


def get(url: str, limit: int = 8 * 1024 * 1024) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Alba-Soundness-V4-Research/1.0"})
    with urllib.request.urlopen(request, timeout=45) as response:
        content = response.read(limit + 1)
        if len(content) > limit:
            raise ValueError(f"Asset exceeds limit: {url}")
        return content


def list_keys(run_id: str, kind: str) -> dict[str, int]:
    prefix = f"verified/{run_id}/{kind}/"
    continuation = None
    result = {}
    while True:
        url = BASE + "?list-type=2&prefix=" + prefix + "&max-keys=1000"
        if continuation:
            url += "&continuation-token=" + urllib.parse.quote(continuation, safe="")
        root = ET.fromstring(get(url, 16 * 1024 * 1024))
        for node in root.findall("{http://s3.amazonaws.com/doc/2006-03-01/}Contents"):
            key = node.find("{http://s3.amazonaws.com/doc/2006-03-01/}Key").text
            size = int(node.find("{http://s3.amazonaws.com/doc/2006-03-01/}Size").text)
            result[key] = size
        token = root.find("{http://s3.amazonaws.com/doc/2006-03-01/}NextContinuationToken")
        if token is None or not token.text:
            break
        continuation = token.text
    return result


def main() -> None:
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))
    assets = {}
    for agent, (run_id, suffix) in RUNS.items():
        logs = list_keys(run_id, "logs")
        trajs = list_keys(run_id, "trajs")
        instances = set()
        for key, size in logs.items():
            if key.endswith("/patch.diff"):
                instance = key.rsplit("/", 1)[0].rsplit("/", 1)[-1]
                required = [f"verified/{run_id}/logs/{instance}/{name}" for name in ["patch.diff", "report.json", "test_output.txt"]]
                if all(name in logs and logs[name] <= 8 * 1024 * 1024 for name in required) and trajs.get(f"verified/{run_id}/trajs/{instance}{suffix}", 0) <= 8 * 1024 * 1024:
                    instances.add(instance)
        assets[agent] = instances
    common = set.intersection(*(set(value) for value in assets.values())) - EXISTING
    grouped = {}
    for instance in sorted(common):
        repo = instance.split("__", 1)[0]
        grouped.setdefault(repo, []).append(instance)
    selected = []
    preferred = [repo for repo in sorted(grouped) if repo not in {"astropy", "django"}] + [repo for repo in ["sympy", "matplotlib", "scikit-learn"] if repo in grouped]
    preferred = list(dict.fromkeys(preferred)) + [repo for repo in sorted(grouped) if repo not in preferred]
    for repo in preferred:
        for instance in grouped[repo][:2]:
            selected.append(instance)
            if len(selected) == 6:
                break
        if len(selected) == 6:
            break
    if len(selected) < 6:
        for instance in sorted(common - set(selected)):
            selected.append(instance)
            if len(selected) == 6:
                break
    if len(selected) != 6:
        raise ValueError(f"Only {len(selected)} complete additional instances available")
    DOWNLOAD.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    records = []
    for agent, (run_id, suffix) in RUNS.items():
        for instance in selected:
            for role, filename in [("trajectory", "trajectory"), ("patch", "patch.diff"), ("report", "report.json"), ("test_output", "test_output.txt")]:
                if role == "trajectory":
                    url = f"{BASE}verified/{run_id}/trajs/{instance}{suffix}"
                else:
                    url = f"{BASE}verified/{run_id}/logs/{instance}/{filename}"
                destination = DOWNLOAD / agent / instance / filename
                try:
                    if destination.exists():
                        content = destination.read_bytes()
                        status = {"status": "cached", "sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}
                    else:
                        content = get(url)
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        destination.write_bytes(content)
                        status = {"status": "downloaded", "sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}
                except Exception as error:
                    status = {"status": "failed", "error": f"{type(error).__name__}: {error}"}
                records.append({"agent": agent, "instance": instance, "role": role, "url": url, "path": str(destination.relative_to(ROOT)), **status})
                time.sleep(0.03)
    manifest = {
        "protocol_version": "icml_autoresearch_soundness_v4_external_expansion",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "selected_instances": selected,
        "repositories": sorted({instance.split("__", 1)[0] for instance in selected}),
        "selection": "Complete four-asset intersection, new repository preference, at most two per repository, <=8MiB each",
        "records": records,
        "failed": [record for record in records if record["status"] == "failed"],
    }
    (OUT / "acquisition_manifest_round2.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"selected": selected, "records": len(records), "failed": len(manifest["failed"])}, ensure_ascii=False, sort_keys=True))
    return 0 if not manifest["failed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
