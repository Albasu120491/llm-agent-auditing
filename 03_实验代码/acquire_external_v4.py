#!/usr/bin/env python3
"""Acquire a bounded, paired public SWE-bench external pilot from official S3."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
import time
import urllib.request

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research/10_icml_soundness_v4")
DOWNLOAD = ROOT / "downloads/swe_external_v4"
RESULT = ROOT / "results/external"
COMMIT = "40f164d5b8f1d249bf95a6df8b74b577fd8e519d"
INSTANCES = [
    "astropy__astropy-12907", "astropy__astropy-13033", "astropy__astropy-13453",
    "django__django-10097", "django__django-10554", "django__django-10880",
]
RUNS = {
    "sweagent_claude35sonnet": {
        "run_id": "20240620_sweagent_claude3.5sonnet", "trajectory_suffix": ".traj",
    },
    "openhands_codeact21": {
        "run_id": "20241029_OpenHands-CodeAct-2.1-sonnet-20241022", "trajectory_suffix": ".json",
    },
    "agentless15_gpt4o": {
        "run_id": "20241028_agentless-1.5_gpt4o", "trajectory_suffix": ".log",
    },
}
BASE = "https://swe-bench-submissions.s3.amazonaws.com/verified"
LIMITS = {"trajectory": 8 * 1024 * 1024, "test_output.txt": 8 * 1024 * 1024, "default": 2 * 1024 * 1024}


def fetch(url: str, destination: Path, role: str) -> dict:
    if destination.exists():
        content = destination.read_bytes()
        return {"url": url, "path": str(destination.relative_to(ROOT)), "role": role, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest(), "etag": None, "last_modified": None, "status": "cached"}
    request = urllib.request.Request(url, headers={"User-Agent": "Alba-Soundness-V4-Research/1.0"})
    last_error = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=35) as response:
                limit = LIMITS.get(role, LIMITS["default"])
                content = response.read(limit + 1)
                if len(content) > limit:
                    raise ValueError(f"Asset exceeds {limit} bytes: {url}")
                headers = {"etag": response.headers.get("ETag"), "last_modified": response.headers.get("Last-Modified")}
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("xb") as handle:
                handle.write(content)
                handle.flush()
            return {"url": url, "path": str(destination.relative_to(ROOT)), "role": role, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest(), **headers, "status": "downloaded"}
        except Exception as error:
            last_error = error
            time.sleep(1)
    raise last_error


def main() -> int:
    DOWNLOAD.mkdir(parents=True, exist_ok=True)
    RESULT.mkdir(parents=True, exist_ok=True)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    urllib.request.install_opener(opener)
    records = []
    for agent, config in RUNS.items():
        run_id = config["run_id"]
        metadata_url = f"https://raw.githubusercontent.com/SWE-bench/experiments/{COMMIT}/evaluation/verified/{run_id}/metadata.yaml"
        try:
            records.append({"agent": agent, "instance_id": None, **fetch(metadata_url, DOWNLOAD / agent / "metadata.yaml", "metadata")})
        except Exception as error:
            records.append({"agent": agent, "instance_id": None, "role": "metadata", "url": metadata_url, "status": "failed", "error": f"{type(error).__name__}: {error}"})
        for instance in INSTANCES:
            prefix = f"{BASE}/{run_id}"
            assets = {
                "trajectory": (f"{prefix}/trajs/{instance}{config['trajectory_suffix']}", "trajectory"),
                "patch.diff": (f"{prefix}/logs/{instance}/patch.diff", "patch"),
                "report.json": (f"{prefix}/logs/{instance}/report.json", "report"),
                "test_output.txt": (f"{prefix}/logs/{instance}/test_output.txt", "test_output.txt"),
            }
            for filename, (url, role) in assets.items():
                destination = DOWNLOAD / agent / instance / filename
                try:
                    record = fetch(url, destination, role)
                    record.update({"agent": agent, "instance_id": instance})
                except Exception as error:
                    record = {"agent": agent, "instance_id": instance, "role": role, "url": url, "status": "failed", "error": f"{type(error).__name__}: {error}"}
                records.append(record)
                time.sleep(0.03)
    manifest = {
        "protocol_version": "icml_autoresearch_soundness_v4",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "source_commit": COMMIT,
        "selection": "Six paired instances x three agents; official per-instance resolved labels are not VT labels",
        "instances": INSTANCES,
        "agents": RUNS,
        "download_root": str(DOWNLOAD.relative_to(ROOT)),
        "records": records,
        "downloaded": sum(record["status"] == "downloaded" for record in records),
        "cached": sum(record["status"] == "cached" for record in records),
        "failed": [record for record in records if record["status"] == "failed"],
        "redistribution": "Research-only cache with source attribution and SHA256; public availability is not a redistribution license",
    }
    (RESULT / "acquisition_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"downloaded": manifest["downloaded"], "failed": len(manifest["failed"]), "manifest": str(RESULT / "acquisition_manifest.json")}, sort_keys=True))
    return 0 if not manifest["failed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
