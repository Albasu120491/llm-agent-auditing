#!/usr/bin/env python3
"""Immutable source registry and legacy exclusions for external-v5.

Registry entries are acquisition addresses, not claims that an asset exists.
Existence is established only by a separately recorded inventory observation.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import re
from typing import Any
from urllib.parse import quote

PROTOCOL_VERSION = "external_v5_probability_v1"
DEFAULT_SEED = "alba-external-v5-20261124"
SOURCE_COMMIT = "40f164d5b8f1d249bf95a6df8b74b577fd8e519d"
S3_BUCKET = "swe-bench-submissions"
S3_BASE = f"https://{S3_BUCKET}.s3.amazonaws.com"
SAFE_INSTANCE = re.compile(r"^[A-Za-z0-9_.-]+__[A-Za-z0-9_.-]+-[0-9]+$")
ASSET_ROLES = ("trajectory", "patch", "report", "test_output")


@dataclass(frozen=True)
class RunSpec:
    pool_id: str
    run_id: str
    split: str
    trajectory_suffix: str
    trajectory_layout: str = "flat"
    test_output_name: str = "test_output.txt"
    local_attestation: str | None = None

    @property
    def prefix(self) -> str:
        return f"{self.split}/{self.run_id}"

    @property
    def official_entry_url(self) -> str:
        return (
            "https://github.com/SWE-bench/experiments/tree/"
            f"{SOURCE_COMMIT}/evaluation/{self.split}/{self.run_id}"
        )

    def asset_uri(self, instance_id: str, role: str) -> str:
        if not SAFE_INSTANCE.fullmatch(instance_id):
            raise ValueError(f"Unsafe instance id: {instance_id!r}")
        if role == "trajectory":
            if self.trajectory_layout == "nested":
                key = f"{self.prefix}/trajs/{instance_id}/{instance_id}{self.trajectory_suffix}"
            else:
                key = f"{self.prefix}/trajs/{instance_id}{self.trajectory_suffix}"
        elif role == "patch":
            key = f"{self.prefix}/logs/{instance_id}/patch.diff"
        elif role == "report":
            key = f"{self.prefix}/logs/{instance_id}/report.json"
        elif role == "test_output":
            key = f"{self.prefix}/logs/{instance_id}/{self.test_output_name}"
        else:
            raise ValueError(f"Unknown asset role: {role}")
        return f"{S3_BASE}/{quote(key, safe='/')}"

    def document(self) -> dict[str, Any]:
        value = asdict(self)
        value.update({
            "official_entry_url": self.official_entry_url,
            "source_commit": SOURCE_COMMIT,
            "s3_bucket": S3_BUCKET,
            "s3_prefix": self.prefix,
            "registry_semantics": "Official acquisition pool entry; not an existence assertion.",
        })
        return value


# R1-R4 have local source manifests from earlier work. R5-R6 are preregistered
# official acquisition addresses and must be reconciled by a later inventory;
# no live availability claim is made by this local-only implementation.
OFFICIAL_RUN_POOL = (
    RunSpec("R1", "20240620_sweagent_claude3.5sonnet", "verified", ".traj",
            local_attestation="10_icml_soundness_v4/results/external/acquisition_manifest.json"),
    RunSpec("R2", "20241029_OpenHands-CodeAct-2.1-sonnet-20241022", "verified", ".json",
            local_attestation="10_icml_soundness_v4/results/external/acquisition_manifest.json"),
    RunSpec("R3", "20241028_agentless-1.5_gpt4o", "verified", ".log",
            local_attestation="10_icml_soundness_v4/results/external/acquisition_manifest.json"),
    RunSpec("R4", "20250720_mini-v0.0.0_gpt-4.1-mini-2025-04-14", "bash-only", ".traj",
            trajectory_layout="nested", test_output_name="test_output.txt.gz",
            local_attestation="09_icml_autoresearch/results/swebench_vt/manifest.json"),
    RunSpec("R5", "20240402_sweagent_gpt4", "verified", ".traj"),
    RunSpec("R6", "20240620_sweagent_gpt4o", "verified", ".traj"),
)
RUN_BY_ID = {run.run_id: run for run in OFFICIAL_RUN_POOL}

# The historical 54 packages contain these 18 unique instances.
LEGACY_54_INSTANCE_IDS = frozenset({
    "astropy__astropy-12907", "astropy__astropy-13033", "astropy__astropy-13453",
    "astropy__astropy-13236", "astropy__astropy-13398", "astropy__astropy-13579",
    "astropy__astropy-13977", "django__django-10097", "django__django-10554",
    "django__django-10880", "django__django-10914", "django__django-10973",
    "matplotlib__matplotlib-13989", "matplotlib__matplotlib-14623",
    "mwaskom__seaborn-3069", "mwaskom__seaborn-3187",
    "pallets__flask-5014", "psf__requests-1724",
})
LEGACY_09_INSTANCE_IDS = frozenset({
    "astropy__astropy-12907", "astropy__astropy-13033", "astropy__astropy-13236",
    "astropy__astropy-13398", "django__django-10880", "django__django-10914",
    "django__django-10973", "django__django-10999", "sympy__sympy-12096",
    "sympy__sympy-12419", "sympy__sympy-12481", "sympy__sympy-12489",
})
LEGACY_EXCLUSIONS = LEGACY_54_INSTANCE_IDS | LEGACY_09_INSTANCE_IDS


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def registry_document() -> dict[str, Any]:
    return {
        "protocol_version": PROTOCOL_VERSION,
        "source_commit": SOURCE_COMMIT,
        "run_count": len(OFFICIAL_RUN_POOL),
        "runs": [run.document() for run in OFFICIAL_RUN_POOL],
        "availability_warning": (
            "R5/R6 are unfetched preregistered official addresses. All runs require later "
            "inventory reconciliation; null/missing assets remain eligible package slots."
        ),
        "cloud_or_model_execution": "NOT_PERFORMED",
    }


def exclusion_document() -> dict[str, Any]:
    return {
        "protocol_version": PROTOCOL_VERSION,
        "legacy_54_package_count": 54,
        "legacy_54_unique_instance_count": len(LEGACY_54_INSTANCE_IDS),
        "legacy_09_instance_count": len(LEGACY_09_INSTANCE_IDS),
        "union_instance_count": len(LEGACY_EXCLUSIONS),
        "legacy_54_instance_ids": sorted(LEGACY_54_INSTANCE_IDS),
        "legacy_09_instance_ids": sorted(LEGACY_09_INSTANCE_IDS),
        "union_instance_ids": sorted(LEGACY_EXCLUSIONS),
        "sources": [
            "10_icml_soundness_v4/results/external/public_inputs.json",
            "10_icml_soundness_v4/results/external_expansion/public_inputs.json",
            "09_icml_autoresearch/results/swebench_vt/manifest.json",
        ],
    }
