#!/usr/bin/env python3
"""Summarize design compliance, model-label agreement and explicit negative results."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from typing import Any

from external_v5_annotation import VT_LABELS, raw_agreement_metrics, verify_annotation_case
from external_v5_inventory import blind_package_id
from external_v5_leakage import assert_no_leakage
from external_v5_registry import PROTOCOL_VERSION
from external_v5_sampling import validate_probability_sample


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _weighted_distribution(rows: list[dict[str, Any]], labels: dict[str, str]) -> dict[str, Any] | None:
    if len(rows) != 60 or len(labels) != 60:
        return None
    totals = Counter()
    for row in rows:
        totals[labels[row["package_id"]]] += row["sampling_weight"]
    grand = sum(totals.values())
    return {
        label: {"horvitz_thompson_total": totals[label], "weighted_share": totals[label] / grand}
        for label in VT_LABELS
    }


def summarize_external(
    external_root: Path, annotations_path: Path | None = None, *, prospective: bool | None = None,
) -> dict[str, Any]:
    protocol = external_root / "protocol"
    if prospective is None:
        prospective = (protocol / "prospective_sample_manifest.json").exists()
    prefix = "prospective_" if prospective else ""
    sample = _read(protocol / f"{prefix}sample_manifest.json")
    validate_probability_sample(sample)
    queues = {name: _read(protocol / f"{prefix}{name}_queue.json") for name in ("inventory", "vt", "official_linkable")}
    glm = _read(protocol / f"{prefix}glm_subset.json")
    if any(queue["count"] != 240 or len(queue["records"]) != 240 for queue in queues.values()):
        raise ValueError("Every queue must preserve all 240 package slots")
    if glm["selected_count"] != 60 or len(glm["packages"]) != 60:
        raise ValueError("GLM subset must contain 60 packages")
    primary_ids = {row["package_id"] for row in sample["packages"]}
    glm_ids = {row["package_id"] for row in glm["packages"]}
    if len(glm_ids) != 60 or not glm_ids.issubset(primary_ids):
        raise ValueError("GLM rows must be unique members of the primary sample")
    assert_no_leakage([row["public_input"] for row in queues["vt"]["records"]])

    annotations_file = annotations_path or (external_root / "annotations/annotation_cases.json")
    cases = _read(annotations_file) if annotations_file.is_file() else []
    if not isinstance(cases, list):
        raise ValueError("annotation_cases.json must be a list")
    expected_blind_to_package = {
        blind_package_id(row["package_id"]): row["package_id"] for row in glm["packages"]
    }
    valid_cases = []
    invalid = []
    for case in cases:
        try:
            verify_annotation_case(case)
            blind_id = case["blind_package_id"]
            if blind_id not in expected_blind_to_package:
                raise ValueError("Annotation is outside the frozen GLM subset")
            valid_cases.append(case)
        except ValueError as error:
            invalid.append({"blind_package_id": case.get("blind_package_id"), "error": str(error)})
    if valid_cases:
        agreement = raw_agreement_metrics(
            [case["annotation_a"] for case in valid_cases],
            [case["annotation_b"] for case in valid_cases],
        )
    else:
        agreement = {
            "n": 0, "raw_agreement": None, "cohen_kappa_unweighted_three_value": None,
            "reason": "NO_VALID_REAL_A/B_LABELS", "human_double_annotation": False,
            "independent_model_blind_annotation": True,
        }
    final_labels = {
        expected_blind_to_package[case["blind_package_id"]]: case["vt_final"]["vt_label"]
        for case in valid_cases
    }
    label_counts = Counter(final_labels.values())
    official_joined = [case for case in valid_cases if case.get("official_join") is not None]
    official_table = Counter()
    for case in official_joined:
        # Verification above proves that this join followed VT_FINAL_SEALED.
        resolved = case["official_join"]["official_resolved"]
        official_table[f"VT={case['vt_final']['vt_label']}|resolved={resolved}"] += 1
    negative = []
    if sample.get("fixture_only"):
        negative.append("LOCAL_FIXTURE_ONLY_NOT_EXTERNAL_EMPIRICAL_RESULTS")
    else:
        negative.append("PROSPECTIVE_FRAME_ONLY_NO_NEW_PER_CELL_ASSET_ACQUISITION")
    if not valid_cases:
        negative.append("NO_REAL_A/B_INDEPENDENT_MODEL_BLIND_ANNOTATIONS")
    if len(valid_cases) < 60:
        negative.append("GLM_SUBSET_INCOMPLETE_NO_COMPLETE_CASE_POPULATION_ESTIMATE")
    if invalid:
        negative.append("INVALID_ANNOTATION_OR_ORDER_PROOFS_EXCLUDED")
    if not official_joined:
        negative.append("NO_OFFICIAL_JOINS_AFTER_SEALED_VT")
    summary = {
        "protocol_version": PROTOCOL_VERSION,
        "status": (
            ("LOCAL_FIXTURE_NEGATIVE" if sample.get("fixture_only") else "PROSPECTIVE_NEGATIVE_NO_REAL_ANNOTATIONS")
            if not valid_cases else "SUMMARIZED"
        ),
        "sample_kind": "LOCAL_SYNTHETIC_FIXTURE" if sample.get("fixture_only") else "PROSPECTIVE_CACHED_OFFICIAL_FRAME",
        "design": {
            "eligible_frame_instances": sample["instance_sampling"]["eligible_count"],
            "package_inclusion_probability": sample["packages"][0]["package_inclusion_probability"],
            "official_run_pool_size": 6, "new_instances": 80, "primary_package_slots": 240,
            "glm_packages": 60, "queue_counts": {name: queue["count"] for name, queue in queues.items()},
            "legacy_54_and_09_overlap": 0,
            "four_asset_or_8MiB_filter": False,
            "abnormal_missing_empty_patch_slots_retained": True,
        },
        "annotation": {
            "semantics": "A/B independent model blind labels, not human double annotation",
            "valid_cases": len(valid_cases), "invalid_cases": invalid,
            "raw_pre_adjudication_agreement": agreement,
            "final_vt_counts": {label: label_counts[label] for label in VT_LABELS},
            "weighted_glm_distribution_if_complete": _weighted_distribution(glm["packages"], final_labels),
            "weighted_estimand_warning": "Inverse-probability weights only; no nonresponse adjustment and no causal interpretation.",
        },
        "official_after_vt": {
            "joined_cases": len(official_joined),
            "joint_counts": dict(sorted(official_table.items())),
            "official_resolved_is_not_vt": True,
        },
        "negative_results": negative,
        "execution": {
            "cloud_resources_created": False, "models_called_by_framework": False,
            "downloads_performed_by_fixture_pipeline": False,
        },
        "icml_ready": False,
    }
    return summary


def main() -> int:
    default_root = Path(__file__).resolve().parents[1] / "15_icml_completion/external"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--external-root", type=Path, default=default_root)
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--fixture", action="store_true", help="Summarize synthetic fixtures instead of prospective slots")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    summary = summarize_external(args.external_root, args.annotations, prospective=False if args.fixture else None)
    output = args.output or (args.external_root / "results/summary.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
