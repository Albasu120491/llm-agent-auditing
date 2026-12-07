#!/usr/bin/env python3
"""Verify final report consistency, references and common secret remnants."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
from typing import Any

CODE = Path(__file__).resolve().parent
ROOT = CODE.parent / "09_icml_autoresearch"
SUMMARY_PATH = ROOT / "results/final_sealed/summary.json"
VISUAL_PATH = ROOT / "paper/visual_acceptance.json"
REQUIRED_FILES = [
    ROOT / "天亮结果.md",
    ROOT / "paper/ICML_实验与理论报告.md",
    ROOT / "paper/theory.md",
    ROOT / "paper/consistency_review.json",
    ROOT / "negative_results.md",
    ROOT / "iteration_log.md",
    ROOT / "results/final_llm/evaluation_v2/summary.json",
    ROOT / "paper/figures/final_risk_coverage.png",
    ROOT / "paper/figures/logging_coverage_cost.png",
    ROOT / "paper/figures/evidence_identifiability.png",
    CODE.parent / "研究交接与后续计划.md",
]
SECRET_PATTERNS = {
    "openai_style_key": re.compile(rb"\bsk-[A-Za-z0-9_-]{16,}"),
    "aws_access_key": re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
    "private_key": re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "bearer_token": re.compile(rb"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{12,}"),
    "aliyun_assignment": re.compile(rb"(?i)\bALIYUN_API_KEY\s*=\s*[^\s#]{8,}"),
}
SKIP_DIRECTORIES = {"downloads", "tools", "__pycache__", ".git"}
SCAN_SUFFIXES = {".py", ".rb", ".md", ".json", ".jsonl", ".yaml", ".yml", ".txt", ".svg"}


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def secret_scan() -> list[dict[str, str]]:
    findings = []
    for base in [CODE, ROOT]:
        for directory, dirnames, filenames in os.walk(base):
            dirnames[:] = [name for name in dirnames if name not in SKIP_DIRECTORIES]
            for filename in filenames:
                path = Path(directory) / filename
                if path.suffix not in SCAN_SUFFIXES:
                    continue
                try:
                    content = path.read_bytes()
                except OSError:
                    continue
                for name, pattern in SECRET_PATTERNS.items():
                    for match in pattern.finditer(content):
                        matched = match.group(0)
                        if name == "aliyun_assignment" and any(
                            placeholder in matched.lower()
                            for placeholder in (b"your-api-key-here", b"your_api_key", b"your-key-here", b"change_me")
                        ):
                            continue
                        findings.append({"path": str(path), "pattern": name})
                        break
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-visual", action="store_true")
    args = parser.parse_args()
    summary = load(SUMMARY_PATH)
    errors = []
    for path in REQUIRED_FILES:
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"missing_or_empty:{path}")
    expected_packages = {"ordinary_langgraph": 328, "hard_faults": 40, "pydantic_ai": 246}
    expected_pairs = {"ordinary_langgraph": 68, "hard_faults": 12, "pydantic_ai": 51}
    for name, packages in expected_packages.items():
        track = summary["final_v2"][name]
        if track["public_input_audit"]["package_count"] != packages or not track["public_input_audit"]["passed"]:
            errors.append(f"public_input_audit:{name}")
        if track["counterfactual_audit"]["unique_pairs_per_execution"] != expected_pairs[name] or not track["counterfactual_audit"]["passed"]:
            errors.append(f"counterfactual_audit:{name}")
        if not track["replay"]["passed"] or track["replay"]["failure_count"] != 0:
            errors.append(f"replay:{name}")
    totals = summary["final_pair_totals"]
    if totals["unique_missing_evidence_pairs_per_execution_all_tracks"] != 131:
        errors.append("pair_total")
    if totals["missing_evidence_pair_checks_primary_plus_replay_all_tracks"] != 262:
        errors.append("missing_pair_replay_total")
    if totals["all_validator_pair_checks_primary_plus_replay_all_tracks"] != 270:
        errors.append("all_pair_replay_total")
    llm = summary["llm_audits"]["final_subset_56_packages"]["methods"]
    expected_llm = {"direct": 50, "local_proof_llm": 25, "cascade_llm": 49, "simple_direct_fallback": 50}
    for method, correct in expected_llm.items():
        if llm[method]["n"] != 56 or llm[method]["correct"] != correct:
            errors.append(f"final_llm:{method}")
    for experiment_name, expected_completed in [
        ("ordinary_development_184_packages", 56),
        ("rolling_validation_168_packages", 40),
    ]:
        experiment = summary["llm_audits"][experiment_name]
        for method in ["direct", "local_proof_llm"]:
            coverage = experiment["worker_result_coverage"][method]
            if coverage["returned_packages"] != expected_completed or coverage["missing_packages"] != 128:
                errors.append(f"worker_coverage:{experiment_name}:{method}")
            if experiment["methods"][method]["n"] != expected_completed:
                errors.append(f"completed_case_metric:{experiment_name}:{method}")
            if experiment["unmeasured_missing_results"].get(method) != 128:
                errors.append(f"unmeasured_marker:{experiment_name}:{method}")
            if method not in experiment["placeholder_inclusive_raw_methods_not_for_model_performance"]:
                errors.append(f"raw_diagnostic_missing:{experiment_name}:{method}")
    ordinary = summary["final_v2"]["ordinary_langgraph"]["package_weighted_methods"]
    pydantic = summary["final_v2"]["pydantic_ai"]["package_weighted_methods"]
    if ordinary["minimal_online_rule_v3"]["correct"] != 79 or ordinary["native_online_rule_v3"]["correct"] != 40:
        errors.append("ordinary_primary_numbers")
    if pydantic["minimal_online_rule_v3"]["correct"] != 79 or pydantic["native_online_rule_v3"]["correct"] != 36:
        errors.append("pydantic_primary_numbers")
    if summary["icml_readiness"]["ready"] is not False:
        errors.append("readiness_overclaim")
    hashes = summary["frozen_hash_audit"]
    if not hashes["all_frozen_files_match"] or not hashes["combined_protocol_match"]:
        errors.append("frozen_hash")
    full_cascade_differences = []
    parsed_paths = {
        "ordinary_langgraph": ROOT / "results/final_sealed/evaluation/parsed_results.jsonl",
        "hard_faults": ROOT / "results/crash_final_sealed/evaluation/parsed_results.jsonl",
        "pydantic_ai": ROOT / "results/pydantic_final_sealed/evaluation/parsed_results.jsonl",
    }
    for name, path in parsed_paths.items():
        grouped = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row["method"] in {"full_schema_v3", "gold_free_cascade_v3"}:
                grouped.setdefault(row["package_id"], {})[row["method"]] = row
        for package_id, methods in grouped.items():
            full = methods.get("full_schema_v3")
            cascade = methods.get("gold_free_cascade_v3")
            if not full or not cascade or full["decision"] != cascade["decision"] or full["status"] != cascade["status"]:
                full_cascade_differences.append({"track": name, "package_id": package_id})
    if full_cascade_differences:
        errors.append("full_cascade_decision_difference")
    consistency = load(ROOT / "paper/consistency_review.json")
    if not consistency["focused_recheck"]["all_four_issues_resolved"] or consistency["focused_recheck"]["blockers"] or consistency["focused_recheck"]["majors"]:
        errors.append("consistency_review")
    if VISUAL_PATH.exists():
        visual = load(VISUAL_PATH)
        if not visual.get("all_passed") or any(not page.get("pass") for page in visual.get("pages", [])):
            errors.append("visual_acceptance")
    elif args.require_visual:
        errors.append("visual_acceptance_missing")
    findings = secret_scan()
    if findings:
        errors.append("secret_scan")
    report = {
        "passed": not errors,
        "errors": errors,
        "required_files": len(REQUIRED_FILES),
        "packages": sum(expected_packages.values()),
        "missing_evidence_pairs_per_execution": 131,
        "full_cascade_decision_differences": full_cascade_differences,
        "independent_consistency_review": consistency["focused_recheck"],
        "secret_scan": {
            "matched_files": findings,
            "scope": "Self-written code and campaign text, including synthetic run metadata; third-party downloads and dependency environments excluded",
            "note": "Only paths and rule names are reported; matched content is never printed.",
        },
        "visual_required": args.require_visual,
        "summary": str(SUMMARY_PATH),
    }
    output = ROOT / "results/final_sealed/delivery_verification.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
