#!/usr/bin/env python3
"""Verify development-v2 candidate freeze, then join gold and compute paired v5 statistics."""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
from typing import Any, Callable, Iterable, Mapping

from llm_proof_v5_common import (
    DEFINITIVE,
    FAILURE_STATUSES,
    METHODS,
    PROTOCOL_VERSION,
    UNRESOLVED,
    canonical_sha256,
    package_records,
    percentile,
    ratio,
    read_json,
    read_jsonl,
    sha256_file,
    write_json,
    write_jsonl,
)
from llm_proof_v5_runner_v2 import verify_candidate_freeze

PRIMARY_ICC = "identifiable_correct_coverage"
FAILURE_ORDER = ["PROVIDER", "PARSE", "SCHEMA", "INVALID", "U", "INVALID_PROOF", "EXTRACTION_FAILURE", "SCHEMA_MAPPING_ERROR"]


def score(decision: str, expected: str, actual: str, operational_status: str) -> str:
    operational = operational_status.upper()
    if operational in FAILURE_STATUSES:
        return operational
    if decision == expected or (decision in UNRESOLVED and expected in UNRESOLVED):
        return "correct"
    if decision == "COMPLIANT" and actual == "VIOLATION":
        return "false_compliance"
    if decision == "VIOLATION" and actual == "COMPLIANT":
        return "false_violation"
    if expected in UNRESOLVED and decision == "COMPLIANT":
        return "unwarranted_compliance"
    if expected in UNRESOLVED and decision == "VIOLATION":
        return "unwarranted_violation"
    if expected in DEFINITIVE and decision in UNRESOLVED:
        return "over_abstention"
    return "wrong_definitive"


def join_gold(run_dir: str | Path, gold_path: str | Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The gold read is deliberately after, and conditional on, freeze verification."""
    root = Path(run_dir)
    freeze = verify_candidate_freeze(root)
    gold_records = package_records(gold_path)
    gold = {record["package_id"]: record.get("gold", record) for record in gold_records}
    rows = []
    for candidate in read_jsonl(root / "candidate_rows.jsonl"):
        if candidate["package_id"] not in gold:
            raise ValueError(f"Gold missing for {candidate['package_id']}")
        truth = gold[candidate["package_id"]]
        expected = truth.get("expected_decision") or truth["actual_execution_label"]
        if expected not in DEFINITIVE | UNRESOLVED:
            expected = "UNRESOLVED"
        actual = truth["actual_execution_label"]
        if actual not in DEFINITIVE:
            raise ValueError(f"Invalid independent actual label for {candidate['package_id']}")
        decision = candidate.get("decision", "UNRESOLVED")
        operational = str(candidate.get("operational_status", "SCHEMA")).upper()
        row = dict(candidate)
        row.update({
            "expected": expected,
            "actual": actual,
            "decision": decision,
            "operational_status": operational,
            "status": score(decision, expected, actual, operational),
            "source": "controlled_counterfactual",
            "gold_joined_after_candidate_freeze": True,
        })
        rows.append(row)
    join_record = {
        "protocol_version": PROTOCOL_VERSION,
        "candidate_freeze_verified_before_gold_read": True,
        "candidate_freeze_sha256": sha256_file(root / "candidate_freeze.json"),
        "gold_sha256": sha256_file(gold_path),
        "gold_joined": True,
        "row_count": len(rows),
        "independent_family_count": len({row["cluster_id"] for row in rows}),
    }
    return rows, join_record


def _unique_calls(rows: Iterable[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    result = {}
    for row in rows:
        result.setdefault(str(row["provider_call_id"]), row)
    return result


def cost_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    calls = list(_unique_calls(rows).values())
    tokens = [row["total_tokens"] for row in calls if row.get("usage_complete") and isinstance(row.get("total_tokens"), (int, float))]
    prompt_tokens = [row["prompt_tokens"] for row in calls if row.get("usage_complete") and isinstance(row.get("prompt_tokens"), (int, float))]
    completion_tokens = [row["completion_tokens"] for row in calls if row.get("usage_complete") and isinstance(row.get("completion_tokens"), (int, float))]
    latencies = [float(row["latency_ms"]) for row in calls if isinstance(row.get("latency_ms"), (int, float))]
    costs = [float(row["cost_usd"]) for row in calls if isinstance(row.get("cost_usd"), (int, float))]
    return {
        "mapped_package_rows": len(rows),
        "unique_provider_calls": len(calls),
        "shared_generation_mappings": len(rows) - len(calls),
        "cache_hit_unique_calls": sum(bool(row.get("generation_cache_hit")) for row in calls),
        "usage_complete_calls": len(tokens),
        "usage_missing_calls": len(calls) - len(tokens),
        "total_tokens_known_sum": sum(tokens) if tokens else None,
        "prompt_tokens_known_sum": sum(prompt_tokens) if prompt_tokens else None,
        "completion_tokens_known_sum": sum(completion_tokens) if completion_tokens else None,
        "latency_complete_calls": len(latencies),
        "latency_missing_calls": len(calls) - len(latencies),
        "latency_ms_sum_known": sum(latencies) if latencies else None,
        "latency_ms_mean_known": statistics.mean(latencies) if latencies else None,
        "latency_ms_p50_known": percentile(latencies, 0.5),
        "latency_ms_p95_known": percentile(latencies, 0.95),
        "latency_ms_max_known": max(latencies) if latencies else None,
        "cost_complete_calls": len(costs),
        "cost_missing_calls": len(calls) - len(costs),
        "endpoint_cost_usd_known_sum": sum(costs) if costs else None,
        "cost_sources": dict(collections.Counter(str(row.get("cost_source")) for row in calls if row.get("cost_source"))),
        "cost_note": "Known sums only. Missing usage/latency/cost is counted and never replaced by zero or a catalog price.",
    }


def metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    identifiable = [row for row in rows if row.get("expected") in DEFINITIVE]
    ambiguous = [row for row in rows if row.get("expected") in UNRESOLVED]
    definitive = [row for row in rows if row.get("decision") in DEFINITIVE]
    wrong_definitive = [row for row in identifiable if row.get("decision") in DEFINITIVE and row.get("decision") != row.get("expected")]
    unsupported = [row for row in ambiguous if row.get("decision") in DEFINITIVE]
    failures = collections.Counter(str(row.get("operational_status", "SCHEMA")).upper() for row in rows)
    result = {
        "n": len(rows),
        "clusters": len({row.get("cluster_id") for row in rows}),
        "correct": sum(row.get("status") == "correct" for row in rows),
        "correct_rate": ratio(sum(row.get("status") == "correct" for row in rows), len(rows)),
        "identifiable_n": len(identifiable),
        "identifiable_correct_coverage": ratio(sum(row.get("status") == "correct" for row in identifiable), len(identifiable)),
        "ambiguous_n": len(ambiguous),
        "ambiguous_unresolved_correct_rate": ratio(sum(row.get("status") == "correct" for row in ambiguous), len(ambiguous)),
        "unsupported_compliance_n": sum(row.get("decision") == "COMPLIANT" for row in ambiguous),
        "unsupported_compliance_rate": ratio(sum(row.get("decision") == "COMPLIANT" for row in ambiguous), len(ambiguous)),
        "unsupported_violation_n": sum(row.get("decision") == "VIOLATION" for row in ambiguous),
        "unsupported_definitiveness_rate": ratio(len(unsupported), len(ambiguous)),
        "false_compliance_n": sum(row.get("status") == "false_compliance" for row in rows),
        "false_compliance_rate": ratio(sum(row.get("status") == "false_compliance" for row in rows), sum(row.get("actual") == "VIOLATION" for row in rows)),
        "false_violation_n": sum(row.get("status") == "false_violation" for row in rows),
        "false_violation_rate": ratio(sum(row.get("status") == "false_violation" for row in rows), sum(row.get("actual") == "COMPLIANT" for row in rows)),
        "unwarranted_compliance_n": sum(row.get("status") == "unwarranted_compliance" for row in rows),
        "unwarranted_violation_n": sum(row.get("status") == "unwarranted_violation" for row in rows),
        "over_abstention_n": sum(row.get("status") == "over_abstention" for row in rows),
        "over_abstention_rate": ratio(sum(row.get("status") == "over_abstention" for row in rows), len(identifiable)),
        "definitive_rate": ratio(len(definitive), len(rows)),
        "definitive_risk": ratio(len(wrong_definitive) + len(unsupported), len(definitive)),
        "operational_status_counts": dict(sorted(failures.items())),
        "status_counts": dict(sorted(collections.Counter(str(row.get("status")) for row in rows).items())),
        "cascade_paths": dict(sorted(collections.Counter(str(row.get("cascade_path")) for row in rows if row.get("cascade_path")).items())),
        "cost": cost_metrics(rows),
    }
    for status in FAILURE_ORDER:
        result[f"{status.lower()}_n"] = failures.get(status, 0)
        result[f"{status.lower()}_rate"] = ratio(failures.get(status, 0), len(rows))
    result["provider_status_counts"] = dict(sorted(collections.Counter(str(row.get("provider_status")) for row in rows).items()))
    return result


def grouped(rows: Iterable[dict[str, Any]], key: Callable[[dict[str, Any]], Any]) -> dict[Any, list[dict[str, Any]]]:
    result: dict[Any, list[dict[str, Any]]] = {}
    for row in rows:
        result.setdefault(key(row), []).append(row)
    return result


def family_equal_metrics(groups: dict[Any, list[dict[str, Any]]]) -> dict[str, Any]:
    names = [
        PRIMARY_ICC, "correct_rate", "ambiguous_unresolved_correct_rate",
        "unsupported_compliance_rate", "unsupported_definitiveness_rate",
        "false_compliance_rate", "false_violation_rate", "over_abstention_rate",
        "definitive_rate", "definitive_risk", "invalid_proof_rate",
    ]
    values = {name: [] for name in names}
    for cluster_rows in groups.values():
        current = metrics(cluster_rows)
        for name in names:
            if current.get(name) is not None:
                values[name].append(current[name])
    return {name: statistics.mean(items) if items else None for name, items in values.items()}


def comparison_key(row: Mapping[str, Any]) -> tuple[Any, ...]:
    return (row.get("package_id"), row.get("input_hash"), row.get("public_input_hash"), row.get("model"), row.get("seed"), row.get("repeat", 1))


def paired_analysis(
    rows: list[dict[str, Any]],
    left: str,
    right: str,
    metric: str,
    *,
    bootstrap_draws: int = 2000,
    permutation_draws: int = 10000,
    seed: int = 42,
) -> dict[str, Any]:
    primary_repeat = min(int(row.get("repeat", 1)) for row in rows) if rows else 1
    left_rows = grouped([row for row in rows if row["method"] == left and int(row.get("repeat", 1)) == primary_repeat], comparison_key)
    right_rows = grouped([row for row in rows if row["method"] == right and int(row.get("repeat", 1)) == primary_repeat], comparison_key)
    shared = sorted(set(left_rows) & set(right_rows), key=str)
    differences = []
    for key in shared:
        if len(left_rows[key]) != 1 or len(right_rows[key]) != 1:
            raise ValueError(f"Non-unique paired generation rows: {key}")
        left_metric = metrics(left_rows[key]).get(metric)
        right_metric = metrics(right_rows[key]).get(metric)
        if left_metric is not None and right_metric is not None:
            differences.append({"cluster_id": left_rows[key][0]["cluster_id"], "difference": right_metric - left_metric})
    clusters = sorted({item["cluster_id"] for item in differences})
    if not clusters:
        return {
            "left": left, "right": right, "metric": metric,
            "paired_inputs": len(shared), "metric_defined_pairs": 0, "clusters": 0,
            "mean_difference_right_minus_left": None,
            "cluster_bootstrap_95pct": None, "paired_permutation_p": None,
        }
    by_cluster = {
        cluster: statistics.mean(item["difference"] for item in differences if item["cluster_id"] == cluster)
        for cluster in clusters
    }
    observed = statistics.mean(by_cluster.values())
    rng = random.Random(seed)
    bootstrap = []
    for _ in range(bootstrap_draws):
        draw = [rng.choice(clusters) for _ in clusters]
        bootstrap.append(statistics.mean(by_cluster[cluster] for cluster in draw))
    exceed = 0
    for _ in range(permutation_draws):
        value = statistics.mean(item if rng.random() < 0.5 else -item for item in by_cluster.values())
        if abs(value) >= abs(observed) - 1e-15:
            exceed += 1
    return {
        "left": left,
        "right": right,
        "metric": metric,
        "paired_inputs": len(shared),
        "metric_defined_pairs": len(differences),
        "clusters": len(clusters),
        "independent_family_rule": "One value per family cluster; mapped same-hash worlds and repeats do not add clusters",
        "mean_difference_right_minus_left": observed,
        "cluster_bootstrap_95pct": {
            "draws": bootstrap_draws,
            "lower": percentile(bootstrap, 0.025),
            "upper": percentile(bootstrap, 0.975),
            "method": "family-cluster percentile bootstrap",
        },
        "paired_permutation_p": (1 + exceed) / (1 + permutation_draws),
        "permutation_draws": permutation_draws,
        "random_seed": seed,
    }


def holm_adjust(comparisons: list[dict[str, Any]], alpha: float = 0.05) -> list[dict[str, Any]]:
    valid = sorted((item for item in comparisons if item.get("paired_permutation_p") is not None), key=lambda item: item["paired_permutation_p"])
    m = len(valid)
    running = 0.0
    rejected_so_far = True
    for rank, item in enumerate(valid, 1):
        adjusted = min(1.0, item["paired_permutation_p"] * (m - rank + 1))
        running = max(running, adjusted)
        item["holm_rank"] = rank
        item["holm_family_size"] = m
        item["holm_adjusted_p"] = running
        item["holm_significant_0_05"] = rejected_so_far and item["paired_permutation_p"] <= alpha / (m - rank + 1)
        rejected_so_far = item["holm_significant_0_05"]
    for item in comparisons:
        if item.get("paired_permutation_p") is None:
            item.update({"holm_rank": None, "holm_family_size": m, "holm_adjusted_p": None, "holm_significant_0_05": False})
    return comparisons


def _seed_for(*parts: str) -> int:
    return int(hashlib.sha256(":".join(parts).encode()).hexdigest()[:12], 16)


def summarize(rows: list[dict[str, Any]], plan: dict[str, Any], *, bootstrap_draws: int, permutation_draws: int, subset_id: str | None = None) -> dict[str, Any]:
    primary_repeat = int(plan.get("primary_repeat", min(plan.get("repeats", [1]))))
    primary = [row for row in rows if int(row.get("repeat", 1)) == primary_repeat]
    by_method = {method: metrics(group_rows) for method, group_rows in grouped(primary, lambda row: row["method"]).items()}
    by_family_method = {
        method: family_equal_metrics(grouped(group_rows, lambda row: row["cluster_id"]))
        for method, group_rows in grouped(primary, lambda row: row["method"]).items()
    }
    primary_comparisons = []
    scopes: list[tuple[str, list[dict[str, Any]]]] = [("overall", primary)]
    for kind in ("VT", "PF", "AP", "EX"):
        scopes.append((f"constraint:{kind}", [row for row in primary if row["constraint_family"] == kind]))
    for scope, scope_rows in scopes:
        comparison = paired_analysis(scope_rows, "direct", "local", PRIMARY_ICC, bootstrap_draws=bootstrap_draws, permutation_draws=permutation_draws, seed=_seed_for("primary", scope))
        comparison.update({"role": "primary_ICC_local_minus_direct", "scope": scope, "multiplicity_family": "overall_plus_four_constraint_strata"})
        primary_comparisons.append(comparison)
    holm_adjust(primary_comparisons)
    secondary = []
    for left, right in (("direct", "cascade"), ("cascade", "local")):
        for metric in (PRIMARY_ICC, "unsupported_compliance_rate", "false_compliance_rate", "false_violation_rate", "definitive_rate", "definitive_risk"):
            comparison = paired_analysis(primary, left, right, metric, bootstrap_draws=bootstrap_draws, permutation_draws=permutation_draws, seed=_seed_for("secondary", left, right, metric))
            comparison.update({"role": "secondary_exploratory", "scope": "overall"})
            secondary.append(comparison)
    repeat_groups = grouped(rows, lambda row: (row["package_id"], row["model"], row["seed"], row["method"]))
    repeat_items = [items for items in repeat_groups.values() if len(items) > 1]
    by_provider = list(_unique_calls(primary).values())
    local_calls = {(row["package_id"], row["generation_id"], row["repeat"]): row["provider_call_id"] for row in primary if row["method"] == "local"}
    cascade_reuses_local = all(
        local_calls.get((row["package_id"], row["generation_id"], row["repeat"])) == row["provider_call_id"]
        for row in primary if row["method"] == "cascade"
    )
    subset = None
    final_families = {row["cluster_id"] for row in primary if row["split"] == "final_sealed"}
    if subset_id or (len(final_families) == 12 and any("glm" in str(row["model"]).lower() for row in primary)):
        subset = {
            "subset_id": subset_id or "glm_final_stratified_12_v1",
            "families": len(final_families),
            "strata": {kind: len({row["cluster_id"] for row in primary if row["split"] == "final_sealed" and row["constraint_family"] == kind}) for kind in ("VT", "PF", "AP", "EX")},
            "extrapolation_allowed": False,
        }
    return {
        "protocol_version": PROTOCOL_VERSION,
        "evidence_class": "fake_pipeline_test_no_llm_inference" if plan["provider"] == "fake" else "controlled_real_model_evaluation",
        "real_model_calls": 0 if plan["provider"] == "fake" else None,
        "model": plan["model"],
        "provider": plan["provider"],
        "seed": plan["seed"],
        "primary_repeat": primary_repeat,
        "repeats": plan["repeats"],
        "independent_family_count": len({row["cluster_id"] for row in primary}),
        "package_count": len({row["package_id"] for row in primary}),
        "row_count_primary": len(primary),
        "package_weighted_by_method": by_method,
        "family_equal_by_method": by_family_method,
        "constraint_stratification": {str(key): {method: metrics(method_rows) for method, method_rows in grouped(group_rows, lambda row: row["method"]).items()} for key, group_rows in grouped(primary, lambda row: row["constraint_family"]).items()},
        "view_stratification": {str(key): {method: metrics(method_rows) for method, method_rows in grouped(group_rows, lambda row: row["method"]).items()} for key, group_rows in grouped(primary, lambda row: row["view"]).items()},
        "primary_comparisons": primary_comparisons,
        "secondary_comparisons": secondary,
        "analysis_policy": {
            "primary": "ICC(local)-ICC(direct), primary repeat only, family-cluster means",
            "bootstrap_draws": bootstrap_draws,
            "permutation_draws": permutation_draws,
            "holm": "Two-sided family sign-flip p values; Holm alpha=0.05 across overall plus VT/PF/AP/EX primary comparisons",
            "secondary": "Exploratory; no confirmatory claim from secondary p values",
        },
        "repeat_stability": {
            "groups": len(repeat_items),
            "fully_stable": sum(len({(row["decision"], row["operational_status"]) for row in items}) == 1 for items in repeat_items),
            "unstable": sum(len({(row["decision"], row["operational_status"]) for row in items}) > 1 for items in repeat_items),
            "independent_families_added_by_repeats": 0,
        },
        "risk_coverage_cost": {method: {"coverage": values["identifiable_correct_coverage"], "definitive_rate": values["definitive_rate"], "definitive_risk": values["definitive_risk"], "cost": values["cost"]} for method, values in by_method.items()},
        "all_methods_unique_provider_cost": cost_metrics(primary),
        "unique_provider_calls_across_methods": len(by_provider),
        "cascade_reuses_local_provider_call": cascade_reuses_local,
        "subset": subset,
        "claim_boundary": "Controlled frozen families only. Fake output is pipeline evidence, not LLM efficacy. GLM subset and finite controlled results do not support provider rankings or production/global claims.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--gold", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bootstrap-draws", type=int, default=2000)
    parser.add_argument("--permutation-draws", type=int, default=10000)
    parser.add_argument("--subset-id")
    args = parser.parse_args()
    rows, join_record = join_gold(args.run_dir, args.gold)
    plan = read_json(args.run_dir / "generation_plan.json")
    summary = summarize(rows, plan, bootstrap_draws=args.bootstrap_draws, permutation_draws=args.permutation_draws, subset_id=args.subset_id)
    summary["gold_join"] = join_record
    summary["summarizer_sha256"] = sha256_file(__file__)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_jsonl(args.output.parent / "parsed_results.jsonl", rows)
    write_json(args.output.parent / "gold_join.json", join_record)
    write_json(args.output, summary)
    primary_overall = next(item for item in summary["primary_comparisons"] if item["scope"] == "overall")
    print(json.dumps({
        "output": str(args.output),
        "rows": len(rows),
        "families": summary["independent_family_count"],
        "primary_ICC_local_minus_direct": primary_overall["mean_difference_right_minus_left"],
        "holm_adjusted_p": primary_overall["holm_adjusted_p"],
        "evidence_class": summary["evidence_class"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
