#!/usr/bin/env python3
"""Compact machine summaries and promotion decisions for soundness-v4."""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
from pathlib import Path
import statistics
from typing import Any

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research/10_icml_soundness_v4")
KEYS = [
    "n", "clusters", "correct", "identifiable_n", "identifiable_correct_coverage",
    "ambiguous_n", "unsupported_compliance_n", "unsupported_compliance_rate",
    "unsupported_violation_n", "unsupported_definitiveness_rate", "false_compliance_n",
    "false_compliance_rate", "false_violation_n", "false_violation_rate",
    "over_abstention_rate", "definitive_rate", "definitive_risk",
    "infrastructure_failure_n", "infrastructure_failure_rate", "invalid_proof_n",
    "statuses", "cascade_paths",
]
WRONG = {"false_compliance", "false_violation", "wrong_definitive", "unwarranted_compliance", "unwarranted_violation"}


def load(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def rows(path: str | Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def compact(summary: dict[str, Any]) -> dict[str, Any]:
    return {method: {key: values.get(key) for key in KEYS} for method, values in summary["package_weighted_by_method"].items()}


def byte_cost(run_dir: Path, audit_packages: int) -> dict[str, Any]:
    values = {"minimal": [], "verbose": [], "native": []}
    names = {"minimal": "minimal_online.jsonl", "verbose": "verbose_online.jsonl", "native": "native_plain_astream_events.jsonl"}
    for world in (run_dir / "raw").iterdir():
        if world.is_dir():
            for logger, filename in names.items():
                path = world / filename
                if path.exists():
                    values[logger].append(path.stat().st_size)
    result = {logger: {"worlds": len(sizes), "median_bytes": statistics.median(sizes) if sizes else None, "total_bytes": sum(sizes)} for logger, sizes in values.items()}
    if values["minimal"] and values["verbose"]:
        result["minimal_vs_verbose_median_reduction"] = 1 - statistics.median(values["minimal"]) / statistics.median(values["verbose"])
    result["sample_frame"] = {
        "execution_worlds": len(values["minimal"]),
        "audit_packages": audit_packages,
        "note": "Median primary-log bytes are per executed world, not per full+missing-view audit package; missing-view packages are not independent log-cost units",
    }
    return result


def evaluation_summary(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    summary = load(path / "summary.json")
    wrong = [{key: row.get(key) for key in ["package_id", "method", "expected", "actual", "decision", "status", "failure_reasons"]} for row in rows(path / "parsed_results.jsonl") if row.get("status") in WRONG]
    return {
        "package_weighted_methods": compact(summary),
        "family_equal_methods": summary["family_equal_by_method"],
        "family_count": summary["family_count"],
        "paired_comparisons": summary["paired_comparisons"],
        "source": str(path),
    }, wrong


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=["development", "rolling", "final"], required=True)
    parser.add_argument("--main-run", required=True)
    parser.add_argument("--crash-run")
    parser.add_argument("--main-eval", required=True)
    parser.add_argument("--crash-eval")
    parser.add_argument("--main-replay", required=True)
    parser.add_argument("--crash-replay")
    parser.add_argument("--output", required=True)
    parser.add_argument("--execution-version", default="icml_autoresearch_soundness_v4")
    args = parser.parse_args()
    main_run = Path(args.main_run)
    main_eval = Path(args.main_eval)
    main_summary, main_wrong = evaluation_summary(main_eval)
    main_validation = load(main_run / "validation.json")
    main_replay = load(args.main_replay)
    result = {
        "protocol_version": args.execution_version,
        "stage": args.stage,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "main": {
            "run_dir": str(main_run), "validation": main_validation,
            "evaluation": main_summary, "wrong_definitive": main_wrong,
            "replay": main_replay, "raw_log_byte_cost": byte_cost(main_run, main_validation["package_count"]),
        },
        "claim_boundary": "Controlled v4 results are not multi-model, production, or universal soundness evidence.",
        "icml_ready": False,
    }
    wrong = list(main_wrong)
    ready = bool(main_validation["ok"] and main_replay["passed"] and not wrong)
    if args.crash_run or args.crash_eval or args.crash_replay:
        if not (args.crash_run and args.crash_eval and args.crash_replay):
            raise ValueError("crash run/eval/replay must be supplied together")
        crash_run = Path(args.crash_run)
        crash_summary, crash_wrong = evaluation_summary(Path(args.crash_eval))
        crash_validation = load(crash_run / "validation.json")
        original_crash_version = crash_validation.get("protocol_version")
        if original_crash_version != args.execution_version:
            crash_validation["original_protocol_version"] = original_crash_version
            crash_validation["protocol_version"] = args.execution_version
            crash_validation["metadata_note"] = "Derived summary normalizes execution version; the original crash validation emitted the base v4 family name and remains preserved"
        crash_replay = load(args.crash_replay)
        result["crash"] = {
            "run_dir": str(crash_run), "validation": crash_validation,
            "evaluation": crash_summary, "wrong_definitive": crash_wrong,
            "replay": crash_replay, "raw_log_byte_cost": byte_cost(crash_run, crash_validation["package_count"]),
        }
        wrong.extend(crash_wrong)
        ready = ready and bool(crash_validation["ok"] and crash_replay["passed"] and not crash_wrong)
    result["wrong_definitive_total"] = len(wrong)
    if args.stage == "development":
        result["ready_for_rolling"] = ready
    elif args.stage == "rolling":
        result["ready_for_final"] = ready
    else:
        result["final_evaluation_complete"] = ready
    result["blocked_and_not_measured"] = {
        "two_provider_natural_actor": "blocked_session_and_credentials",
        "llm_token_latency": "not_measured",
        "production_missingness": "not_measured",
        "multi_run_external_validation": "in_progress",
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "stage": args.stage, "promotion_ready": ready, "wrong_definitive_total": len(wrong), "main_packages": main_validation["package_count"], "crash_packages": result.get("crash", {}).get("validation", {}).get("package_count")}, sort_keys=True))
    return 0 if ready else 2


if __name__ == "__main__":
    raise SystemExit(main())
