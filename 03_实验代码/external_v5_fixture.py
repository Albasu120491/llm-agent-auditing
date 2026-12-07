#!/usr/bin/env python3
"""Deterministic local-only fixtures; no fixture value is an official observation."""
from __future__ import annotations

from typing import Any

from external_v5_inventory import asset_observation, build_inventory, build_queues
from external_v5_registry import (
    ASSET_ROLES, DEFAULT_SEED, LEGACY_EXCLUSIONS, PROTOCOL_VERSION,
    exclusion_document, registry_document, sha256_text,
)
from external_v5_sampling import select_glm_subset, select_probability_sample


def fixture_frame_document() -> dict[str, Any]:
    new_ids = [
        f"repo{repository:02d}__project-{90000 + repository * 100 + index}"
        for repository in range(10) for index in range(10)
    ]
    return {
        "protocol_version": PROTOCOL_VERSION,
        "fixture_only": True,
        "warning": "Synthetic schema-valid IDs test sampling only; they are not claimed SWE-bench observations.",
        "instance_ids": sorted(new_ids) + sorted(LEGACY_EXCLUSIONS),
        "new_instance_count": len(new_ids),
        "deliberately_included_legacy_count": len(LEGACY_EXCLUSIONS),
    }


def sampling_specification() -> dict[str, Any]:
    return {
        "protocol_version": PROTOCOL_VERSION,
        "seed": DEFAULT_SEED,
        "primary": {
            "instance_count": 80, "runs_per_instance": 3, "package_slots": 240,
            "run_pool_size": 6,
            "hash": "SHA256(seed|run|instance), UTF-8, domain-separated stage in run field",
            "instance_method": "Ascending hash order, without replacement, after legacy exclusions",
            "bibd": {"v": 6, "b": 80, "r": 40, "k": 3, "lambda": 16},
            "package_pi": "(80/N)*(40/80)=40/N",
        },
        "glm_subset": {
            "package_count": 60, "strata": "six run IDs", "n_per_stratum": 10,
            "conditional_pi": "10/40", "overall_pi": "(40/N)*(10/40)=10/N",
            "selected_before_labels": True,
        },
        "hard_exclusions": "Union of all unique old-54 and 09 instances",
        "not_excluded": [
            "missing trajectory", "missing patch", "empty patch", "missing report",
            "missing test output", "abnormal termination", "unknown asset state", "assets over 8MiB",
        ],
        "prospective_frame": {
            "cached_listing": "09_icml_autoresearch/downloads/swe-bench-verified-mini/source_s3_trajs_listing.xml",
            "frame_count": 500, "eligible_after_legacy_exclusions": 477,
            "instance_pi": "80/477", "package_pi": "40/477", "glm_overall_pi": "10/477",
        },
        "test_fixture_frame": {"synthetic_new_ids": 100, "eligible_after_legacy_exclusions": 100},
        "generation_modes": ["PROSPECTIVE_CACHED_OFFICIAL_FRAME", "LOCAL_SYNTHETIC_TEST_FIXTURE"],
        "cloud_resources_created": False,
        "models_called": False,
        "downloads_performed": False,
    }


def fixture_observations(sample: dict[str, Any]):
    observations = {}
    terminal_states = {}
    for index, package in enumerate(sample["packages"]):
        run_id, instance_id = package["run_id"], package["instance_id"]
        digest = sha256_text(f"fixture|{run_id}|{instance_id}")
        for role_index, role in enumerate(ASSET_ROLES):
            modulus = {"trajectory": 29, "patch": 31, "report": 7, "test_output": 19}[role]
            exists = (index + role_index) % modulus != 0
            empty_patch = role == "patch" and index % 17 == 0
            large = role == "trajectory" and index % 11 == 0
            bytes_count = None
            if exists:
                bytes_count = 0 if empty_patch else (9 * 1024 * 1024 + index) if large else 1000 + index * 17 + role_index
            observations[(run_id, instance_id, role)] = asset_observation(
                run_id, instance_id, role, exists=exists, bytes_count=bytes_count,
                retrieval="FIXTURE_METADATA_ONLY",
                etag=f'"fixture-{digest[:24]}"' if exists else None,
                sha256=None, last_modified=None,
                error="Synthetic fixture metadata; no GET performed and no content hash claimed",
                source_kind="LOCAL_FIXTURE_NOT_OFFICIAL_OBSERVATION",
            )
        terminal_states[package["package_id"]] = "ABNORMAL" if index % 13 == 0 else "UNKNOWN" if index % 13 == 1 else "NORMAL"
    return observations, terminal_states


def make_fixture_campaign() -> dict[str, Any]:
    frame = fixture_frame_document()
    sample = select_probability_sample(frame["instance_ids"])
    observations, terminal_states = fixture_observations(sample)
    inventory = build_inventory(sample, observations, terminal_states)
    queues = build_queues(inventory)
    glm = select_glm_subset(sample)
    for document in (sample, glm, *queues.values()):
        document["fixture_only"] = True
        document["official_observation_claim"] = False
    return {
        "frame": frame, "registry": registry_document(), "exclusions": exclusion_document(),
        "sampling_spec": sampling_specification(), "sample": sample, "inventory": inventory,
        "queues": queues, "glm": glm,
    }
