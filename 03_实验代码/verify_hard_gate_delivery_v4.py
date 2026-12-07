#!/usr/bin/env python3
"""Verify hard-gate delivery, frozen actor identity, old-final integrity and secrets."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re


def load(path: Path):
    return json.loads(path.read_text())


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root
    results = root / "results"
    hard = load(results / "hard_gate_summary.json")
    provider = load(results / "local_qwen/provider_summary.json")
    natural = load(results / "local_qwen/natural_actor_combined/summary.json")
    natural_rows = load(results / "local_qwen/natural_actor_combined/per_run.json")
    external = load(results / "external_expansion/summary.json")
    original_external = load(results / "external/summary.json")
    cost = load(results / "cascade_cost_round7/summary.json")
    literature = load(results / "literature_review_2026-11-23.json")
    freeze = load(root / "protocol/local_qwen_actor_rolling_freeze.json")
    round6_manifest = load(results / "reproducibility_manifest_round6.json")
    old_hashes = {item["path"]: item["sha256"] for item in round6_manifest["files"]}

    rolling_manifests = sorted((root / "runs/local_qwen_natural_v2_2_rolling").glob("*/*/run_manifest.json"))
    rolling_failures = []
    expected_code_hashes = {
        "actor_code_sha256": freeze["actor_code_sha256"],
        "client_code_sha256": freeze["client_code_sha256"],
        "tool_code_sha256": freeze["tool_code_sha256"],
    }
    for manifest_path in rolling_manifests:
        manifest = load(manifest_path)
        for field, expected in expected_code_hashes.items():
            if manifest.get(field) != expected:
                rolling_failures.append({"manifest": str(manifest_path), "field": field})
        if manifest.get("source_spec_sha256") != freeze["rolling_spec_sha256"]:
            rolling_failures.append({"manifest": str(manifest_path), "field": "source_spec_sha256"})
        if manifest.get("protocol_version") != "local_qwen_natural_actor_v2_2_rolling":
            rolling_failures.append({"manifest": str(manifest_path), "field": "protocol_version"})
        if not (manifest_path.parent / "actor_result.json").exists():
            rolling_failures.append({"manifest": str(manifest_path), "field": "missing_actor_result"})
    current_frozen_hashes = {
        "rolling_spec_sha256": sha256(root / "protocol/local_qwen_actor_rolling_spec.json"),
        "actor_code_sha256": sha256(root.parent / "03_实验代码/local_qwen_actor_v2.py"),
        "client_code_sha256": sha256(root.parent / "03_实验代码/local_qwen_client_v2.py"),
        "tool_code_sha256": sha256(root.parent / "03_实验代码/ordinary_agent_tool_v2.py"),
    }
    current_freeze_mismatches = [field for field, value in current_frozen_hashes.items() if freeze[field] != value]
    run_keys = [(row["model_path"], row["task_id"]) for row in natural_rows]
    latency_failures = []
    for size, model in provider["local_qwen_direct_same_12_packages"].items():
        total = (model["completed_generation_latency_ms"] + model["completed_tokenization_overhead_ms"] +
                 model["context_limit_tokenization_latency_ms"])
        if abs(total - model["total_client_latency_ms_reconstructed"]) > 1e-6:
            latency_failures.append(size)
    old_final_path = "10_icml_soundness_v4/results/final_sealed/summary.json"
    old_final_unchanged = old_hashes.get(old_final_path) == sha256(results / "final_sealed/summary.json")

    secret_patterns = [
        re.compile(r"sk-[A-Za-z0-9_-]{20,}"), re.compile(r"AKIA[A-Z0-9]{16}"),
        re.compile(r"LTAI[A-Za-z0-9]{12,}"), re.compile(r"AIza[A-Za-z0-9_-]{20,}"),
    ]
    secret_hits = []
    scan_files = list((root.parent / "03_实验代码").glob("*.py")) + list((root.parent / "03_实验代码").glob("*.rb"))
    scan_files += [root / "当前研究结论.md", root / "negative_results.md",
                   root / "paper/ICML_硬门槛扩展_2026-11-23.md", root / "paper/近邻文献复核_2026-11-23.md"]
    for path in scan_files:
        text = path.read_text(encoding="utf-8", errors="replace")
        if any(pattern.search(text) for pattern in secret_patterns):
            secret_hits.append(str(path))

    checks = {
        "all_nine_pilot_gates_pass": hard["all_listed_pilot_experimental_gates_passed"] and len(hard["pilot_experimental_gates"]) == 9,
        "icml_ready_remains_false": hard["icml_ready"] is False,
        "old_round6_final_hash_unchanged": old_final_unchanged,
        "rolling_48_manifests_present": len(rolling_manifests) == 48,
        "rolling_manifest_identities_match_freeze": not rolling_failures,
        "current_actor_code_and_spec_match_freeze": not current_freeze_mismatches,
        "combined_72_unique_model_task_runs": len(run_keys) == len(set(run_keys)) == 72,
        "natural_12_families_two_seeds": natural["families"] == 12 and natural["seeds"] == [11, 42],
        "natural_six_successes_and_failures_retained": natural["successes"] == 6 and
            natural["failure_categories"].get("independent_test_failed") == 31 and
            natural["failure_categories"].get("recursion_limit") == 27,
        "all_72_test_and_protected_files_unchanged": natural["test_files_unchanged"] == 72 and natural["protected_files_unchanged"] == 72,
        "provider_latency_components_exact": not latency_failures,
        "provider_54_hosted_and_12_local": provider["hosted_kimi_direct"]["correct"] == 54 and
            all(model["packages"] == 12 for model in provider["local_qwen_direct_same_12_packages"].values()),
        "external_54_and_no_canary_leaks": external["total_samples_with_original_pilot"] == 54 and
            not external["input_gold_canary_violations"] and not original_external["input_gold_canary_violations"],
        "external_second_review_no_disagreement": load(results / "external_expansion/label_review.json")["decision_disagreements"] == 0,
        "cascade_304_decisions_match": cost["all_decisions_match_frozen"] and cost["packages"] == 304,
        "literature_targeted_and_no_first": literature["targeted_review_complete"] and
            not literature["broad_first_claim_supported"] and not literature["exact_conjunction_first_claim_established"],
        "no_common_secret_pattern_hits_in_self_code_and_reports": not secret_hits,
        "existing_visual_acceptance_retained": load(root / "paper/visual_acceptance.json").get("all_passed") is True,
    }
    output = {
        "protocol_version": "soundness_v4_hard_gate_delivery_verification_v1",
        "checks": checks, "passed": all(checks.values()),
        "rolling_manifest_failures": rolling_failures, "current_freeze_mismatches": current_freeze_mismatches,
        "latency_failures": latency_failures, "secret_hit_files": secret_hits,
        "old_final_sha256": old_hashes.get(old_final_path),
        "source_sha256": {
            "hard_gate_summary": sha256(results / "hard_gate_summary.json"),
            "provider_summary": sha256(results / "local_qwen/provider_summary.json"),
            "natural_combined": sha256(results / "local_qwen/natural_actor_combined/summary.json"),
            "external_expansion": sha256(results / "external_expansion/summary.json"),
            "cascade_cost": sha256(results / "cascade_cost_round7/summary.json"),
            "rolling_freeze": sha256(root / "protocol/local_qwen_actor_rolling_freeze.json"),
        },
        "claim_boundary": "Machine consistency and integrity verification, not an ICML acceptance judgment or proof of global soundness.",
    }
    (results / "delivery_verification.json").write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"passed": output["passed"], "failed_checks": [name for name, value in checks.items() if not value],
                      "rolling_manifests": len(rolling_manifests), "output": str(results / "delivery_verification.json")}, sort_keys=True))
    return 0 if output["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
