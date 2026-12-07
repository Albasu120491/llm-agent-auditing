#!/usr/bin/env python3
"""Descriptive direct/local/cascade agreement with a validated independent model reference."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
from typing import Any

from external_v5_annotation import verify_blind_annotation
from external_v5_registry import canonical_json, sha256_text

EXPECTED = {"C": "COMPLIANT", "V": "VIOLATION", "INSUFFICIENT": "UNRESOLVED"}
DETERMINATE = {"COMPLIANT", "VIOLATION"}
OPERATIONAL_FAILURES = {
    "PROVIDER", "PARSE", "SCHEMA", "SCHEMA_MAPPING_ERROR", "EXTRACTION_FAILURE",
    "DIRECT_OPERATIONAL_FAILURE", "DIRECT_CHUNK_INCOMPLETE", "HTTP_ERROR",
    "TRANSPORT_ERROR", "MISSING_RESPONSE", "PROVIDER_ERROR", "CHUNK_FAILURE",
}
DEFAULT_EVALUATED_IDENTITY = "Qwen/Qwen2.5-32B-Instruct@5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd"
DEFAULT_REFERENCE_IDENTITY = "Qwen/Qwen3-32B-AWQ@0499c3ac83fdef8810b907a23894ba91e95eddd8"


def canonical_bytes(value: Any) -> bytes:
    return (canonical_json(value) + "\n").encode("utf-8")


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_bytes(value))


def _operational(method_result: dict[str, Any]) -> bool:
    return str(method_result.get("operational_status", "UNKNOWN")).upper() in OPERATIONAL_FAILURES


def _annotations(root: Path, slot: str, model_identity: str) -> dict[str, dict[str, Any] | None]:
    results = {}
    expected_identity = sha256_text(model_identity)
    for path in root.glob("shard_*/packages/*/annotation.json"):
        blind_id = path.parent.name
        if blind_id in results:
            raise ValueError(f"Duplicate reference annotation: {blind_id}")
        annotation = json.loads(path.read_text())
        validation_path = path.parent / "direct_validation.json"
        if not validation_path.is_file():
            raise ValueError(f"Missing direct revalidation: {validation_path}")
        validation = json.loads(validation_path.read_text())
        if annotation is not None:
            verify_blind_annotation(annotation)
            if annotation["annotator_slot"] != slot or annotation["model_identity_sha256"] != expected_identity:
                raise ValueError(f"Wrong reference model/slot identity: {path}")
            if validation.get("status") != "SEALED":
                raise ValueError(f"Non-sealed annotation has a non-null value: {path}")
        elif validation.get("status") == "SEALED":
            raise ValueError(f"Sealed validation is missing its annotation: {path}")
        results[blind_id] = annotation
    if len(results) != 240:
        raise ValueError(f"Expected 240 {slot} annotations, found {len(results)}")
    return results


def _local_results(root: Path, expected_packages: int) -> dict[str, dict[str, Any]]:
    shard_summaries = sorted(root.glob("shard_*/summary.json"))
    for path in shard_summaries:
        summary = json.loads(path.read_text())
        if not summary.get("complete_result_grid") or summary.get("planned_packages") != summary.get("result_packages"):
            raise ValueError(f"Incomplete local-generation shard: {path}")
    paths = list(root.glob("shard_*/packages/*/complete.json")) or list(root.glob("packages/*/complete.json"))
    results = {}
    for path in paths:
        result = json.loads(path.read_text())
        if result["status"] != "COMPLETE":
            raise ValueError(f"Non-complete accounting result: {path}")
        blind_id = path.parent.name
        if blind_id in results:
            raise ValueError(f"Duplicate local result: {blind_id}")
        results[blind_id] = result
    if len(results) != expected_packages:
        raise ValueError(f"Expected {expected_packages} local results, found {len(results)}")
    return results


def _usage(root: Path) -> dict[str, Any]:
    summaries = [json.loads(path.read_text()) for path in sorted(root.glob("shard_*/summary.json"))]
    if not summaries and (root / "summary.json").is_file():
        summaries = [json.loads((root / "summary.json").read_text())]
    usages = [summary["usage"] for summary in summaries]
    return {
        "calls": sum(usage["calls"] for usage in usages),
        "usage_complete_calls": sum(usage["usage_complete_calls"] for usage in usages),
        "usage_missing_calls": sum(usage["usage_missing_calls"] for usage in usages),
        "prompt_tokens_known_sum": sum(usage["prompt_tokens_known_sum"] for usage in usages),
        "completion_tokens_known_sum": sum(usage["completion_tokens_known_sum"] for usage in usages),
        "total_tokens_known_sum": sum(usage["total_tokens_known_sum"] for usage in usages),
        "latency_ms_known_sum": sum(usage["latency_ms_known_sum"] for usage in usages),
        "endpoint_cost_usd_known_sum": sum(usage["endpoint_cost_usd_known_sum"] for usage in usages if usage.get("endpoint_cost_usd_known_sum") is not None) if any(usage.get("endpoint_cost_usd_known_sum") is not None for usage in usages) else None,
    }


def _weight(row: dict[str, Any]) -> float:
    value = float(row["sampling_weight"])
    if not math.isfinite(value) or value <= 0:
        raise ValueError("Sampling weights must be finite and positive")
    return value


def _sampling_weight(package: dict[str, Any]) -> tuple[float, str]:
    probability = package.get("package_inclusion_probability", package.get("overall_inclusion_probability"))
    if probability is not None:
        if isinstance(probability, dict):
            numerator, denominator = probability["numerator"], probability["denominator"]
            parsed = numerator / denominator
            if "ratio" in probability and float(Fraction(probability["ratio"])) != parsed:
                raise ValueError("Probability ratio contradicts numerator/denominator")
            if "decimal" in probability and not math.isclose(float(probability["decimal"]), parsed, rel_tol=1e-9):
                raise ValueError("Probability decimal contradicts numerator/denominator")
            probability_text = f"{numerator}/{denominator}"
        else:
            parsed = float(Fraction(str(probability)))
            probability_text = str(probability)
        if not 0 < parsed <= 1:
            raise ValueError("Package inclusion probability must be in (0,1]")
        expected = 1.0 / parsed
        if "sampling_weight" in package and not math.isclose(float(package["sampling_weight"]), expected, rel_tol=1e-9):
            raise ValueError("Explicit sampling weight contradicts inclusion probability")
        return expected, f"1/(package_inclusion_probability={probability_text})"
    if "sampling_weight" not in package:
        raise ValueError("Package lacks sampling_weight and inclusion probability")
    value = float(package["sampling_weight"])
    if not math.isfinite(value) or value <= 0:
        raise ValueError("Sampling weight must be finite and positive")
    return value, "explicit_frozen_sampling_weight"


def _metrics(rows: list[dict[str, Any]], method: str) -> dict[str, Any]:
    method_missing = [row for row in rows if _operational(row[method])]
    valid = [row for row in rows if not _operational(row[method])]
    available = [row for row in valid if row["reference_label"] is not None]
    identifiable = [row for row in available if row["reference_label"] in DETERMINATE]
    ambiguous = [row for row in available if row["reference_label"] == "UNRESOLVED"]
    definitive = [row for row in valid if row[method]["decision"] in DETERMINATE]
    definitive_available = [row for row in definitive if row["reference_label"] is not None]
    definitive_missing_reference = [row for row in definitive if row["reference_label"] is None]
    wrong = [row for row in identifiable if row[method]["decision"] in DETERMINATE and row[method]["decision"] != row["reference_label"]]
    unsupported = [row for row in ambiguous if row[method]["decision"] in DETERMINATE]
    sensitivity = [row for row in rows if row["reference_label"] is not None]
    return {
        "n": len(rows), "method_valid_n": len(valid), "method_missing_n": len(method_missing),
        "method_missing_status_counts": dict(sorted(Counter(str(row[method].get("operational_status", "UNKNOWN")) for row in method_missing).items())),
        "paired_reference_n": len(available),
        "reference_missing_n": sum(row["reference_label"] is None for row in rows),
        "correct_n": sum(row[method]["decision"] == row["reference_label"] for row in available),
        "correct_rate": sum(row[method]["decision"] == row["reference_label"] for row in available) / len(available) if available else None,
        "identifiable_n": len(identifiable),
        "identifiable_correct_coverage": sum(row[method]["decision"] == row["reference_label"] for row in identifiable) / len(identifiable) if identifiable else None,
        "ambiguous_n": len(ambiguous),
        "ambiguous_unresolved_correct_rate": sum(row[method]["decision"] == "UNRESOLVED" for row in ambiguous) / len(ambiguous) if ambiguous else None,
        "unsupported_definitive_n": len(unsupported),
        "unsupported_definitive_rate": len(unsupported) / len(ambiguous) if ambiguous else None,
        "over_abstention_n": sum(row[method]["decision"] == "UNRESOLVED" for row in identifiable),
        "over_abstention_rate": sum(row[method]["decision"] == "UNRESOLVED" for row in identifiable) / len(identifiable) if identifiable else None,
        "definitive_n": len(definitive),
        "definitive_missing_reference_n": len(definitive_missing_reference),
        "definitive_risk": (len(wrong) + len(unsupported)) / len(definitive) if definitive else None,
        "definitive_risk_upper_bound": (len(wrong) + len(unsupported) + len(definitive_missing_reference)) / len(definitive) if definitive else None,
        "definitive_risk_reference_available": (len(wrong) + len(unsupported)) / len(definitive_available) if definitive_available else None,
        "scientific_insufficient_n": sum(row[method]["decision"] == "UNRESOLVED" for row in valid),
        "no_valid_output_n": len(method_missing),
        "failure_as_unresolved_sensitivity": {
            "correct_rate": sum(row[method]["decision"] == row["reference_label"] for row in sensitivity) / len(sensitivity) if sensitivity else None,
            "interpretation": "Sensitivity only: operational failures are treated as UNRESOLVED here, never in the primary scientific agreement metrics.",
        },
        "decision_counts": dict(sorted(Counter(row[method]["decision"] for row in rows).items())),
        "operational_status_counts": dict(sorted(Counter(str(row[method].get("operational_status", "UNKNOWN")) for row in rows).items())),
        "cascade_paths": dict(sorted(Counter(str(row[method].get("cascade_path")) for row in rows).items())),
        "operational_failures_are_not_scientific_unresolved": True,
        "reference_is_not_environment_gold": True,
    }


def _weighted_metrics(rows: list[dict[str, Any]], method: str) -> dict[str, Any]:
    def rate(subset: list[dict[str, Any]], numerator: list[dict[str, Any]]) -> float | None:
        denominator = sum(_weight(row) for row in subset)
        return sum(_weight(row) for row in numerator) / denominator if denominator else None

    method_missing = [row for row in rows if _operational(row[method])]
    valid = [row for row in rows if not _operational(row[method])]
    available = [row for row in valid if row["reference_label"] is not None]
    missing = [row for row in rows if row["reference_label"] is None]
    identifiable = [row for row in available if row["reference_label"] in DETERMINATE]
    ambiguous = [row for row in available if row["reference_label"] == "UNRESOLVED"]
    definitive = [row for row in valid if row[method]["decision"] in DETERMINATE]
    definitive_missing = [row for row in definitive if row["reference_label"] is None]
    correct = [row for row in available if row[method]["decision"] == row["reference_label"]]
    identifiable_correct = [row for row in identifiable if row[method]["decision"] == row["reference_label"]]
    ambiguous_correct = [row for row in ambiguous if row[method]["decision"] == "UNRESOLVED"]
    unsupported = [row for row in ambiguous if row[method]["decision"] in DETERMINATE]
    over_abstention = [row for row in identifiable if row[method]["decision"] == "UNRESOLVED"]
    wrong = [row for row in identifiable if row[method]["decision"] in DETERMINATE and row[method]["decision"] != row["reference_label"]]
    weights = [_weight(row) for row in rows]
    return {
        "weight_sum": sum(weights),
        "effective_sample_size_all": sum(weights) ** 2 / sum(value * value for value in weights),
        "effective_sample_size_all_kish_weight_only": sum(weights) ** 2 / sum(value * value for value in weights),
        "method_missing_weighted_n": sum(_weight(row) for row in method_missing),
        "reference_missing_weighted_rate": rate(rows, missing),
        "correct_rate": rate(available, correct),
        "identifiable_correct_coverage": rate(identifiable, identifiable_correct),
        "ambiguous_unresolved_correct_rate": rate(ambiguous, ambiguous_correct),
        "unsupported_definitive_rate": rate(ambiguous, unsupported),
        "over_abstention_rate": rate(identifiable, over_abstention),
        "definitive_risk": rate(definitive, [*wrong, *unsupported]),
        "definitive_risk_upper_bound": rate(definitive, [*wrong, *unsupported, *definitive_missing]),
        "operational_failures_are_not_scientific_unresolved": True,
        "reference_is_not_environment_gold": True,
        "weight_source": "Frozen prospective inclusion weight; not selected using labels or outcomes",
    }


def _reference_agreement_bounds(rows: list[dict[str, Any]], method: str) -> dict[str, Any]:
    correct = [row for row in rows if not _operational(row[method]) and row["reference_label"] is not None and row[method]["decision"] == row["reference_label"]]
    known_incorrect = [row for row in rows if not _operational(row[method]) and row["reference_label"] is not None and row[method]["decision"] != row["reference_label"]]
    correct_set = {id(row) for row in correct}
    incorrect_set = {id(row) for row in known_incorrect}
    uncertain = [row for row in rows if id(row) not in correct_set and id(row) not in incorrect_set]
    total_weight = sum(_weight(row) for row in rows)
    correct_weight = sum(_weight(row) for row in correct)
    uncertain_weight = sum(_weight(row) for row in uncertain)
    return {
        "unweighted_lower": len(correct) / len(rows),
        "unweighted_upper": (len(correct) + len(uncertain)) / len(rows),
        "design_weighted_lower": correct_weight / total_weight,
        "design_weighted_upper": (correct_weight + uncertain_weight) / total_weight,
        "correct_n": len(correct), "known_incorrect_n": len(known_incorrect), "uncertain_n": len(uncertain),
        "reference_missing_n": sum(row["reference_label"] is None for row in rows),
        "method_missing_n": sum(_operational(row[method]) for row in rows),
        "interpretation": "All-slot agreement bounds with the independent model reference. Only observed correct/incorrect decisions are fixed; reference/method-missing rows vary only in the upper bound. Not environment VT accuracy bounds.",
    }


def _clustered(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    groups = defaultdict(list)
    for row in rows:
        groups[row[key]].append(row)
    result = {}
    for method in ("direct", "local", "cascade"):
        values = [_metrics(group, method) for group in groups.values()]
        result[method] = {
            "groups": len(groups),
            "identifiable_correct_coverage_mean": statistics.mean(value["identifiable_correct_coverage"] for value in values if value["identifiable_correct_coverage"] is not None) if any(value["identifiable_correct_coverage"] is not None for value in values) else None,
            "correct_rate_mean": statistics.mean(value["correct_rate"] for value in values if value["correct_rate"] is not None) if any(value["correct_rate"] is not None for value in values) else None,
            "unsupported_definitive_rate_mean": statistics.mean(value["unsupported_definitive_rate"] for value in values if value["unsupported_definitive_rate"] is not None) if any(value["unsupported_definitive_rate"] is not None for value in values) else None,
        }
    return result


def _comparison(rows: list[dict[str, Any]], left: str, right: str, *, draws: int, seed: int) -> dict[str, Any]:
    per_instance = defaultdict(list)
    for row in rows:
        if row["reference_label"] in DETERMINATE and not _operational(row[left]) and not _operational(row[right]):
            left_metric = int(row[left]["decision"] == row["reference_label"])
            right_metric = int(row[right]["decision"] == row["reference_label"])
            per_instance[row["instance_id"]].append(right_metric - left_metric)
    clusters = {instance: statistics.mean(values) for instance, values in per_instance.items()}
    observed = statistics.mean(clusters.values()) if clusters else None
    rng = random.Random(seed)
    names = sorted(clusters)
    if not names:
        return {
            "left": left, "right": right, "instances": 0,
            "mean_difference_right_minus_left": None,
            "cluster_bootstrap_95pct": {"draws": draws, "lower": None, "upper": None},
            "exploratory_complete_case_not_design_based": True,
            "exploratory_not_confirmatory_accuracy_test": True,
        }
    bootstrap = []
    for _ in range(draws):
        sample = [rng.choice(names) for _ in names]
        bootstrap.append(statistics.mean(clusters[name] for name in sample))
    bootstrap.sort()
    return {
        "left": left, "right": right, "instances": len(names),
        "mean_difference_right_minus_left": observed,
        "cluster_bootstrap_95pct": {"draws": draws, "lower": bootstrap[int(0.025 * (len(bootstrap) - 1))], "upper": bootstrap[int(0.975 * (len(bootstrap) - 1))]},
        "exploratory_complete_case_not_design_based": True,
            "exploratory_not_confirmatory_accuracy_test": True,
    }


def execute(
    local_root: Path, direct_root: Path, sample_path: Path, output: Path, *, draws: int = 2000,
    evaluated_slot: str = "A", evaluated_model_identity: str = DEFAULT_EVALUATED_IDENTITY,
    reference_model_identity: str = DEFAULT_REFERENCE_IDENTITY,
) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(f"Refusing to reuse evaluation output: {output}")
    if evaluated_slot == "B" or evaluated_model_identity == reference_model_identity:
        raise ValueError("Evaluated arm must be independent of the B-only reference")
    sample = json.loads(sample_path.read_text())
    local_results = _local_results(local_root, len(sample["packages"]))
    b_annotations = _annotations(direct_root, "B", reference_model_identity)
    package_by_blind = {}
    for package in sample["packages"]:
        from external_v5_inventory import blind_package_id
        package_by_blind[blind_package_id(package["package_id"])] = package
    rows = []
    for blind_id, result in sorted(local_results.items()):
        package = package_by_blind[blind_id]
        annotation = b_annotations[blind_id]
        if annotation is not None and annotation["evidence_sha256"] != result["evidence_sha256"]:
            raise ValueError(f"Reference/local evidence mismatch for {blind_id}")
        if result["direct"].get("model_identity") != evaluated_model_identity:
            raise ValueError(f"Evaluated model identity mismatch for {blind_id}")
        weight, weight_source = _sampling_weight(package)
        reference = EXPECTED.get(annotation["vt_label"]) if annotation else None
        rows.append({
            "blind_package_id": blind_id, "package_id": package["package_id"],
            "instance_id": package["instance_id"], "run_id": package["run_id"],
            "repository": package["instance_id"].split("__", 1)[0],
            "sampling_weight": weight, "sampling_weight_source": weight_source,
            "reference_label": reference,
            "reference_annotation_sha256": annotation["annotation_sha256"] if annotation else None,
            "reference_model_identity": reference_model_identity,
            "evaluated_model_identity": evaluated_model_identity,
            "reference_source": "Validated independent B model annotation only; evaluated arm is left out; not environment gold",
            "direct": result["direct"], "local": result["local"], "cascade": result["cascade"],
            "top_level_failures": result.get("failures", []),
            "candidate_chunks_complete": result.get("candidate_chunks_complete"),
            "evidence_sha256": result["evidence_sha256"],
        })
    output.mkdir(parents=True)
    with (output / "parsed_results.jsonl").open("wb") as handle:
        for row in rows:
            handle.write(canonical_bytes(row))
    summary = {
        "schema_version": "external_v5_direct_local_cascade_evaluation_v2",
        "packages": len(rows),
        "sample_schema_version": sample.get("schema_version"),
        "sample_package_count": len(sample["packages"]),
        "evaluated_slot": evaluated_slot,
        "evaluated_model_identity": evaluated_model_identity,
        "reference_model_identity": reference_model_identity,
        "reference": "Revalidated B-only independent model labels; not environment gold, official resolved, or human annotation",
        "operational_failure_policy": "NO_VALID_OUTPUT is excluded from scientific three-value agreement and reported separately; failure-as-UNRESOLVED is sensitivity only",
        "by_method": {method: _metrics(rows, method) for method in ("direct", "local", "cascade")},
        "design_weighted_by_method": {method: _weighted_metrics(rows, method) for method in ("direct", "local", "cascade")},
        "reference_agreement_conservative_bounds": {method: _reference_agreement_bounds(rows, method) for method in ("direct", "local", "cascade")},
        "by_instance": _clustered(rows, "instance_id"),
        "by_run": _clustered(rows, "run_id"),
        "by_repository": _clustered(rows, "repository"),
        "comparisons": [
            _comparison(rows, "direct", "local", draws=draws, seed=42),
            _comparison(rows, "direct", "cascade", draws=draws, seed=43),
            _comparison(rows, "local", "cascade", draws=draws, seed=44),
        ],
        "provider_usage": _usage(local_root),
        "official_resolved_used_as_label": False,
        "production_external_validity": "open",
        "icml_ready": False,
    }
    write_json(output / "summary.json", summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-root", type=Path, required=True)
    parser.add_argument("--direct-root", type=Path, required=True)
    parser.add_argument("--sample", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--draws", type=int, default=2000)
    parser.add_argument("--evaluated-slot", choices=["A", "GLM"], default="A")
    parser.add_argument("--evaluated-model-identity", default=DEFAULT_EVALUATED_IDENTITY)
    parser.add_argument("--reference-model-identity", default=DEFAULT_REFERENCE_IDENTITY)
    args = parser.parse_args()
    summary = execute(
        args.local_root, args.direct_root, args.sample, args.output, draws=args.draws,
        evaluated_slot=args.evaluated_slot, evaluated_model_identity=args.evaluated_model_identity,
        reference_model_identity=args.reference_model_identity,
    )
    print(json.dumps({"packages": summary["packages"], "by_method": summary["by_method"], "comparisons": summary["comparisons"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
