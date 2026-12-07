#!/usr/bin/env python3
"""Freeze blind-input builder inputs and code without reading trajectories or calling models."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

CODE = Path(__file__).resolve().parent
CODE_FILES = (
    "prepare_swebench_vt.py",
    "external_v5_registry.py",
    "external_v5_inventory.py",
    "external_v5_chunking.py",
    "external_v5_leakage.py",
    "external_v5_trajectory_adapter.py",
    "external_v5_build_blind_inputs.py",
    "external_v5_blind_input_freeze.py",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, required=True)
    parser.add_argument("--sample", type=Path, required=True)
    parser.add_argument("--test-report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit(f"Refusing to overwrite freeze: {args.output}")
    test = json.loads(args.test_report.read_text())
    if not test.get("passed") or test.get("real_model_calls") != 0 or test.get("real_http_calls") != 0:
        raise SystemExit("Blind-input freeze requires passing offline tests")
    freeze = {
        "schema_version": "external_v5_blind_input_execution_freeze_v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "records_sha256": sha256_file(args.records),
        "sample_sha256": sha256_file(args.sample),
        "test_report_sha256": sha256_file(args.test_report),
        "implementation_sha256": {name: sha256_file(CODE / name) for name in CODE_FILES},
        "planned_packages": 240,
        "max_chunk_bytes": 24_000,
        "trajectory_read_by_freezer": False,
        "official_report_read_by_freezer": False,
        "real_model_calls": 0,
        "real_http_calls": 0,
        "execution_authorized_by_this_artifact": False,
        "icml_ready": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as handle:
        json.dump(freeze, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    print(json.dumps({"freeze": str(args.output), "implementation_files": len(CODE_FILES), "real_model_calls": 0}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
