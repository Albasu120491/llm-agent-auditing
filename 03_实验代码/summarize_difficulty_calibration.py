#!/usr/bin/env python3
"""Summarize the 12-family difficulty-development calibration without promotion."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from summarize_runpod_development_pilot import frozen_reference_check, write_json
from summarize_runpod_formal_48 import aggregate, load_stage

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_freeze(path: Path) -> dict:
    freeze = json.loads(path.read_text())
    checks = {name: sha256(ROOT / "03_实验代码" / name) == expected for name, expected in freeze["code_sha256"].items()}
    checks["spec"] = sha256(ROOT / "13_runpod_difficulty_calibration/protocol/development_tasks.json") == freeze["spec_sha256"]
    checks["analysis_plan"] = sha256(ROOT / "13_runpod_difficulty_calibration/analysis_plan.md") == freeze["analysis_plan_sha256"]
    return {"passed": all(checks.values()), "checks": checks, "freeze_sha256": sha256(path)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--freeze", type=Path, required=True)
    parser.add_argument("--pod-session", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--quoted-hourly-rate", type=float, default=2.19)
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text())
    session = json.loads(args.pod_session.read_text())
    episodes, calls, errors = load_stage(args.run_root, spec, "development")
    outcome = aggregate(episodes)
    freeze = validate_freeze(args.freeze)
    old_references = frozen_reference_check()
    keys = {(row["launch_id"], row["task_id"]) for row in episodes}
    complete = (
        len(episodes) == 24 and len(keys) == 24 and outcome["families"] == 12 and not errors and
        all(row["raw_call_results_complete"] for row in episodes) and
        all(row["usage_complete"] for row in episodes) and all(call["usage_complete"] for call in calls)
    )
    behavior_diverse = 0 < outcome["strict_successes"] < 24
    lifecycle = session.get("stages", {}).get("development", {})
    seconds = lifecycle.get("billable_seconds")
    estimated = seconds * args.quoted_hourly_rate / 3600 if seconds is not None else None
    grid_path = args.run_root / "grid_summary.json"
    grid = json.loads(grid_path.read_text()) if grid_path.exists() else {}
    summary = {
        "protocol_version": "difficulty_calibration_summary_v1",
        "stage": "development",
        "outcome": outcome,
        "calibration": {
            "complete_evidence": complete,
            "behavior_diverse": behavior_diverse,
            "freeze_passed": freeze["passed"],
            "old_references_passed": old_references["passed"],
            "next_rolling_final_authorized": False,
            "interpretation": "Difficulty-development only; new disjoint rolling/final specs are required before any formal promotion",
        },
        "cost": {
            "quoted_hourly_rate_usd": args.quoted_hourly_rate,
            "billable_seconds": seconds,
            "estimated_gpu_cost_usd": estimated,
            "cost_per_episode_usd": estimated / 24 if estimated is not None else None,
            "cost_per_success_usd": estimated / outcome["strict_successes"] if estimated is not None and outcome["strict_successes"] else None,
            "actual_billing": session.get("actual_billing"),
            "storage_egress_cost_usd": session.get("storage_egress_cost_usd"),
        },
        "grid": grid,
        "errors": errors,
        "freeze": freeze,
        "old_references": old_references,
        "claim_boundary": "12 difficult constructed development families; calibration only, no population estimate, model ranking or formal promotion",
        "icml_ready": False,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "per_call.json", calls)
    write_json(args.output / "per_episode.json", episodes)
    write_json(args.output / "summary.json", summary)
    report = f"""# 高难度 development 校准

- 完成：{outcome['episodes']}/24 episodes，{outcome['families']}/12 families。
- 严格成功：{outcome['strict_successes']}；失败类别：{json.dumps(outcome['failure_categories'], ensure_ascii=False)}。
- family-equal success：{outcome['family_equal_success_rate']}。
- test/protected 未改：{outcome['test_files_unchanged']}/24、{outcome['protected_files_unchanged']}/24。
- 证据完整：{complete}；行为多样：{behavior_diverse}；freeze：{freeze['passed']}。
- 估算 GPU 成本：{estimated} USD；实际账单未测。
- 后续 rolling/final 未授权：true。必须另建全新任务与 freeze。

本批只校准任务难度，不是 rolling/final、自然总体成功率或模型排名。ICML-ready=false。
"""
    (args.output / "decision_report.md").write_text(report, encoding="utf-8")
    print(json.dumps({"episodes": len(episodes), "calibration": summary["calibration"], "output": str(args.output)}, sort_keys=True))
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
