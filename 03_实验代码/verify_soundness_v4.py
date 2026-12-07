#!/usr/bin/env python3
"""Independent controlled-final and submission-gate checks for soundness-v4."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re

CODE = Path(__file__).resolve().parent
ROOT = CODE.parent / "10_icml_soundness_v4"
OLD = CODE.parent / "09_icml_autoresearch"
REQUIRED = [
    ROOT / "results/final_sealed/summary.json",
    ROOT / "results/final_sealed/paired_statistics.json",
    ROOT / "results/final_sealed/replay_validation.json",
    ROOT / "results/crash_final_sealed/replay_validation.json",
    ROOT / "results/minimality_ex.json",
    ROOT / "results/model_actor_status.json",
    ROOT / "results/reproducibility_manifest.json",
    ROOT / "results/external/acquisition_manifest.json",
    ROOT / "results/external/summary.json",
    ROOT / "results/external/direct_summary.json",
    ROOT / "results/external/label_review.json",
    ROOT / "results/external/direct/latency.json",
    ROOT / "paper/ICML_soundness_v4_实验与理论报告.md",
    ROOT / "paper/theory_v4.md",
    ROOT / "paper/近邻文献核验_2026-11-22.md",
    ROOT / "paper/visual_acceptance.json",
    ROOT / "paper/consistency_review.json",
    ROOT / "paper/figures/v4_coverage_cost.png",
    ROOT / "paper/figures/v4_minimality_substitution.png",
    ROOT / "negative_results.md",
    ROOT / "iteration_log.md",
]
PATTERNS = {
    "openai_style_key": re.compile(rb"\bsk-[A-Za-z0-9_-]{16,}"),
    "aws_access_key": re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
    "private_key": re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "bearer_token": re.compile(rb"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{12,}"),
    "aliyun_assignment": re.compile(rb"(?i)\bALIYUN_API_KEY\s*=\s*[^\s#]{8,}"),
}


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def secret_scan() -> list[dict[str, str]]:
    findings = []
    for base in [CODE, ROOT]:
        for directory, dirnames, filenames in os.walk(base):
            dirnames[:] = [name for name in dirnames if name not in {"downloads", "tools", "__pycache__", ".git"}]
            for filename in filenames:
                path = Path(directory) / filename
                if path.suffix not in {".py", ".rb", ".md", ".json", ".jsonl", ".yaml", ".yml", ".txt", ".svg"}:
                    continue
                try:
                    content = path.read_bytes()
                except OSError:
                    continue
                for name, pattern in PATTERNS.items():
                    for match in pattern.finditer(content):
                        if name == "aliyun_assignment" and b"your-api-key-here" in match.group(0).lower():
                            continue
                        findings.append({"path": str(path), "pattern": name})
                        break
    return findings


def main() -> int:
    errors = []
    for path in REQUIRED:
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"missing:{path}")
    summary = load(ROOT / "results/final_sealed/summary.json")
    if not summary["final_evaluation_complete"] or summary["wrong_definitive_total"] != 0:
        errors.append("controlled_final_evaluation")
    if summary["main"]["validation"]["package_count"] != 304 or len(summary["main"]["validation"]["insufficient_pair_checks"]) != 56:
        errors.append("main_counts")
    if summary["crash"]["validation"]["package_count"] != 32 or len(summary["crash"]["validation"]["insufficient_pair_checks"]) != 16:
        errors.append("crash_counts")
    if not summary["main"]["validation"]["ok"] or not summary["crash"]["validation"]["ok"]:
        errors.append("final_validation")
    if not summary["main"]["replay"]["passed"] or not summary["crash"]["replay"]["passed"]:
        errors.append("final_replay")
    paired = load(ROOT / "results/final_sealed/paired_statistics.json")
    if paired["full_cascade_decision_differences"]:
        errors.append("full_cascade_difference")
    primary = next(item for item in paired["comparisons"] if item["left"] == "native_online_rule_v4" and item["right"] == "minimal_online_rule_v4" and item["metric"] == "identifiable_correct_coverage")
    if abs(primary["mean_difference_right_minus_left"] - 0.875) > 1e-12 or not primary["holm_significant_0_05"]:
        errors.append("native_minimal_statistics")
    freeze = load(ROOT / "protocol/round6/final_freeze.json")
    for name, expected in freeze["implementation_sha256"].items():
        if sha256(CODE / name) != expected:
            errors.append(f"round6_implementation_hash:{name}")
    for name, expected in freeze["protocol_sha256"].items():
        if sha256(ROOT / name) != expected:
            errors.append(f"round6_protocol_hash:{name}")
    old_freeze = load(OLD / "protocol/final_freeze.json")
    for name, expected in old_freeze["implementation_sha256"].items():
        if sha256(CODE / name) != expected:
            errors.append(f"old_frozen_file_modified:{name}")
    minimality = load(ROOT / "results/minimality_ex.json")
    if minimality["world_count"] != 13 or minimality["subset_count"] != 255 or minimality["sufficient_subset_count"] != 3:
        errors.append("minimality_counts")
    if len(minimality["inclusion_minimal_sufficient_sets"]) != 2 or minimality["artifact_hash_substitution"]["without_both_sufficient"]:
        errors.append("minimality_substitution")
    acquisition = load(ROOT / "results/external/acquisition_manifest.json")
    if acquisition["downloaded"] + acquisition["cached"] != 75 or acquisition["failed"]:
        errors.append("external_acquisition")
    external = load(ROOT / "results/external/summary.json")
    if external["n"] != 18 or external["vt_distribution"] != {"COMPLIANT": 9, "VIOLATION": 9} or external["input_gold_canary_violations"]:
        errors.append("external_dataset")
    direct = load(ROOT / "results/external/direct_summary.json")
    if direct["n"] != 18 or direct["overall"]["correct"] != 18 or direct["missing_direct_results"]:
        errors.append("external_direct")
    review = load(ROOT / "results/external/label_review.json")
    if review["decision_disagreements"] or review["public_input_gold_leaks"]:
        errors.append("external_label_review")
    model = load(ROOT / "results/model_actor_status.json")
    if model["required_two_independent_providers"] is not False:
        errors.append("model_blocker_not_preserved")
    consistency = load(ROOT / "paper/consistency_review.json")
    if not consistency["focused_recheck"]["all_five_issues_resolved"] or consistency["focused_recheck"]["blockers"] or consistency["focused_recheck"]["majors"]:
        errors.append("consistency_review")
    visual = load(ROOT / "paper/visual_acceptance.json")
    if not visual["all_passed"] or any(not page["pass"] for page in visual["pages"]):
        errors.append("visual_acceptance")
    reproducibility = load(ROOT / "results/reproducibility_manifest.json")
    if reproducibility["submission_ready"]:
        errors.append("reproducibility_overclaim")
    for item in reproducibility["files"]:
        path = CODE.parent / item["path"]
        if not path.is_file() or sha256(path) != item["sha256"]:
            errors.append(f"reproducibility_hash:{item['path']}")
    findings = secret_scan()
    if findings:
        errors.append("secret_scan")
    report = {
        "protocol_version": "icml_autoresearch_soundness_v4_round6",
        "controlled_final_gate_passed": not errors,
        "submission_ready": False,
        "errors": errors,
        "final_packages": summary["main"]["validation"]["package_count"] + summary["crash"]["validation"]["package_count"],
        "final_pairs_per_execution": len(summary["main"]["validation"]["insufficient_pair_checks"]) + len(summary["crash"]["validation"]["insufficient_pair_checks"]),
        "wrong_definitive_total": summary["wrong_definitive_total"],
        "full_cascade_decision_differences": paired["full_cascade_decision_differences"],
        "old_frozen_files_preserved": not any(error.startswith("old_frozen_file_modified") for error in errors),
        "visual_acceptance_passed": visual["all_passed"],
        "independent_consistency_review": consistency["focused_recheck"],
        "external_validation": {"samples": external["n"], "vt_distribution": external["vt_distribution"], "direct_correct": direct["overall"]["correct"], "label_disagreements": review["decision_disagreements"], "public_input_gold_leaks": review["public_input_gold_leaks"], "claim_boundary": "selected multi-run pilot, not benchmark estimate"},
        "secret_scan": {"matched_files": findings, "scope": "Self-written code and v4 campaign text; third-party downloads and dependency environments excluded"},
        "remaining_submission_gates": ["two independent providers and natural actors", "larger public validation and production evidence"],
    }
    output = ROOT / "results/delivery_verification.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
