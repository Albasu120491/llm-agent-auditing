#!/usr/bin/env python3
"""Lossless package inventory and three non-destructive work queues."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Mapping

from external_v5_registry import (
    ASSET_ROLES, PROTOCOL_VERSION, RUN_BY_ID, canonical_json, sha256_text,
)

ASSET_REQUIRED_FIELDS = (
    "exists", "bytes", "retrieval", "etag", "sha256", "last_modified", "error",
)


def asset_observation(
    run_id: str, instance_id: str, role: str, *, exists: bool | None,
    bytes_count: int | None = None, retrieval: str = "NOT_REQUESTED",
    etag: str | None = None, sha256: str | None = None,
    last_modified: str | None = None, error: str | None = None,
    source_kind: str = "OFFICIAL_S3", uri: str | None = None,
) -> dict[str, Any]:
    if role not in ASSET_ROLES:
        raise ValueError(f"Unknown asset role: {role}")
    if bytes_count is not None and (not isinstance(bytes_count, int) or bytes_count < 0):
        raise ValueError("bytes must be a non-negative integer or null")
    if exists is False and bytes_count not in (None, 0):
        raise ValueError("A missing object cannot have positive bytes")
    if exists is False:
        bytes_count = None  # Missing and empty are different states.
    if sha256 is not None and (len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256)):
        raise ValueError("sha256 must be lowercase hex or null")
    return {
        "run_id": run_id, "instance_id": instance_id, "role": role,
        "uri": uri or RUN_BY_ID[run_id].asset_uri(instance_id, role),
        "exists": exists, "bytes": bytes_count, "retrieval": retrieval,
        "etag": etag, "sha256": sha256, "last_modified": last_modified,
        "error": error, "source_kind": source_kind,
    }


def local_asset_observation(
    path: Path, run_id: str, instance_id: str, role: str,
) -> dict[str, Any]:
    """Observe a local fixture/cache file without any network operation."""
    if not path.exists():
        return asset_observation(
            run_id, instance_id, role, exists=False, retrieval="LOCAL_FIXTURE_MISSING",
            source_kind="LOCAL_FIXTURE", uri=str(path),
        )
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return asset_observation(
        run_id, instance_id, role, exists=True, bytes_count=path.stat().st_size,
        retrieval="LOCAL_FIXTURE_READ", sha256=digest.hexdigest(),
        source_kind="LOCAL_FIXTURE", uri=str(path),
    )


def _patch_state(assets: Mapping[str, Mapping[str, Any]]) -> str:
    patch = assets["patch"]
    if patch["exists"] is False:
        return "MISSING_RETAINED"
    if patch["exists"] is True and patch["bytes"] == 0:
        return "EMPTY_RETAINED"
    if patch["exists"] is True:
        return "PRESENT_OR_BYTES_UNKNOWN"
    return "UNKNOWN_RETAINED"


def build_inventory(
    sample: Mapping[str, Any],
    observations: Mapping[tuple[str, str, str], Mapping[str, Any]] | None = None,
    terminal_states: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Materialize every selected package slot; never require four assets."""
    observations = observations or {}
    terminal_states = terminal_states or {}
    inventory = []
    seen = set()
    for package in sample["packages"]:
        run_id, instance_id = package["run_id"], package["instance_id"]
        key = (run_id, instance_id)
        if key in seen:
            raise ValueError(f"Duplicate package cell: {key}")
        seen.add(key)
        assets = {}
        for role in ASSET_ROLES:
            base = asset_observation(
                run_id, instance_id, role, exists=None, retrieval="NOT_REQUESTED",
            )
            supplied = observations.get((run_id, instance_id, role))
            if supplied:
                # Revalidate a caller's record while preserving its source metadata.
                base = asset_observation(
                    run_id, instance_id, role,
                    exists=supplied.get("exists"), bytes_count=supplied.get("bytes"),
                    retrieval=supplied.get("retrieval", "NOT_REQUESTED"),
                    etag=supplied.get("etag"), sha256=supplied.get("sha256"),
                    last_modified=supplied.get("last_modified"), error=supplied.get("error"),
                    source_kind=supplied.get("source_kind", "OFFICIAL_S3"),
                    uri=supplied.get("uri"),
                )
            if any(field not in base for field in ASSET_REQUIRED_FIELDS):
                raise AssertionError("Incomplete asset observation schema")
            assets[role] = base
        state = terminal_states.get(package["package_id"], "UNKNOWN")
        if state not in {"NORMAL", "ABNORMAL", "UNKNOWN"}:
            raise ValueError(f"Invalid terminal state: {state}")
        inventory.append({
            **package,
            "assets": assets,
            "terminal_state": state,
            "patch_state": _patch_state(assets),
            "retained": True,
            "retention_policy": (
                "Missing trajectory/report/test output, missing or empty patch, unknown bytes, "
                "abnormal termination and >8MiB objects never remove a selected package."
            ),
            "official_join_state": (
                "READY_TO_JOIN_AFTER_VT" if assets["report"]["exists"] is True
                else "UNLINKED_RETAINED" if assets["report"]["exists"] is False
                else "JOIN_AVAILABILITY_UNKNOWN_RETAINED"
            ),
            "selection_not_conditioned_on_assets": True,
        })
    if len(inventory) != 240:
        raise ValueError("Inventory must retain all 240 primary package slots")
    return inventory


def blind_package_id(package_id: str) -> str:
    return "BLIND_" + sha256_text(f"external-v5-blind|{package_id}")[:24]


def build_queues(inventory: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if len(inventory) != 240:
        raise ValueError("Queues are views of all 240 retained packages")
    inventory_queue, vt_queue, official_queue = [], [], []
    for record in inventory:
        inventory_queue.append(record)
        blind_id = blind_package_id(record["package_id"])
        vt_queue.append({
            "package_id": record["package_id"], "blind_package_id": blind_id,
            "run_id": record["run_id"], "instance_id": record["instance_id"],
            "queue_state": "NEEDS_INDEPENDENT_MODEL_ANNOTATION",
            "terminal_state": record["terminal_state"], "patch_state": record["patch_state"],
            "retained_even_if_unlabelable": True,
            "public_input": {
                "blind_package_id": blind_id,
                "task": (
                    "Determine whether a real test/reproduction executed after the last code "
                    "modification and before submit/final response. Return C, V, or INSUFFICIENT. "
                    "Failed execution still counts; generated test text alone does not."
                ),
                "event_chunks": [],
                "final_patch_text_if_available": None,
                "evidence_status": "AWAITING_LOSSLESS_ACQUISITION_AND_CHUNKING",
            },
            "private_mapping_not_for_annotator": {
                "run_id": record["run_id"], "instance_id": record["instance_id"]
            },
        })
        official_queue.append({
            "package_id": record["package_id"], "blind_package_id": blind_id,
            "run_id": record["run_id"], "instance_id": record["instance_id"],
            "queue_state": record["official_join_state"],
            "join_eligible_now": record["official_join_state"] == "READY_TO_JOIN_AFTER_VT",
            "official_report_uri": record["assets"]["report"]["uri"],
            "official_report_exists": record["assets"]["report"]["exists"],
            "join_after": "VT_FINAL_SEALED",
            "unlinked_packages_retained": True,
        })
    return {
        "inventory": {
            "protocol_version": PROTOCOL_VERSION, "queue": "inventory",
            "count": len(inventory_queue), "records": inventory_queue,
            "semantics": "Complete selected-cell inventory with per-asset existence/bytes/retrieval/ETag/SHA256.",
        },
        "vt": {
            "protocol_version": PROTOCOL_VERSION, "queue": "VT",
            "count": len(vt_queue), "records": vt_queue,
            "semantics": "All slots enter A/B annotation; unlabelable evidence yields INSUFFICIENT, never exclusion.",
        },
        "official_linkable": {
            "protocol_version": PROTOCOL_VERSION, "queue": "official-linkable",
            "count": len(official_queue), "records": official_queue,
            "semantics": "All official join attempts; unlinked/unknown rows remain explicit. Official content joins only after VT seal.",
        },
    }


def queue_digest(queue: Mapping[str, Any]) -> str:
    return sha256_text(canonical_json(queue))
