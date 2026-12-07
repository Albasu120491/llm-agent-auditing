#!/usr/bin/env python3
"""Offline prospective sample from the existing official 500-instance S3 listing."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from external_v5_acquisition import RunPodAcquisitionAdapter
from external_v5_inventory import build_inventory, build_queues
from external_v5_registry import OFFICIAL_RUN_POOL, PROTOCOL_VERSION
from external_v5_sampling import select_glm_subset, select_probability_sample

CACHED_LISTING_RELATIVE = "09_icml_autoresearch/downloads/swe-bench-verified-mini/source_s3_trajs_listing.xml"
EXPECTED_PREFIX = (
    "bash-only/20250720_mini-v0.0.0_gpt-4.1-mini-2025-04-14/trajs/"
)


def _file_record(path: Path) -> dict[str, Any]:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return {"bytes": path.stat().st_size, "sha256": digest.hexdigest()}


def read_cached_official_frame(path: Path) -> tuple[list[str], dict[str, Any]]:
    """Read only local XML; no S3 request, entity expansion or downloaded code execution."""
    root = ET.parse(path).getroot()
    local = lambda element: element.tag.rsplit("}", 1)[-1]
    if local(root) != "ListBucketResult":
        raise ValueError("Unexpected cached S3 listing root")
    fields = {local(child): (child.text or "") for child in root if local(child) != "CommonPrefixes" and local(child) != "Contents"}
    if fields.get("IsTruncated") != "false":
        raise ValueError("Cached frame is truncated and cannot define the prospective population")
    if fields.get("Prefix") != EXPECTED_PREFIX:
        raise ValueError("Cached listing prefix differs from the frozen R4 frame")
    ids = []
    for element in root.iter():
        if local(element) != "CommonPrefixes":
            continue
        prefix = next((child.text for child in element if local(child) == "Prefix" and child.text), None)
        if prefix and prefix.startswith(EXPECTED_PREFIX) and prefix.endswith("/"):
            ids.append(prefix[len(EXPECTED_PREFIX):-1])
    ids = sorted(set(ids))
    if len(ids) != 500:
        raise ValueError(f"Expected the official 500-instance cached frame, got {len(ids)}")
    provenance = {
        "frame_role": "Existing official R4 S3 inventory reused as the SWE-bench Verified instance frame",
        "cached_listing_path": str(path),
        **_file_record(path),
        "listing_source_url": (
            "https://swe-bench-submissions.s3.amazonaws.com/?list-type=2&prefix="
            "bash-only%2F20250720_mini-v0.0.0_gpt-4.1-mini-2025-04-14%2Ftrajs%2F&delimiter=%2F"
        ),
        "is_truncated": False,
        "instance_count": 500,
        "new_network_retrieval": "NONE",
        "coverage_warning": (
            "The frame is reused from R4's cached official listing. No asset availability is imputed "
            "to R1/R2/R3/R5/R6; all prospective per-cell assets begin unknown."
        ),
    }
    return ids, provenance


def make_prospective_campaign(project_root: Path) -> dict[str, Any]:
    path = project_root / CACHED_LISTING_RELATIVE
    ids, provenance = read_cached_official_frame(path)
    sample = select_probability_sample(ids)
    sample.update({
        "fixture_only": False,
        "evidence_status": "PROSPECTIVE_SLOTS_FROM_EXISTING_OFFICIAL_FRAME_NO_NEW_ASSET_DOWNLOAD",
        "official_observation_claim": "Frame IDs only; no new per-cell asset claim",
        "frame_provenance": provenance,
        "official_run_ids": [run.run_id for run in OFFICIAL_RUN_POOL],
    })
    inventory = build_inventory(sample)
    queues = build_queues(inventory)
    glm = select_glm_subset(sample)
    glm.update({"fixture_only": False, "official_observation_claim": False})
    for queue in queues.values():
        queue.update({
            "fixture_only": False,
            "official_observation_claim": "All per-cell assets unknown until separately authorised acquisition",
        })
    plan = RunPodAcquisitionAdapter.plan(inventory)
    return {
        "sample": sample, "inventory": inventory, "queues": queues, "glm": glm,
        "frame_provenance": provenance,
        "acquisition_plan": {
            "prospective_only": True, "network_execution": "NOT_REQUESTED",
            "action_count": len(plan), "actions": plan,
        },
    }
