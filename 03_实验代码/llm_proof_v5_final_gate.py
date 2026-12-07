#!/usr/bin/env python3
"""Verify the completed controlled v5 final grids without making model calls."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from llm_proof_v5_common import CAMPAIGN_ROOT, read_json, sha256_file, write_json
from llm_proof_v5_runner_v2 import verify_candidate_freeze


def _overall_comparison(summary: dict[str, Any], left: str, right: str) -> dict[str, Any] | None:
    comparisons = summary["primary_comparisons"] if right == "local" else summary["secondary_comparisons"]
    return next(
        (item for item in comparisons if item["scope"] == "overall" and item["left"] == left and item["right"] == right and item["metric"] == "identifiable_correct_coverage"),
        None,
    )


def _outcomes(summary: dict[str, Any]) -> dict[str, Any]:
    return {
        method: {
            "family_equal_ICC": values["identifiable_correct_coverage"],
            "family_equal_correct_rate": values["correct_rate"],
            "false_compliance_rate": values["false_compliance_rate"],
            "false_violation_rate": values["false_violation_rate"],
            "unsupported_definitiveness_rate": values["unsupported_definitiveness_rate"],
            "definitive_risk": values["definitive_risk"],
        }
        for method, values in summary["family_equal_by_method"].items()
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign-root", type=Path, default=CAMPAIGN_ROOT)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.campaign_root
    results = root / "results"
    qwen_run = results / "real_final_v2_qwen"
    glm_run = results / "real_final_glm_12"
    qwen_summary_path = qwen_run / "scored" / "summary.json"
    glm_summary_path = glm_run / "scored_final" / "summary.json"
    qwen = read_json(qwen_summary_path)
    glm = read_json(glm_summary_path)
    qwen_freeze = verify_candidate_freeze(qwen_run)
    glm_freeze = verify_candidate_freeze(glm_run)
    replay = read_json(results / "final_environment" / "replay_validation.json")
    rolling = read_json(results / "rolling_v2_gate.json")
    seal = read_json(glm_run / "agent_seal_summary.json")
    qwen_plan = read_json(qwen_run / "generation_plan.json")
    glm_plan = read_json(glm_run / "generation_plan.json")
    glm_generation_freeze = read_json(glm_run / "generation_freeze.json")
    raw_paths = sorted((glm_run / "agent_raw").glob("*.json"))
    raw_completed = sum(read_json(path).get("status") == "COMPLETED" for path in raw_paths)

    criteria = {
        "rolling_gate_passed_before_final": rolling.get("passed") is True,
        "final_environment_replay_passed": replay.get("base_replay", {}).get("passed") is True,
        "qwen_candidate_freeze_verified_before_gold": qwen["gold_join"].get("candidate_freeze_verified_before_gold_read") is True,
        "glm_candidate_freeze_verified_before_gold": glm["gold_join"].get("candidate_freeze_verified_before_gold_read") is True,
        "same_post_rolling_implementation": qwen_freeze["implementation_sha256"] == glm_freeze["implementation_sha256"],
        "qwen_full_grid_complete": qwen["independent_family_count"] == 24 and qwen["package_count"] == 96 and qwen["row_count_primary"] == 288 and len(qwen_plan["calls"]) == 288,
        "glm_frozen_subset_grid_complete": glm["independent_family_count"] == 12 and glm["package_count"] == 48 and glm["row_count_primary"] == 144 and len(glm_plan["calls"]) == 144,
        "glm_all_rawResponses_present_and_completed": len(raw_paths) == 144 and raw_completed == 144 and seal.get("status_counts") == {"ok": 144},
        "glm_candidate_assembly_made_no_new_calls": glm_generation_freeze.get("provider_calls_executed_this_run") == 0 and glm_generation_freeze.get("provider_cache_hits") == 144,
        "qwen_cascade_reuses_local_and_has_fallback": qwen.get("cascade_reuses_local_provider_call") is True and "local_proof_v4_1" in qwen["package_weighted_by_method"]["cascade"]["cascade_paths"] and any(key.startswith("full_schema") for key in qwen["package_weighted_by_method"]["cascade"]["cascade_paths"]),
        "glm_cascade_reuses_local_and_has_fallback": glm.get("cascade_reuses_local_provider_call") is True and "local_proof_v4_1" in glm["package_weighted_by_method"]["cascade"]["cascade_paths"] and any(key.startswith("full_schema") for key in glm["package_weighted_by_method"]["cascade"]["cascade_paths"]),
        "local_failures_preserved_qwen": qwen["package_weighted_by_method"]["local"]["parse_n"] + qwen["package_weighted_by_method"]["local"]["schema_mapping_error_n"] > 0,
        "local_failures_preserved_glm": glm["package_weighted_by_method"]["local"]["parse_n"] + glm["package_weighted_by_method"]["local"]["schema_mapping_error_n"] > 0,
        "known_cost_missingness_not_zero_filled": qwen["all_methods_unique_provider_cost"]["endpoint_cost_usd_known_sum"] is None and qwen["all_methods_unique_provider_cost"]["cost_missing_calls"] == 144 and glm["all_methods_unique_provider_cost"]["cost_missing_calls"] == 0,
    }
    passed = all(criteria.values())
    report = {
        "schema_version": "llm_proof_final_v2_gate_v1",
        "protocol_version": qwen["protocol_version"],
        "criteria": criteria,
        "passed": passed,
        "status": "CONTROLLED_FINAL_GRID_COMPLETE" if passed else "CONTROLLED_FINAL_GRID_BLOCKED",
        "qwen": {
            "summary_sha256": sha256_file(qwen_summary_path),
            "candidate_freeze_sha256": sha256_file(qwen_run / "candidate_freeze.json"),
            "outcomes": _outcomes(qwen),
            "local_minus_direct_primary": _overall_comparison(qwen, "direct", "local"),
            "cascade_minus_direct_secondary_exploratory": _overall_comparison(qwen, "direct", "cascade"),
            "usage_and_cost_primary": qwen["all_methods_unique_provider_cost"],
        },
        "glm": {
            "summary_sha256": sha256_file(glm_summary_path),
            "candidate_freeze_sha256": sha256_file(glm_run / "candidate_freeze.json"),
            "agent_seal_sha256": sha256_file(glm_run / "agent_seal_summary.json"),
            "outcomes": _outcomes(glm),
            "local_minus_direct_primary": _overall_comparison(glm, "direct", "local"),
            "cascade_minus_direct_secondary_exploratory": _overall_comparison(glm, "direct", "cascade"),
            "usage_and_cost_primary": glm["all_methods_unique_provider_cost"],
            "usage_and_cost_all_144_actual_calls": seal,
            "cache_note": "Candidate-assembly cache_hit means reuse of an already sealed response, not a free provider call or provider-side cached token.",
        },
        "claim_boundary": "Finite controlled families only. GLM is a 12-family operational replication subset, not a provider ranking. Cascade improvements over direct are secondary exploratory endpoints.",
        "production_external_validity": "open",
        "global_checker_soundness": "open",
        "invoice_cost": "not_measured",
        "icml_ready": False,
        "model_calls_by_gate": 0,
    }
    output = args.output or results / "final_v2_gate.json"
    write_json(output, report, overwrite=False)
    print(json.dumps({"output": str(output), "passed": passed, "failed_criteria": [key for key, value in criteria.items() if not value], "icml_ready": False}, sort_keys=True))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
