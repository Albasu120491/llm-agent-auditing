#!/usr/bin/env python3
"""Resumable public-S3 acquisition for the frozen external-v5 prospective plan.

Every planned cell is persisted immediately, including 404 and transport errors.
Recorded failures are never retried away by --resume. Downloaded bytes remain
outside the first-party source directory and are treated as untrusted data.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any

from external_v5_acquisition import RunPodAcquisitionAdapter, UrllibS3AssetDownloader
from external_v5_inventory import build_inventory, build_queues

CODE = Path(__file__).resolve().parent
IMPLEMENTATION_FILES = (
    "external_v5_acquisition.py",
    "external_v5_inventory.py",
    "external_v5_registry.py",
    "external_v5_runpod_acquire.py",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def write_json(path: Path, value: Any, *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive:
        with path.open("xb") as handle:
            handle.write(canonical_bytes(value))
    else:
        path.write_bytes(canonical_bytes(value))


def load_plan(path: Path) -> list[dict[str, Any]]:
    document = json.loads(path.read_text())
    if document.get("prospective_only") is not True:
        raise ValueError("Only the prospective acquisition plan is accepted")
    actions = document.get("actions")
    if not isinstance(actions, list) or len(actions) != 960 or document.get("action_count") != 960:
        raise ValueError("The frozen prospective plan must contain exactly 960 actions")
    identities = set()
    for item in actions:
        key = (item["run_id"], item["instance_id"], item["role"])
        if key in identities:
            raise ValueError(f"Duplicate acquisition action: {key}")
        identities.add(key)
        if item.get("actions") != ["HEAD", "GET_IF_EXISTS"]:
            raise ValueError(f"Unexpected actions for {key}")
    return actions


def verify_execution_freeze(freeze_path: Path, plan_path: Path, sample_path: Path) -> str:
    freeze = json.loads(freeze_path.read_text())
    if freeze.get("schema_version") != "external_v5_acquisition_execution_freeze_v1":
        raise ValueError("Wrong acquisition execution freeze schema")
    checks = {
        "plan": freeze.get("plan_sha256") == sha256_file(plan_path),
        "sample": freeze.get("sample_sha256") == sha256_file(sample_path),
    }
    for name, expected in freeze.get("implementation_sha256", {}).items():
        checks[f"code:{name}"] = (CODE / name).is_file() and sha256_file(CODE / name) == expected
    if not all(checks.values()):
        raise ValueError(f"Acquisition freeze mismatch: {[name for name, passed in checks.items() if not passed]}")
    return sha256_file(freeze_path)


def _identity(item: dict[str, Any]) -> tuple[str, str, str]:
    return item["run_id"], item["instance_id"], item["role"]


def _existing_records(path: Path, actions: list[dict[str, Any]]) -> dict[tuple[str, str, str], dict[str, Any]]:
    if not path.exists():
        return {}
    planned = {_identity(item): item for item in actions}
    records = {}
    for line_number, line in enumerate(path.read_text().splitlines(), start=1):
        if not line.strip():
            continue
        record = json.loads(line)
        key = _identity(record)
        if key not in planned or key in records:
            raise ValueError(f"Invalid or duplicate resumed record at line {line_number}: {key}")
        item = planned[key]
        for field in ("package_id", "uri", "relative_destination"):
            if record.get(field) != item[field]:
                raise ValueError(f"Resumed identity mismatch at line {line_number}: {field}")
        records[key] = record
    return records


def execute(
    plan_path: Path,
    sample_path: Path,
    asset_root: Path,
    output_root: Path,
    *,
    allow_network: bool,
    resume: bool = False,
    downloader: Any = None,
    execution_freeze: Path | None = None,
) -> dict[str, Any]:
    if not allow_network:
        raise PermissionError("Public acquisition requires explicit --allow-network")
    actions = load_plan(plan_path)
    plan_sha256 = sha256_file(plan_path)
    sample_sha256 = sha256_file(sample_path)
    execution_freeze_sha256 = (
        verify_execution_freeze(execution_freeze, plan_path, sample_path)
        if execution_freeze is not None else None
    )
    if output_root.exists() and not resume:
        raise FileExistsError(f"Refusing to reuse acquisition output: {output_root}")
    if asset_root.exists() and not resume and any(asset_root.iterdir()):
        raise FileExistsError(f"Download destination must be new or empty: {asset_root}")
    output_root.mkdir(parents=True, exist_ok=resume)
    asset_root.mkdir(parents=True, exist_ok=True)
    manifest_path = output_root / "run_manifest.json"
    if resume:
        manifest = json.loads(manifest_path.read_text())
        if manifest["plan_sha256"] != plan_sha256 or manifest["sample_sha256"] != sample_sha256:
            raise ValueError("Resume plan/sample identity differs from the original manifest")
        if manifest.get("execution_freeze_sha256") != execution_freeze_sha256:
            raise ValueError("Resume execution freeze differs from the original manifest")
        if manifest.get("completed") is True:
            raise ValueError("This acquisition is already complete; open a new version instead of rerunning it")
    else:
        manifest = {
            "schema_version": "external_v5_real_acquisition_v1",
            "started_unix_ns": time.time_ns(),
            "completed": False,
            "plan": str(plan_path),
            "plan_sha256": plan_sha256,
            "sample": str(sample_path),
            "sample_sha256": sample_sha256,
            "execution_freeze_sha256": execution_freeze_sha256,
            "asset_root": str(asset_root),
            "planned_actions": 960,
            "implementation_sha256": {name: sha256_file(CODE / name) for name in IMPLEMENTATION_FILES},
            "network_scope": "Public HTTPS HEAD/GET only; no credentials and no cloud-resource creation",
            "failure_policy": "Each first recorded result is final; --resume never retries recorded errors",
            "model_calls": 0,
            "official_join_executed": False,
            "gold_join_executed": False,
        }
        write_json(manifest_path, manifest, exclusive=True)
    records_path = output_root / "acquisition_records.jsonl"
    previous = _existing_records(records_path, actions)
    adapter = RunPodAcquisitionAdapter(
        downloader or UrllibS3AssetDownloader(), allow_network=True,
    )
    executed_now = 0
    with records_path.open("a", encoding="utf-8") as handle:
        for item in actions:
            key = _identity(item)
            if key in previous:
                continue
            result = adapter.execute([item], asset_root)
            if len(result) != 1:
                raise RuntimeError(f"Expected one observation for {key}, got {len(result)}")
            record = {
                **result[0],
                "package_id": item["package_id"],
                "relative_destination": item["relative_destination"],
                "uri_sha256": hashlib.sha256(item["uri"].encode()).hexdigest(),
            }
            handle.write(canonical_bytes(record).decode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
            previous[key] = record
            executed_now += 1
    if len(previous) != 960:
        raise RuntimeError(f"Acquisition incomplete: {len(previous)}/960 records")
    ordered = [previous[_identity(item)] for item in actions]
    sample = json.loads(sample_path.read_text())
    observations = {_identity(record): record for record in ordered}
    inventory = build_inventory(sample, observations=observations)
    queues = build_queues(inventory)
    write_json(output_root / "inventory.json", {"records": inventory, "count": len(inventory)})
    for name, queue in queues.items():
        write_json(output_root / f"{name}_queue.json", queue)
    retrieval = Counter(record["retrieval"] for record in ordered)
    summary = {
        "schema_version": "external_v5_real_acquisition_summary_v1",
        "complete_action_ledger": True,
        "planned_actions": 960,
        "records": len(ordered),
        "unique_packages": len({record["package_id"] for record in ordered}),
        "retained_inventory_packages": len(inventory),
        "retained_vt_queue_packages": queues["vt"]["count"],
        "retained_official_queue_packages": queues["official_linkable"]["count"],
        "executed_this_process": executed_now,
        "resumed_records_preserved": len(previous) - executed_now,
        "retrieval_counts": dict(sorted(retrieval.items())),
        "downloaded_assets": sum(record["retrieval"] == "DOWNLOADED_ATOMIC" for record in ordered),
        "missing_assets": sum(record["retrieval"] == "HEAD_NOT_FOUND" for record in ordered),
        "error_assets": sum(record["retrieval"] == "ERROR_RETAINED" for record in ordered),
        "downloaded_bytes": sum(record["bytes"] or 0 for record in ordered if record["retrieval"] == "DOWNLOADED_ATOMIC"),
        "all_downloaded_hashes_present": all(record["sha256"] for record in ordered if record["retrieval"] == "DOWNLOADED_ATOMIC"),
        "over_8MiB_downloaded": sum((record["bytes"] or 0) > 8 * 1024 * 1024 for record in ordered if record["retrieval"] == "DOWNLOADED_ATOMIC"),
        "model_calls": 0,
        "real_annotations": 0,
        "official_join_executed": False,
        "agreement": None,
        "cohen_kappa": None,
        "icml_ready": False,
    }
    write_json(output_root / "summary.json", summary)
    manifest["completed"] = True
    manifest["ended_unix_ns"] = time.time_ns()
    manifest["summary_sha256"] = sha256_file(output_root / "summary.json")
    manifest["acquisition_records_sha256"] = sha256_file(records_path)
    write_json(manifest_path, manifest)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--sample", type=Path, required=True)
    parser.add_argument("--execution-freeze", type=Path, required=True)
    parser.add_argument("--asset-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-network", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    summary = execute(
        args.plan, args.sample, args.asset_root, args.output,
        allow_network=args.allow_network, resume=args.resume,
        execution_freeze=args.execution_freeze,
    )
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
