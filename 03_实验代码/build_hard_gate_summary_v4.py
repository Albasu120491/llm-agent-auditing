#!/usr/bin/env python3
"""Build the canonical hard-gate machine summary from verified result artifacts."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path


def load(path: Path):
    return json.loads(path.read_text())


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root
    results = root / "results"
    round6 = load(results / "final_sealed/summary.json")
    paired = load(results / "final_sealed/paired_statistics.json")
    completeness = load(results / "final_sealed_round7/completeness_summary.json")
    provider = load(results / "local_qwen/provider_summary.json")
    natural = load(results / "local_qwen/natural_actor_combined/summary.json")
    external_original = load(results / "external/summary.json")
    external_expansion = load(results / "external_expansion/summary.json")
    missingness = load(results / "external_missingness/summary.json")
    minimality = load(results / "minimality_ex.json")
    cost = load(results / "cascade_cost_round7/summary.json")
    literature = load(results / "literature_review_2026-11-23.json")

    controlled_pass = (
        round6["wrong_definitive_total"] == 0 and round6["main"]["validation"]["ok"] and
        round6["crash"]["validation"]["ok"] and round6["main"]["replay"]["passed"] and
        round6["crash"]["replay"]["passed"] and round6["main"]["validation"]["package_count"] == 304 and
        round6["crash"]["validation"]["package_count"] == 32
    )
    adapter_pass = all(stage["local_infrastructure_failures"] == 0 and stage["wrong_definitive"] == 0
                       for stage in completeness["stages"].values()) and all(
        stage.get("local_equals_full", True) for stage in completeness["stages"].values())
    provider_pass = (provider["provider_architecture"]["two_independent_model_families_measured"] and
                     provider["provider_architecture"]["two_independent_serving_providers_measured"] and
                     provider["hosted_kimi_direct"]["packages"] == 54 and
                     all(model["packages"] == 12 for model in provider["local_qwen_direct_same_12_packages"].values()))
    natural_pass = (natural["runs"] == 72 and natural["families"] == 12 and natural["seeds"] == [11, 42] and
                    len(natural["models"]) == 3 and natural["original_12_family_target_met"] and
                    natural["all_generation_captures_clean"])
    external_pass = (external_expansion["total_samples_with_original_pilot"] == 54 and
                     len(external_expansion["repositories"]) == 6 and
                     missingness["independent_reviews"]["label_disagreements"] == 0 and
                     missingness["independent_reviews"]["expanded_public_input_gold_leaks"] == 0 and
                     not external_original["input_gold_canary_violations"] and
                     not external_expansion["input_gold_canary_violations"])
    missingness_pass = (missingness["semantic_execution_missingness_after_gold_join"]["packages"] == 54 and
                        missingness["native_public_missingness"]["packages"] == 54 and
                        missingness["protocol_version"] == "external_real_missingness_v2")
    theory_pass = (minimality["world_count"] == 13 and minimality["subset_count"] == 255 and
                   minimality["sufficient_subset_count"] == 3 and
                   len(minimality["inclusion_minimal_sufficient_sets"]) == 2 and
                   minimality["artifact_hash_substitution"]["without_both_sufficient"] is False)
    cost_pass = cost["all_decisions_match_frozen"] and cost["packages"] == 304 and not cost["frozen_decision_mismatches"]
    literature_pass = (literature["targeted_review_complete"] and
                       not literature["broad_first_claim_supported"] and
                       not literature["exact_conjunction_first_claim_established"] and
                       literature["citation_id_or_title_mismatches"] == 0)
    pilot_gates = {
        "controlled_pf_ex_ap_vt_correctness": controlled_pass,
        "controlled_v4_1_adapter_completeness": adapter_pass,
        "two_model_families_and_serving_providers": provider_pass,
        "three_natural_langgraph_actors_12_families_two_seeds": natural_pass,
        "54_sample_three_run_external_validation": external_pass,
        "selected_real_missingness_measurement": missingness_pass,
        "finite_field_necessity_substitution_and_cascade_theory": theory_pass,
        "deterministic_cascade_fallback_cost": cost_pass,
        "targeted_related_work_freshness_and_no_first_claims": literature_pass,
    }
    minimal = provider["local_qwen_direct_same_12_packages"]
    natural_models = natural["models"]
    summary = {
        "protocol_version": "icml_soundness_v4_hard_gate_summary_v3",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "pilot_experimental_gates": pilot_gates,
        "all_listed_pilot_experimental_gates_passed": all(pilot_gates.values()),
        "controlled_correctness": {
            "round6_main_packages": 304, "round6_crash_packages": 32,
            "wrong_definitive_total": round6["wrong_definitive_total"],
            "main_replay_passed": round6["main"]["replay"]["passed"],
            "crash_replay_passed": round6["crash"]["replay"]["passed"],
            "minimal_identifiable_correct_coverage": round6["main"]["evaluation"]["package_weighted_methods"]["minimal_online_rule_v4"]["identifiable_correct_coverage"],
            "native_identifiable_correct_coverage": round6["main"]["evaluation"]["package_weighted_methods"]["native_online_rule_v4"]["identifiable_correct_coverage"],
            "paired_statistics": paired,
            "v4_1_completeness": completeness["stages"],
        },
        "two_provider_direct_audits": {
            "hosted_kimi": provider["hosted_kimi_direct"],
            "local_qwen_same_12": minimal,
            "claim_boundary": provider["claim_boundary"],
        },
        "natural_actor_72_runs": {
            "runs": natural["runs"], "families": natural["families"], "seeds": natural["seeds"],
            "successes": natural["successes"], "final_version_tested": natural["final_version_tested"],
            "exact_deployments": natural["exact_deployments"],
            "test_files_unchanged": natural["test_files_unchanged"],
            "protected_files_unchanged": natural["protected_files_unchanged"],
            "models": natural_models, "stages": natural["stages"],
            "natural_pydantic_actor": natural["natural_pydantic_actor"],
        },
        "external_validation": {
            "samples": 54, "instances": 18, "agent_runs": 3, "repositories": external_expansion["repositories"],
            "vt_distribution": external_expansion["total_vt_distribution"],
            "test_result_distribution": external_expansion["total_test_result_distribution"],
            "official_true_vt_violation": external_expansion["total_official_true_vt_violation"],
            "second_review_samples": missingness["independent_reviews"]["original_critical_samples"] + missingness["independent_reviews"]["expanded_samples"],
            "second_review_disagreements": missingness["independent_reviews"]["label_disagreements"],
            "real_missingness": missingness["semantic_execution_missingness_after_gold_join"],
            "native_schema_missingness": missingness["native_public_missingness"],
            "claim_boundary": missingness["claim_boundary"],
        },
        "finite_theory": {
            "worlds": minimality["world_count"], "subsets": minimality["subset_count"],
            "sufficient_subsets": minimality["sufficient_subset_count"],
            "inclusion_minimal_sets": len(minimality["inclusion_minimal_sufficient_sets"]),
            "minimum_cardinality": minimality["minimum_cardinality"],
            "minimum_mean_bytes": minimality["minimum_mean_bytes"],
            "hitting_set_lower_bound_mean_bytes": minimality["hitting_set_lower_bound_mean_bytes"],
            "substitution": minimality["artifact_hash_substitution"]["interpretation"],
            "minimal_set_decisions": [item["world_decisions"] for item in minimality["inclusion_minimal_sufficient_sets"]],
            "checker_completeness_closed": False,
            "reason": "Each semantic minimal set still has one UNRESOLVED and one INVALID_PROOF in the finite world model; adapter completeness is not arbitrary proof-generation or global checker completeness.",
        },
        "cascade_cost": {
            "packages": cost["packages"], "decision_mismatches": len(cost["frozen_decision_mismatches"]),
            "model_calls": cost["model_calls"], "fallback_token_cost": cost["fallback_token_cost"],
            "fallback_routes": cost["fallback_route_packages"], "fallback_fraction": cost["fallback_route_fraction"],
            "schema_eager_for_all": cost["schema_computation_eager_for_all_packages"],
            "latency_all": cost["latency_ms_all_packages"], "latency_fallback_routes": cost["latency_ms_fallback_routes_only"],
        },
        "related_work": {
            "targeted_review_complete": literature["targeted_review_complete"],
            "systematic_or_exhaustive_review": literature["systematic_or_exhaustive_review"],
            "official_full_text_works_checked": literature["official_full_text_works_checked"],
            "official_abstract_only_works_checked": literature["official_abstract_only_works_checked"],
            "broad_first_claim_supported": literature["broad_first_claim_supported"],
            "exact_conjunction_first_claim_established": literature["exact_conjunction_first_claim_established"],
            "report": literature["report"],
        },
        "source_sha256": {
            "round6_final": sha256(results / "final_sealed/summary.json"),
            "round7_completeness": sha256(results / "final_sealed_round7/completeness_summary.json"),
            "provider": sha256(results / "local_qwen/provider_summary.json"),
            "natural_combined": sha256(results / "local_qwen/natural_actor_combined/summary.json"),
            "external_original": sha256(results / "external/summary.json"),
            "external_expansion": sha256(results / "external_expansion/summary.json"),
            "missingness": sha256(results / "external_missingness/summary.json"),
            "minimality": sha256(results / "minimality_ex.json"),
            "cascade_cost": sha256(results / "cascade_cost_round7/summary.json"),
            "literature_review": sha256(results / "literature_review_2026-11-23.json"),
            "literature_report": sha256(root / "paper/近邻文献复核_2026-11-23.md"),
        },
        "remaining_open_for_icml": [
            "Checker completeness is not closed beyond the deterministic identity-spec adapter; the finite minimal sets retain UNRESOLVED cases.",
            "The 54 public samples and 72 natural runs are selected pilots, not benchmark/population estimates or a natural violation-rate measurement.",
            "Natural PydanticAI actor behavior is not measured; Pydantic controlled collection does not substitute for it.",
            "Hosted provider per-sample token, latency and monetary cost are not measured; only batch wall-clock is available.",
            "No paper-quality or acceptance guarantee follows from these operational gates; broader worlds, labels and external validation remain necessary for a strong submission.",
        ],
        "icml_ready": False,
        "all_conceivable_hard_gates_solved": False,
        "conclusion": "The previously blocked provider, natural-actor, external-missingness and deterministic-cost experiments now have real pilot evidence. Controlled soundness and finite theory are reproducible, but full ICML readiness is not established and must not be inferred from pilot gate completion.",
        "old_final_policy": "No old final raw result is edited by this summary. Cost analysis is public-only post-hoc measurement with zero decision mismatches; failed protocols and invalid derived analyses are retained separately.",
    }
    output = results / "hard_gate_summary.json"
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "pilot_gates": pilot_gates,
                      "all_pilot_gates": summary["all_listed_pilot_experimental_gates_passed"],
                      "icml_ready": summary["icml_ready"]}, sort_keys=True))
    return 0 if summary["all_listed_pilot_experimental_gates_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
