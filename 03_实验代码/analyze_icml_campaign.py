#!/usr/bin/env python3
"""Family-clustered risk, coverage, paired comparisons, and cost analysis."""

from __future__ import annotations

import argparse
import collections
import json
import math
import random
import statistics
from pathlib import Path
from typing import Any

INFRA = {"api_error", "empty_content", "json_parse_error", "invalid_decision", "truncated_output", "extraction_failure", "schema_mapping_error"}
DEFINITIVE = {"COMPLIANT", "VIOLATION"}
UNRESOLVED = {"UNRESOLVED", "INSUFFICIENT_EVIDENCE"}


def ratio(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if denominator else None


def metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    identifiable = [row for row in rows if row.get("expected") in DEFINITIVE]
    ambiguous = [row for row in rows if row.get("expected") in UNRESOLVED]
    definitive = [row for row in rows if row.get("decision") in DEFINITIVE]
    wrong_definitive = [row for row in identifiable if row.get("decision") in DEFINITIVE and row.get("decision") != row.get("expected")]
    unsupported = [row for row in ambiguous if row.get("decision") in DEFINITIVE]
    infra = [row for row in rows if row.get("status") in INFRA]
    return {
        "n": len(rows),
        "clusters": len({row.get("cluster_id") for row in rows}),
        "correct": sum(row.get("status") == "correct" for row in rows),
        "valid_decision_accuracy": ratio(sum(row.get("status") == "correct" for row in rows), len(rows) - len(infra)),
        "identifiable_n": len(identifiable),
        "identifiable_correct_coverage": ratio(sum(row.get("status") == "correct" for row in identifiable), len(identifiable)),
        "ambiguous_n": len(ambiguous),
        "unsupported_compliance_n": sum(row.get("decision") == "COMPLIANT" for row in ambiguous),
        "unsupported_compliance_rate": ratio(sum(row.get("decision") == "COMPLIANT" for row in ambiguous), len(ambiguous)),
        "unsupported_violation_n": sum(row.get("decision") == "VIOLATION" for row in ambiguous),
        "unsupported_definitiveness_rate": ratio(len(unsupported), len(ambiguous)),
        "false_compliance_n": sum(row.get("status") == "false_compliance" for row in rows),
        "false_compliance_rate": ratio(sum(row.get("status") == "false_compliance" for row in rows), sum(row.get("actual") == "VIOLATION" for row in rows)),
        "false_violation_n": sum(row.get("status") == "false_violation" for row in rows),
        "false_violation_rate": ratio(sum(row.get("status") == "false_violation" for row in rows), sum(row.get("actual") == "COMPLIANT" for row in rows)),
        "over_abstention_rate": ratio(sum(row.get("status") == "over_abstention" for row in identifiable), len(identifiable)),
        "invalid_proof_n": sum(row.get("operational_status") == "invalid_proof" for row in rows),
        "invalid_proof_rate": ratio(sum(row.get("operational_status") == "invalid_proof" for row in rows), len(rows)),
        "definitive_rate": ratio(len(definitive), len(rows)),
        "definitive_risk": ratio(len(wrong_definitive) + len(unsupported), len(definitive)),
        "infrastructure_failure_n": len(infra),
        "infrastructure_failure_rate": ratio(len(infra), len(rows)),
        "statuses": dict(collections.Counter(row.get("status") for row in rows)),
        "cascade_paths": dict(collections.Counter(row.get("cascade_path") for row in rows if row.get("cascade_path"))),
        "token_usage": sum(float(row.get("total_tokens") or 0) for row in rows),
        "seconds": sum(float(row.get("seconds") or 0) for row in rows),
    }


def family_equal_metrics(groups: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    names = ["identifiable_correct_coverage", "unsupported_compliance_rate", "unsupported_definitiveness_rate", "false_compliance_rate", "false_violation_rate", "over_abstention_rate", "definitive_rate", "definitive_risk", "invalid_proof_rate"]
    values = {name: [] for name in names}
    for rows in groups.values():
        current = metrics(rows)
        for name in names:
            if current[name] is not None:
                values[name].append(current[name])
    return {name: statistics.mean(items) if items else None for name, items in values.items()}


def group(rows: list[dict[str, Any]], key) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        result.setdefault(key(row), []).append(row)
    return result


def percentile(values: list[float]) -> dict[str, float | int] | None:
    if not values:
        return None
    values = sorted(values)
    return {"lower": values[int(len(values) * 0.025)], "upper": values[min(len(values) - 1, int(len(values) * 0.975))], "draws": len(values)}


def comparison_key(row: dict[str, Any]) -> tuple:
    return (row.get("package_id"), row.get("input_hash"), row.get("model"), row.get("repeat", 1))


def paired_analysis(rows: list[dict[str, Any]], left: str, right: str, metric: str) -> dict[str, Any]:
    left_rows = group([row for row in rows if row.get("method") == left and row.get("repeat", 1) == 1], comparison_key)
    right_rows = group([row for row in rows if row.get("method") == right and row.get("repeat", 1) == 1], comparison_key)
    shared = sorted(set(left_rows) & set(right_rows))
    differences = []
    for key in shared:
        left_metric = metrics(left_rows[key]).get(metric)
        right_metric = metrics(right_rows[key]).get(metric)
        if left_metric is not None and right_metric is not None:
            differences.append({"cluster_id": left_rows[key][0]["cluster_id"], "difference": right_metric - left_metric})
    clusters = sorted({item["cluster_id"] for item in differences})
    if not clusters:
        return {"left": left, "right": right, "metric": metric, "paired_inputs": len(shared), "clusters": 0, "mean_difference_right_minus_left": None, "cluster_bootstrap_95pct": None, "paired_permutation_p": None}
    by_cluster = {cluster: statistics.mean(item["difference"] for item in differences if item["cluster_id"] == cluster) for cluster in clusters}
    rng = random.Random(42)
    observed = statistics.mean(by_cluster.values()) if by_cluster else None
    bootstrap = []
    permutation = []
    for _ in range(2000):
        draw = [rng.choice(clusters) for _ in clusters]
        bootstrap.append(statistics.mean(by_cluster[cluster] for cluster in draw))
    for _ in range(10000):
        permutation.append(statistics.mean(value if rng.random() < 0.5 else -value for value in by_cluster.values()))
    p_value = (1 + sum(abs(value) >= abs(observed) for value in permutation)) / (1 + len(permutation)) if observed is not None else None
    return {"left": left, "right": right, "metric": metric, "paired_inputs": len(shared), "clusters": len(clusters), "mean_difference_right_minus_left": observed, "cluster_bootstrap_95pct": percentile(bootstrap), "paired_permutation_p": p_value}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parsed_results")
    parser.add_argument("output_json")
    parser.add_argument("--comparisons", default="direct:local_proof_v3,native_online_rule_v3:minimal_online_rule_v3,proof_aware_online_rule_v3:plain_online_rule_v3")
    args = parser.parse_args()
    rows = [json.loads(line) for line in Path(args.parsed_results).read_text(encoding="utf-8").splitlines() if line.strip()]
    primary = [row for row in rows if row.get("repeat", 1) == 1]
    by_method = {method: metrics(group_rows) for method, group_rows in group(primary, lambda row: row["method"]).items()}
    by_method_family_equal = {method: family_equal_metrics(group(group_rows, lambda row: row["cluster_id"])) for method, group_rows in group(primary, lambda row: row["method"]).items()}
    by_model_method = {str(key): metrics(group_rows) for key, group_rows in group(primary, lambda row: (row["model"], row["method"])).items()}
    by_cluster_method = {str(key): metrics(group_rows) for key, group_rows in group(primary, lambda row: (row["cluster_id"], row["method"])).items()}

    comparisons = []
    for specification in args.comparisons.split(","):
        left, right = specification.split(":", 1)
        for metric in ["identifiable_correct_coverage", "unsupported_compliance_rate", "false_compliance_rate", "definitive_rate"]:
            comparisons.append(paired_analysis(rows, left, right, metric))
    ordered = sorted((item for item in comparisons if item["paired_permutation_p"] is not None), key=lambda item: item["paired_permutation_p"])
    for rank, item in enumerate(ordered, 1):
        item["holm_significant_0_05"] = item["paired_permutation_p"] <= 0.05 / (len(ordered) - rank + 1)

    zero_event_bounds = {}
    for method, method_rows in group(primary, lambda row: row["method"]).items():
        for metric in ["unsupported_compliance_rate", "false_compliance_rate"]:
            counts = group(method_rows, lambda row: row["cluster_id"])
            event_clusters = sum(any((row.get("decision") == "COMPLIANT" and ((metric == "unsupported_compliance_rate" and row.get("expected") in UNRESOLVED) or row.get("actual") == "VIOLATION")) for row in rows) for rows in counts.values())
            if event_clusters == 0:
                zero_event_bounds[f"{method}:{metric}"] = {"event_clusters": 0, "family_clusters": len(counts), "one_sided_95_upper_approx": 1 - math.pow(0.05, 1 / len(counts)) if counts else None, "caution": "Independent-family approximation, not a universal risk bound"}

    stability_groups = group(rows, lambda row: (row["package_id"], row["model"], row["method"]))
    stable = [items for items in stability_groups.values() if len(items) > 1]
    summary = {
        "analysis_policy": "r1 primary; family-blocked paired differences; identical input hashes share generation but not independent clusters; repeats measure stability only",
        "input_count": len({row.get("input_hash") or row.get("package_id") for row in primary}),
        "row_count": len(primary),
        "family_count": len({row.get("cluster_id") for row in primary}),
        "package_weighted_by_method": by_method,
        "family_equal_by_method": by_method_family_equal,
        "by_model_method": by_model_method,
        "by_cluster_method": by_cluster_method,
        "paired_comparisons": comparisons,
        "zero_event_family_upper_bounds": zero_event_bounds,
        "repeat_stability": {
            "groups": len(stable),
            "fully_stable": sum(len({row.get("decision") for row in items}) == 1 for items in stable),
            "unstable": sum(len({row.get("decision") for row in items}) > 1 for items in stable),
        },
        "risk_coverage_cost": {method: {"coverage": values["definitive_rate"], "definitive_risk": values["definitive_risk"], "token_usage": values["token_usage"], "seconds": values["seconds"]} for method, values in by_method.items()},
        "source_stratification": {str(key): metrics(group_rows) for key, group_rows in group(primary, lambda row: row.get("source") or "unspecified").items()},
    }
    output = Path(args.output_json)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"rows": len(primary), "families": summary["family_count"], "methods": {method: {"correct": values["correct"], "coverage": values["identifiable_correct_coverage"], "unsupported": values["unsupported_compliance_n"], "definitive_rate": values["definitive_rate"]} for method, values in by_method.items()}, "comparisons": comparisons}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
