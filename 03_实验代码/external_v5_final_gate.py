#!/usr/bin/env python3
"""Verify final external-v5 evidence, negative results, and open limitations."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from external_v5_registry import canonical_json


def read_json(path: Path) -> Any:
    return json.loads(path.read_text())


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(canonical_json(value) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.campaign_root
    external = root / "external" / "results"
    repro = root / "reproducibility"
    a = read_json(external / "direct_A_revalidated_summary.json")
    b = read_json(external / "direct_B_revalidated_summary.json")
    preparation = read_json(external / "annotation_preparation_summary.json")
    official = read_json(external / "annotation_final_summary.json")
    qwen = read_json(external / "qwen_evaluation_summary.json")
    glm = read_json(external / "glm_evaluation_summary.json")
    leakage = read_json(external / "real_leakage_v4_summary.json")
    tests = read_json(external / "offline_test_verification_106.json")
    history = read_json(repro / "history_minimal_verification.json")
    b_glm = read_json(repro / "B_GLM_verification.json")
    controlled = read_json(root / "llm_proof" / "results" / "final_v2_gate.json")
    registry = read_json(root / "experiment_registry.json")
    cost = read_json(external / "cost_breakdown.json")

    criteria = {
        "controlled_final_complete": controlled.get("passed") is True and controlled.get("icml_ready") is False,
        "a_revalidated_only_insufficient": a["sealed_packages"] == 106 and a["vt_label_counts"] == {"INSUFFICIENT": 106} and a["operational_failure_packages"] == 134,
        "b_revalidated_only_insufficient": b["sealed_packages"] == 46 and b["vt_label_counts"] == {"INSUFFICIENT": 46} and b["operational_failure_packages"] == 194,
        "preparation_pairs_all_insufficient_kappa_null": preparation["sealed_pairs"] == 39 and preparation["raw_agreement_metrics"]["confusion_A_rows_B_columns"]["INSUFFICIENT"]["INSUFFICIENT"] == 39 and preparation["raw_agreement_metrics"]["cohen_kappa_unweighted_three_value"] is None and preparation["raw_agreement_metrics"]["kappa_null_reason"] == "CHANCE_AGREEMENT_ONE" and preparation["disagreement_work_items"] == 0,
        "official_join_only_after_vt_sealed": official["sealed_and_official_joined_cases"] == 39 and official["vt_final_counts"] == {"INSUFFICIENT": 39} and official["official_reports_read_only_after_all_vt_sealed"] is True and official["third_adjudications"] == 0 and official["official_resolved_counts"] == {"False": 17, "None": 13, "True": 9},
        "qwen_negative_no_identifiable": qwen["packages"] == 240 and all(item["mean_difference_right_minus_left"] is None for item in qwen["comparisons"]) and qwen["by_method"]["local"]["no_valid_output_n"] == 151 and qwen["by_method"]["direct"]["no_valid_output_n"] == 134,
        "glm_incomplete_negative": glm["packages"] == 60 and glm["by_method"]["local"]["no_valid_output_n"] == 54 and glm["by_method"]["direct"]["no_valid_output_n"] == 41 and all(item["mean_difference_right_minus_left"] is None for item in glm["comparisons"]),
        "operational_failures_not_scientific_unresolved": qwen["by_method"]["local"]["operational_failures_are_not_scientific_unresolved"] is True and glm["by_method"]["local"]["operational_failures_are_not_scientific_unresolved"] is True,
        "final_leakage_scan_passed": leakage["passed"] is True and leakage["finding_count"] == 0 and leakage["model_call_requests_scanned"] == 15101 and leakage["work_prompt_files_scanned"] == 138,
        "offline_tests_passed": tests["passed"] is True and tests["tests_run"] == 106,
        "history_reproducibility_verified": history["passed"] is True and history["secret_finding_count"] == 0 and history["chunks"] == 208,
        "b_glm_reproducibility_verified": b_glm["passed"] is True and b_glm["secret_finding_count"] == 0 and b_glm["chunks"] == 211,
        "cost_missingness_not_zero_filled": cost["qwen_a_direct_and_local"]["endpoint_cost_usd"] is None and cost["invoice_cost"] == "not_measured_billing_api_403",
        "open_limitations_preserved": registry["production_external_validity"] == "open" and registry["global_checker_soundness"] == "open" and registry["icml_ready"] is False and qwen["icml_ready"] is False and glm["icml_ready"] is False,
    }
    passed = all(criteria.values())
    summary = {
        "schema_version": "external_v5_final_gate_v1",
        "criteria": criteria,
        "passed": passed,
        "status": "EXPERIMENTAL_GATES_COMPLETE_WITH_NEGATIVE_EXTERNAL_RESULTS" if passed else "EXPERIMENTAL_GATES_BLOCKED",
        "qwen": {
            "direct_and_cascade_unresolved": 240,
            "local_unresolved": 240,
            "direct_no_valid_output": 134,
            "local_no_valid_output": 151,
            "identifiable_pairs": 0,
            "direct_reference_pairs": 39,
            "local_reference_pairs": 7,
            "direct_lower_bound": 0.1625,
            "local_lower_bound": 0.029166666666666667,
            "upper_bound": 1.0,
        },
        "glm": {
            "complete_accounting_grid": True,
            "complete_provider_call_grid": False,
            "response_files_present": 125,
            "response_files_missing": 51,
            "direct_compliant": 6,
            "direct_unresolved": 54,
            "local_unresolved": 60,
            "local_no_valid_output": 54,
            "identifiable_pairs": 0,
        },
        "annotation": {
            "sealed_pairs": 39,
            "all_insufficient": True,
            "raw_agreement": 1.0,
            "cohen_kappa": None,
            "kappa_null_reason": "CHANCE_AGREEMENT_ONE",
            "third_adjudications_required": 0,
            "official_resolved_counts": official["official_resolved_counts"],
        },
        "hashes": {
            "direct_A_revalidated_summary": sha256_file(external / "direct_A_revalidated_summary.json"),
            "direct_B_revalidated_summary": sha256_file(external / "direct_B_revalidated_summary.json"),
            "annotation_preparation_summary": sha256_file(external / "annotation_preparation_summary.json"),
            "annotation_final_summary": sha256_file(external / "annotation_final_summary.json"),
            "qwen_evaluation_summary": sha256_file(external / "qwen_evaluation_summary.json"),
            "glm_evaluation_summary": sha256_file(external / "glm_evaluation_summary.json"),
            "real_leakage_v4_summary": sha256_file(external / "real_leakage_v4_summary.json"),
            "history_minimal_verification": sha256_file(repro / "history_minimal_verification.json"),
            "B_GLM_verification": sha256_file(repro / "B_GLM_verification.json"),
            "controlled_final_gate": sha256_file(root / "llm_proof" / "results" / "final_v2_gate.json"),
        },
        "production_external_validity": "open",
        "global_checker_soundness": "open",
        "invoice_cost": "not_measured",
        "icml_ready": False,
        "model_calls_by_gate": 0,
    }
    write_json(args.output, summary)
    print(json.dumps({"passed": passed, "failed_criteria": [key for key, value in criteria.items() if not value], "icml_ready": False}, sort_keys=True))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
