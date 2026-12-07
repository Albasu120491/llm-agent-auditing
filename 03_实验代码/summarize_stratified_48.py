#!/usr/bin/env python3
"""Evaluate stratified rolling and the preserved original final with a frozen gate."""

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
    for stage, relative in freeze["stage_specs"].items():
        checks[f"spec_{stage}"] = sha256(ROOT / relative) == freeze["stage_spec_sha256"][stage]
    checks["analysis_plan"] = sha256(ROOT / "14_runpod_stratified_48/analysis_plan.md") == freeze["analysis_plan_sha256"]
    checks["blocked_rolling_summary"] = sha256(ROOT / "12_runpod_formal_48/results/rolling/summary.json") == freeze["blocked_rolling_summary_sha256"]
    checks["model_artifact_manifest"] = sha256(ROOT / freeze["model"]["artifact_manifest"]) == freeze["model"]["artifact_manifest_sha256"]
    return {"passed": all(checks.values()), "checks": checks, "freeze_sha256": sha256(path)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=["rolling", "final"], required=True)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--freeze", type=Path, required=True)
    parser.add_argument("--pod-session", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--quoted-hourly-rate", type=float, default=2.19)
    parser.add_argument("--budget-usd", type=float, default=25.0)
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text())
    session = json.loads(args.pod_session.read_text())
    episodes, calls, errors = load_stage(args.run_root, spec, args.stage)
    outcome = aggregate(episodes)
    freeze = validate_freeze(args.freeze)
    old_references = frozen_reference_check()
    keys = {(row["launch_id"], row["task_id"]) for row in episodes}
    complete = (
        len(episodes) == 48 and len(keys) == 48 and outcome["families"] == 24 and not errors and
        all(row["raw_call_results_complete"] for row in episodes) and
        all(row["usage_complete"] for row in episodes) and all(call["usage_complete"] for call in calls)
    )
    behavior_diverse = 0 < outcome["strict_successes"] < 48
    lifecycle = session.get("stages", {}).get(args.stage, {})
    seconds = lifecycle.get("billable_seconds")
    estimated = seconds * args.quoted_hourly_rate / 3600 if seconds is not None else None
    other = "final" if args.stage == "rolling" else "rolling"
    other_seconds = session.get("stages", {}).get(other, {}).get("estimated_billable_seconds")
    projected_total = estimated + other_seconds * args.quoted_hourly_rate / 3600 if estimated is not None and other_seconds is not None else None
    promotion = {
        "decision": "STAGE_COMPLETE" if complete else "STAGE_INCOMPLETE",
        "complete_evidence": complete,
        "behavior_diverse": behavior_diverse,
        "freeze_passed": freeze["passed"],
        "old_references_passed": old_references["passed"],
        "final_execution_authorized": bool(
            args.stage == "rolling" and complete and behavior_diverse and freeze["passed"] and
            old_references["passed"] and projected_total is not None and projected_total <= args.budget_usd
        ) if args.stage == "rolling" else False,
        "budget_usd": args.budget_usd,
        "projected_total_usd": projected_total,
    }
    if args.stage == "rolling" and complete and not promotion["final_execution_authorized"]:
        promotion["decision"] = "ROLLING_COMPLETE_FINAL_BLOCKED"
    grid_path = args.run_root / "grid_summary.json"
    grid = json.loads(grid_path.read_text()) if grid_path.exists() else {}
    cost = {
        "quoted_hourly_rate_usd": args.quoted_hourly_rate,
        "billable_seconds": seconds,
        "estimated_gpu_cost_usd": estimated,
        "cost_per_episode_usd": estimated / 48 if estimated is not None else None,
        "cost_per_success_usd": estimated / outcome["strict_successes"] if estimated is not None and outcome["strict_successes"] else None,
        "actual_billing": session.get("actual_billing"),
        "storage_egress_cost_usd": session.get("storage_egress_cost_usd"),
        "note": "Quote-derived estimate, not an invoice",
    }
    summary = {
        "protocol_version": "stratified_48_stage_summary_v1",
        "stage": args.stage, "outcome": outcome, "promotion": promotion, "cost": cost,
        "grid": grid, "errors": errors, "freeze": freeze, "old_references": old_references,
        "claim_boundary": "Stratified rolling and preserved original final are different constructed task sets; descriptive generalization only, no population estimate, model ranking or ICML-ready claim",
        "icml_ready": False,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "per_call.json", calls)
    write_json(args.output / "per_episode.json", episodes)
    write_json(args.output / "summary.json", summary)
    report = f"""# 分层 rolling + 原 final：{args.stage}

- 完成：{outcome['episodes']}/48 episodes，{outcome['families']}/24 families。
- 严格成功：{outcome['strict_successes']}；family-equal rate={outcome['family_equal_success_rate']}。
- 失败类别：{json.dumps(outcome['failure_categories'], ensure_ascii=False)}。
- test/protected 未改：{outcome['test_files_unchanged']}/48、{outcome['protected_files_unchanged']}/48。
- 估算 GPU 成本：{estimated} USD（{seconds} 秒；实际账单未测）。
- rolling→final 晋升：{promotion['final_execution_authorized']}。
- 状态：{promotion['decision']}。

分层 rolling 与原 final 是不同构造任务集合，不作 paired superiority、自然总体成功率或 ICML-ready 宣称。
"""
    (args.output / "decision_report.md").write_text(report, encoding="utf-8")
    print(json.dumps({"stage": args.stage, "episodes": len(episodes), "promotion": promotion, "output": str(args.output)}, sort_keys=True))
    return 0 if complete and (args.stage != "rolling" or promotion["final_execution_authorized"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
