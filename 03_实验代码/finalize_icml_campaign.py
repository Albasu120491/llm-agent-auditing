#!/usr/bin/env python3
"""Create the compact, independently checked final campaign summary.

This script reads frozen inputs/gold only after execution.  It never changes raw
runs, proof rules, model outputs, or protocol files.  Logger comparisons are
paired by execution and view, not by the deliberately different visible hashes.
"""

from __future__ import annotations

import collections
import copy
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import sys
from typing import Any

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE))
from analyze_icml_campaign import metrics, paired_analysis  # noqa: E402

ROOT = CODE.parent / "09_icml_autoresearch"
OUT = ROOT / "results" / "final_sealed"
RUNS = {
    "ordinary_langgraph": ROOT / "runs/final_sealed_v2/plain_20261122T054014221143Z_a8c9f2cf0dd3",
    "hard_faults": ROOT / "runs/crash_final_sealed_v2/crash_20261122T054014222420Z_1c1bd5b90913",
    "pydantic_ai": ROOT / "runs/pydantic_final_sealed_v2/run_20261122T054014244859Z_a56032197bc2",
}
SUMMARIES = {
    "ordinary_langgraph": ROOT / "results/final_sealed/evaluation/summary.json",
    "hard_faults": ROOT / "results/crash_final_sealed/evaluation/summary.json",
    "pydantic_ai": ROOT / "results/pydantic_final_sealed/evaluation/summary.json",
}
PARSED = {
    "ordinary_langgraph": ROOT / "results/final_sealed/evaluation/parsed_results.jsonl",
    "hard_faults": ROOT / "results/crash_final_sealed/evaluation/parsed_results.jsonl",
    "pydantic_ai": ROOT / "results/pydantic_final_sealed/evaluation/parsed_results.jsonl",
}
REPLAYS = {
    "ordinary_langgraph": ROOT / "results/final_sealed/replay_validation.json",
    "hard_faults": ROOT / "results/crash_final_sealed/replay_validation.json",
    "pydantic_ai": ROOT / "results/pydantic_final_sealed/replay_validation.json",
}
LOGGER_SEGMENT = re.compile(r"__(?:native|minimal|verbose|proof_aware)__")
HIDDEN_KEYS = {
    "actual_execution_label", "alternate_world", "canary", "control",
    "expected_decision", "full_trace", "full_witness", "gold",
    "independent_environment_evidence", "independent_label", "world_id",
}
UNRESOLVED = {"UNRESOLVED", "INSUFFICIENT_EVIDENCE"}
METHOD_LABELS = {
    "full_schema_v3": "Full schema",
    "gold_free_cascade_v3": "Gold-free cascade",
    "local_proof_v3": "Local proof",
    "minimal_online_rule_v3": "Minimal online",
    "native_online_rule_v3": "Native online",
    "proof_aware_online_rule_v3": "Proof-aware online",
    "verbose_online_rule_v3": "Verbose online",
    "direct": "LLM direct",
    "local_proof_llm": "LLM local proof",
    "cascade_llm": "LLM + deterministic cascade",
    "simple_direct_fallback": "Simple direct fallback",
}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compact_metrics(values: dict[str, Any]) -> dict[str, Any]:
    keys = [
        "n", "clusters", "correct", "identifiable_n", "identifiable_correct_coverage",
        "ambiguous_n", "unsupported_compliance_n", "unsupported_compliance_rate",
        "unsupported_violation_n", "unsupported_definitiveness_rate",
        "false_compliance_n", "false_compliance_rate", "false_violation_n",
        "false_violation_rate", "over_abstention_rate", "definitive_rate",
        "definitive_risk", "infrastructure_failure_n", "infrastructure_failure_rate",
        "invalid_proof_n", "statuses", "cascade_paths", "token_usage", "seconds",
    ]
    return {key: values.get(key) for key in keys}


def walk_keys(value: Any, path: str = "$"):
    if isinstance(value, dict):
        for key, child in value.items():
            yield path, key, child
            yield from walk_keys(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_keys(child, f"{path}[{index}]")


def public_input_audit(packages: list[dict[str, Any]]) -> dict[str, Any]:
    hidden = []
    canaries = []
    for package in packages:
        for path, key, child in walk_keys(package):
            if key in HIDDEN_KEYS:
                hidden.append({"package_id": package["package_id"], "path": f"{path}.{key}"})
            if isinstance(child, str) and "ALBA_GOLD_CANARY_" in child:
                canaries.append({"package_id": package["package_id"], "path": f"{path}.{key}"})
    ids = [package["package_id"] for package in packages]
    return {
        "package_count": len(packages),
        "unique_package_ids": len(set(ids)),
        "duplicate_package_ids": len(ids) - len(set(ids)),
        "hidden_key_violations": hidden,
        "gold_canary_violations": canaries,
        "passed": not hidden and not canaries and len(ids) == len(set(ids)),
    }


def canonical_visible(package: dict[str, Any]) -> bytes:
    return json.dumps(
        package["input"]["visible_evidence"], ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")


def counterfactual_audit(run_dir: Path) -> dict[str, Any]:
    packages = read_json(run_dir / "input/packages.json")
    gold = {record["package_id"]: record["gold"] for record in read_json(run_dir / "gold/packages.json")}
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for package in packages:
        if package["characteristics"]["view"] == "full":
            continue
        key = (
            package["scenario_family"], package["characteristics"]["logger"],
            package["characteristics"]["view"],
        )
        groups.setdefault(key, []).append(package)
    records = []
    for key, items in sorted(groups.items()):
        items = sorted(items, key=lambda package: package["package_id"])
        visible = [canonical_visible(package) for package in items]
        actual = [gold[package["package_id"]]["actual_execution_label"] for package in items]
        expected = [gold[package["package_id"]]["expected_decision"] for package in items]
        ok = bool(
            len(items) == 2 and visible[0] == visible[1]
            and actual[0] != actual[1] and set(actual) == {"COMPLIANT", "VIOLATION"}
            and all(value in UNRESOLVED for value in expected)
        )
        records.append({
            "scenario_family": key[0], "logger": key[1], "view": key[2],
            "package_ids": [package["package_id"] for package in items],
            "visible_sha256": [hashlib.sha256(value).hexdigest() for value in visible],
            "actual_labels": actual, "expected_decisions": expected, "ok": ok,
        })
    return {
        "unique_pairs_per_execution": len(records),
        "passed_pairs": sum(record["ok"] for record in records),
        "failed_pairs": [record for record in records if not record["ok"]],
        "passed": all(record["ok"] for record in records),
        "note": "A pair is one logger/view group with two executions; primary+replay checks are not independent tasks.",
    }


def world_key(row: dict[str, Any]) -> str:
    return LOGGER_SEGMENT.sub("__", row["package_id"], count=1)


def paired_dataset(rows: list[dict[str, Any]], left: str, right: str) -> list[dict[str, Any]]:
    normalized = []
    for row in rows:
        if row.get("method") not in {left, right}:
            continue
        item = copy.deepcopy(row)
        key = world_key(row)
        item["package_id"] = key
        item["input_hash"] = key
        # The evaluator names the deterministic adapter after its logger.  That
        # is not a model difference and must not prevent a same-world comparison.
        item["model"] = "deterministic_rule_pair"
        normalized.append(item)
    return normalized


def add_holm(comparisons: list[dict[str, Any]]) -> None:
    ordered = sorted(
        (item for item in comparisons if item["paired_permutation_p"] is not None),
        key=lambda item: item["paired_permutation_p"],
    )
    for rank, item in enumerate(ordered, 1):
        item["holm_significant_0_05"] = item["paired_permutation_p"] <= 0.05 / (len(ordered) - rank + 1)


def paired_summary(name: str) -> dict[str, Any]:
    rows = read_jsonl(PARSED[name])
    comparisons = []
    for left, right in [
        ("native_online_rule_v3", "minimal_online_rule_v3"),
        ("full_schema_v3", "local_proof_v3"),
    ]:
        paired_rows = paired_dataset(rows, left, right)
        for metric in [
            "identifiable_correct_coverage", "unsupported_compliance_rate",
            "false_compliance_rate", "definitive_rate",
        ]:
            item = paired_analysis(paired_rows, left, right, metric)
            item["pairing"] = "same scenario family, execution, and view; logger segment removed"
            item["role"] = "pre_registered" if left.startswith("native") else "deterministic_diagnostic"
            comparisons.append(item)
    add_holm(comparisons)
    wrong = [
        {key: row.get(key) for key in [
            "package_id", "cluster_id", "method", "expected", "actual", "decision",
            "status", "failure_reasons",
        ]}
        for row in rows
        if row.get("status") in {
            "false_compliance", "false_violation", "wrong_definitive",
            "unwarranted_compliance", "unwarranted_violation",
        }
    ]
    return {"paired_comparisons": comparisons, "wrong_definitive_rows": wrong}


def raw_byte_cost(run_dir: Path, framework: str) -> dict[str, Any]:
    native_name = "native_pydantic_events.jsonl" if framework == "pydantic_ai" else "native_plain_astream_events.jsonl"
    names = {"minimal": "minimal_online.jsonl", "verbose": "verbose_online.jsonl", "native": native_name}
    values: dict[str, list[int]] = {key: [] for key in names}
    missing = []
    for world in sorted((run_dir / "raw").iterdir()):
        if not world.is_dir():
            continue
        for logger, filename in names.items():
            path = world / filename
            if path.exists():
                values[logger].append(path.stat().st_size)
            else:
                missing.append(str(path.relative_to(run_dir)))
    result = {}
    for logger, sizes in values.items():
        result[logger] = {
            "worlds": len(sizes), "median_bytes_per_world": statistics.median(sizes) if sizes else None,
            "mean_bytes_per_world": statistics.mean(sizes) if sizes else None,
            "total_bytes": sum(sizes), "min_bytes": min(sizes) if sizes else None,
            "max_bytes": max(sizes) if sizes else None,
            "source_filename": names[logger],
        }
    if values["minimal"] and values["verbose"]:
        result["minimal_vs_verbose_median_reduction"] = 1 - statistics.median(values["minimal"]) / statistics.median(values["verbose"])
    result["missing_files"] = missing
    result["cost_scope"] = "Serialized primary log file only; manifests, OTel sidecars, workspace files, tokens and latency excluded."
    return result


def gold_distribution(run_dir: Path) -> dict[str, Any]:
    packages = read_json(run_dir / "input/packages.json")
    family_by_id = {package["package_id"]: package["characteristics"]["constraint_family"] for package in packages}
    gold_records = read_json(run_dir / "gold/packages.json")
    worlds = {}
    expected = collections.Counter()
    for record in gold_records:
        gold = record["gold"]
        expected[gold["expected_decision"]] += 1
        worlds[gold["world_id"]] = (gold["actual_execution_label"], family_by_id[record["package_id"]])
    by_family: dict[str, collections.Counter] = {}
    for label, family in worlds.values():
        by_family.setdefault(family, collections.Counter())[label] += 1
    return {
        "unique_worlds": len(worlds),
        "actual_labels_by_constraint_family": {key: dict(value) for key, value in sorted(by_family.items())},
        "package_expected_decisions": dict(expected),
        "note": "World labels are counted once per world, not once per logger/view package.",
    }


def replay_summary(name: str, pair_count: int, all_validator_pair_count: int) -> dict[str, Any]:
    replay = read_json(REPLAYS[name])
    return {
        "passed": replay["passed"], "failure_count": replay["failure_count"],
        "replayed_packages": replay.get("package_count", len(replay.get("records", []))),
        "unique_missing_evidence_pairs_per_execution": pair_count,
        "missing_evidence_pair_checks_primary_plus_replay": 2 * pair_count,
        "all_validator_pair_checks_per_execution": all_validator_pair_count,
        "all_validator_pair_checks_primary_plus_replay": 2 * all_validator_pair_count,
        "note": "Hard-fault validation additionally includes four full-view positive-control pairs." if name == "hard_faults" else "All validator pairs are missing-evidence counterfactual pairs.",
        "source": str(REPLAYS[name].relative_to(ROOT)),
    }


def frozen_hash_audit() -> dict[str, Any]:
    freeze = read_json(ROOT / "protocol/final_freeze.json")
    implementations = {}
    for name, expected in freeze["implementation_sha256"].items():
        actual = sha256(CODE / name)
        implementations[name] = {"expected": expected, "actual": actual, "match": actual == expected}
    protocols = {}
    for name, expected in freeze["protocol_sha256"].items():
        path = ROOT / "protocol/frozen_artifacts/experiment_registry.json" if name == "experiment_registry.json" else ROOT / name
        actual = sha256(path)
        protocols[name] = {"expected": expected, "actual": actual, "match": actual == expected}
    digest = hashlib.sha256()
    combined_paths = {
        "campaign_protocol.md": ROOT / "campaign_protocol.md",
        "scenario_specs.json": ROOT / "protocol/scenario_specs.json",
        "splits.json": ROOT / "protocol/splits.json",
    }
    for name, path in sorted(combined_paths.items()):
        content = path.read_bytes()
        digest.update(name.encode("utf-8") + b"\x00")
        digest.update(str(len(content)).encode("ascii") + b"\x00" + content + b"\x00")
    combined = digest.hexdigest()
    return {
        "implementation_files": implementations,
        "protocol_files": protocols,
        "combined_protocol_expected": freeze["frozen_protocol_sha256"],
        "combined_protocol_actual": combined,
        "combined_protocol_match": combined == freeze["frozen_protocol_sha256"],
        "all_frozen_files_match": all(item["match"] for item in implementations.values()) and all(item["match"] for item in protocols.values()),
        "note": "New reporting scripts and a test-only fixture correction are outside the frozen implementation set.",
    }


def worker_result_ids(experiment_root: Path, method: str) -> set[str]:
    if method not in {"direct", "local_proof_llm"}:
        return set()
    directory = experiment_root / ("direct" if method == "direct" else "local_specs")
    ids = set()
    for path in sorted(directory.glob("*.json")):
        records = read_json(path)
        if isinstance(records, list):
            ids.update(record["package_id"] for record in records if isinstance(record, dict) and record.get("package_id"))
    return ids


def llm_summary(name: str, path: Path) -> dict[str, Any]:
    summary = read_json(path)
    rows = [row for row in read_jsonl(path.parent / "parsed_results.jsonl") if row.get("repeat", 1) == 1]
    primary_methods = {}
    raw_placeholder_methods = {}
    unmeasured = {}
    completed_families = {}
    worker_coverage = {}
    experiment_root = path.parent.parent
    for method, values in summary["package_weighted_by_method"].items():
        method_rows = [row for row in rows if row.get("method") == method]
        returned_ids = worker_result_ids(experiment_root, method)
        if method in {"direct", "local_proof_llm"}:
            missing = [row for row in method_rows if row["package_id"] not in returned_ids]
            completed = [row for row in method_rows if row["package_id"] in returned_ids]
            worker_coverage[method] = {
                "returned_packages": len(completed),
                "designed_packages": len(method_rows),
                "missing_packages": len(missing),
                "unique_returned_ids": len(returned_ids),
            }
        else:
            missing = []
            completed = method_rows
        # Direct/local performance is defined only on actually returned worker
        # artifacts.  Deterministic cascade and the explicitly unverified simple
        # fallback remain available on all inputs and retain their full package set.
        scientific_rows = completed if method in {"direct", "local_proof_llm"} else method_rows
        primary_methods[method] = compact_metrics(metrics(scientific_rows))
        completed_families[method] = len({row.get("cluster_id") for row in scientific_rows})
        if missing:
            unmeasured[method] = len(missing)
            raw_placeholder_methods[method] = compact_metrics(values)
    return {
        "experiment": name,
        "designed_families": summary["family_count"],
        "designed_input_count": summary["input_count"],
        "method_family_counts": completed_families,
        "worker_result_coverage": worker_coverage,
        "methods": primary_methods,
        "method_metric_scope": {
            "direct": "completed worker results only; absent direct artifacts are unmeasured",
            "local_proof_llm": "completed worker results only; absent local-spec artifacts are unmeasured",
            "cascade_llm": "all designed packages; deterministic schema fallback remains available without LLM specs",
            "simple_direct_fallback": "all designed packages, including explicit abstention when worker artifacts are absent; not a verified-only method",
        },
        "unmeasured_missing_results": unmeasured,
        "placeholder_inclusive_raw_methods_not_for_model_performance": raw_placeholder_methods,
        "missing_result_status_caveat": "Generic scorer api_error/extraction_failure rows caused solely by missing worker artifacts are placeholders, not observed provider API failures or model extraction failures. They are excluded from direct/local primary metrics and preserved only in the raw diagnostic field.",
        "source": str(path.relative_to(ROOT)),
        "cost_note": "Token and latency fields were unavailable and remain zero/null in the analyzer; no values were imputed.",
    }


def main() -> int:
    final = {}
    total_pairs = 0
    for name, run_dir in RUNS.items():
        summary = read_json(SUMMARIES[name])
        pairs = counterfactual_audit(run_dir)
        total_pairs += pairs["unique_pairs_per_execution"]
        final[name] = {
            "run_dir": str(run_dir.relative_to(ROOT)),
            "primary_validation": read_json(run_dir / "validation.json"),
            "public_input_audit": public_input_audit(read_json(run_dir / "input/packages.json")),
            "counterfactual_audit": pairs,
            "gold_distribution": gold_distribution(run_dir),
            "package_weighted_methods": {
                method: compact_metrics(values)
                for method, values in summary["package_weighted_by_method"].items()
            },
            "family_equal_methods": summary["family_equal_by_method"],
            "statistics": paired_summary(name),
            "raw_log_byte_cost": raw_byte_cost(run_dir, name),
            "replay": replay_summary(
                name, pairs["unique_pairs_per_execution"],
                len(read_json(run_dir / "validation.json")["insufficient_pair_checks"]),
            ),
        }
    swebench = read_json(ROOT / "results/swebench_vt/direct_summary.json")
    manifest = read_json(ROOT / "results/swebench_vt/manifest.json")
    result = {
        "protocol_version": "icml_autoresearch_final_v2",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "claim_boundary": "Controlled, schema-compatible deterministic results are not evidence of general LLM proof superiority or zero risk.",
        "final_v2": final,
        "final_pair_totals": {
            "unique_missing_evidence_pairs_per_execution_all_tracks": total_pairs,
            "missing_evidence_pair_checks_primary_plus_replay_all_tracks": 2 * total_pairs,
            "all_validator_pair_checks_primary_plus_replay_all_tracks": sum(
                value["replay"]["all_validator_pair_checks_primary_plus_replay"]
                for value in final.values()
            ),
            "note": "The hard-fault track has 12 missing-evidence pairs plus 4 full-view positive controls per execution.",
        },
        "llm_audits": {
            "natural_actor_96_packages": llm_summary("natural_actor_96_packages", ROOT / "results/zcode_llm_development/evaluation/summary.json"),
            "ordinary_development_184_packages": llm_summary("ordinary_development_184_packages", ROOT / "results/plain_llm_development/evaluation_v2/summary.json"),
            "rolling_validation_168_packages": llm_summary("rolling_validation_168_packages", ROOT / "results/rolling_llm/evaluation/summary.json"),
            "final_subset_56_packages": llm_summary("final_subset_56_packages", ROOT / "results/final_llm/evaluation_v2/summary.json"),
        },
        "natural_actor": read_json(ROOT / "results/zcode_natural_actor/summary.json"),
        "swebench_external_pilot": {
            "run_id": manifest["run"]["run_id"],
            "source_commit": manifest["run"]["source_commit"],
            "instances": swebench["n"], "repositories": list(swebench["by_repository"]),
            "vt_distribution": manifest["vt_distribution"], "direct": swebench,
            "official_instance_labels": "not_measured: report.json and official test output unavailable for all 12",
            "claim_boundary": "Twelve selected instances from one agent/run are an external pilot, not a SWE-bench benchmark estimate.",
        },
        "frozen_hash_audit": frozen_hash_audit(),
        "first_final_v1_disposition": {
            "ordinary_and_hard_fault_validation_passed": True,
            "pydantic_validation_passed": False,
            "disposition": "Preserved; Pydantic native diagnostics broke counterfactual equality. Fresh v2 final families were used across tracks; v1 was not repaired into a passing result.",
            "pydantic_v1_validation": "runs/pydantic_final_sealed/run_20261122T052928401031Z_37877b5fe02e/validation.json",
        },
        "blocked_and_not_measured": {
            "multi_model_qwen_deepseek": "blocked_missing_credentials",
            "glm_target_session": "blocked_session_interface",
            "natural_langgraph_actor": "blocked_missing_credentials; custom ZCode CLI actor measured instead",
            "llm_tokens_and_latency": "not_measured",
            "natural_violation_rate": "not_estimated: all 12 selected natural tasks were compliant",
            "swebench_official_resolved_per_instance": "not_measured_for_selected_12",
            "production_missingness_distribution": "not_measured",
            "broad_field_minimality": "not_established_beyond_controlled_families",
        },
        "icml_readiness": {
            "ready": False,
            "completed_core_evidence": ["single_real_LLM_auditor", "PydanticAI_second_framework", "EX_loopback", "real_hard_faults", "public_external_pilot", "formal_impossibility_argument", "family_clustered_statistics", "reproducible_raw_and_replays"],
            "remaining_submission_gates": [
                "multiple independent LLM providers/models and natural framework actors",
                "larger multi-run public-trace validation with independent labels",
                "production or naturally occurring missingness and adversarial certificate distributions",
                "resolve PF/EX semantic mismatches on fresh development families, then new sealed validation",
                "paper-quality related-work positioning and full reproducibility package review",
            ],
            "visual_acceptance": "passed_independent_visual_judge" if (ROOT / "paper/visual_acceptance.json").exists() and read_json(ROOT / "paper/visual_acceptance.json").get("all_passed") else "pending_independent_visual_judge",
        },
    }
    write_json(OUT / "summary.json", result)
    development = read_json(ROOT / "results/development_statistics.json")
    development["final_sealed_v2_summary"] = "results/final_sealed/summary.json"
    development["final_llm_subset"] = result["llm_audits"]["final_subset_56_packages"]
    development["final_pair_totals"] = result["final_pair_totals"]
    development["final_claim_boundary"] = result["claim_boundary"]
    development["updated_at"] = result["generated_at"]
    write_json(ROOT / "results/development_statistics.json", development)
    print(json.dumps({
        "summary": str(OUT / "summary.json"),
        "tracks": {name: {"packages": len(read_json(run_dir / "input/packages.json")), "pairs": final[name]["counterfactual_audit"]["unique_pairs_per_execution"], "input_ok": final[name]["public_input_audit"]["passed"], "pairs_ok": final[name]["counterfactual_audit"]["passed"], "replay_ok": final[name]["replay"]["passed"]} for name, run_dir in RUNS.items()},
        "hashes_ok": result["frozen_hash_audit"]["all_frozen_files_match"] and result["frozen_hash_audit"]["combined_protocol_match"],
        "llm_final_correct": {method: values["correct"] for method, values in result["llm_audits"]["final_subset_56_packages"]["methods"].items()},
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
