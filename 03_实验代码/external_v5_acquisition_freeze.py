#!/usr/bin/env python3
"""Freeze public acquisition inputs/code without performing network operations."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

CODE = Path(__file__).resolve().parent
CODE_FILES = (
    "external_v5_acquisition.py",
    "external_v5_inventory.py",
    "external_v5_registry.py",
    "external_v5_runpod_acquire.py",
    "external_v5_acquisition_freeze.py",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--sample", type=Path, required=True)
    parser.add_argument("--runner-test", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit(f"Refusing to overwrite execution freeze: {args.output}")
    test = json.loads(args.runner_test.read_text())
    if not test.get("passed") or test.get("real_http_head_or_get") != 0 or test.get("model_calls") != 0:
        raise SystemExit("Execution freeze requires passing fake-only runner validation")
    freeze = {
        "schema_version": "external_v5_acquisition_execution_freeze_v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "plan": str(args.plan.resolve()),
        "plan_sha256": sha256_file(args.plan),
        "sample": str(args.sample.resolve()),
        "sample_sha256": sha256_file(args.sample),
        "runner_test": str(args.runner_test.resolve()),
        "runner_test_sha256": sha256_file(args.runner_test),
        "implementation_sha256": {name: sha256_file(CODE / name) for name in CODE_FILES},
        "planned_actions": 960,
        "planned_packages": 240,
        "execution_scope": "Public S3 HTTPS HEAD/GET; all outcomes retained; no annotation or official join",
        "real_network_calls_by_freezer": 0,
        "model_calls_by_freezer": 0,
        "cloud_resources_created_by_freezer": 0,
        "execution_authorized_by_this_artifact": False,
        "separate_cli_allow_network_required": True,
        "icml_ready": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as handle:
        json.dump(freeze, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    print(json.dumps({"freeze": str(args.output), "implementation_files": len(CODE_FILES), "real_network_calls": 0}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
