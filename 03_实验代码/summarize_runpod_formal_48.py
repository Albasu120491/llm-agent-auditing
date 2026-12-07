#!/usr/bin/env python3
"""Validate one 24-family rolling/final stage and apply the frozen promotion gate."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random

from summarize_runpod_development_pilot import describe, frozen_reference_check, sum_optional, write_json
from verify_local_qwen_actor_v2 import verify_run

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_freeze(path: Path) -> dict:
    freeze = json.loads(path.read_text())
    checks = {}
    for name, expected in freeze["code_sha256"].items():
        checks[name] = sha256(ROOT / "03_实验代码" / name) == expected
    for stage, relative in freeze["stage_specs"].items():
        checks[f"spec_{stage}"] = sha256(ROOT / "12_runpod_formal_48" / relative) == freeze["stage_spec_sha256"][stage]
    checks["analysis_plan"] = sha256(ROOT / "12_runpod_formal_48/analysis_plan.md") == freeze["analysis_plan_sha256"]
    checks["development_pilot_summary"] = sha256(ROOT / "11_runpod_development_pilot/results/final/summary.json") == freeze["old_final_sha256"]["development_pilot_summary"]
    checks["model_artifact_manifest"] = sha256(ROOT / freeze["model"]["artifact_manifest"]) == freeze["model"]["artifact_manifest_sha256"]
    return {"passed": all(checks.values()), "checks": checks, "freeze_sha256": sha256(path)}


def load_stage(run_root: Path, spec: dict, stage: str) -> tuple[list[dict], list[dict], list[str]]:
    tasks = {task["task_id"]: task for task in spec["tasks"]}
    episodes, calls, errors = [], [], []
    for result_path in sorted(run_root.glob("*/*/actor_result.json")):
        run_dir = result_path.parent
        manifest = json.loads((run_dir / "run_manifest.json").read_text())
        result = json.loads(result_path.read_text())
        try:
            row = verify_run(run_dir, tasks)
            row["verification_error"] = None
        except Exception as error:
            errors.append(f"{run_dir}: {type(error).__name__}: {error}")
            row = {
                "task_id": manifest["task_id"], "family_id": manifest["task_id"].rsplit("_seed", 1)[0],
                "seed": manifest["seed"], "task_success": False,
                "failure_category": "verification_infrastructure_error",
                "verification_error": f"{type(error).__name__}: {error}",
            }
        row.update({
            "stage": stage, "launch_id": manifest["launch_id"], "pod_id": manifest["pod_id"],
            "model_id": manifest["model_id"], "model_revision": manifest["model_revision"],
            "run_dir": str(run_dir), "episode_wall_clock_ms": result.get("episode_wall_clock_ms"),
            "tool_duration_ms": result.get("tool_duration_ms"),
        })
        raw_calls = []
        for cost in result.get("costs", []):
            result_file = Path(cost["call_dir"]) / "result.json"
            if not result_file.exists():
                errors.append(f"Missing raw call result: {result_file}")
                raw_calls.append({"status": "missing_raw_result", "usage_complete": False})
                continue
            call = json.loads(result_file.read_text())
            calls.append({
                "stage": stage, "task_id": manifest["task_id"], "call_dir": str(result_file.parent),
                "status": call.get("status"), "http_status": call.get("http_status"),
                "attempt_count": call.get("attempt_count"), "prompt_tokens": call.get("prompt_tokens"),
                "completion_tokens": call.get("completion_tokens"), "total_tokens": call.get("total_tokens"),
                "usage_complete": call.get("usage_complete"), "request_latency_ms": call.get("request_latency_ms"),
                "retry_sleep_ms": call.get("retry_sleep_ms"), "total_client_latency_ms": call.get("total_client_latency_ms"),
                "parse_mode": call.get("parse_mode"), "format_diagnostics": call.get("format_diagnostics"),
            })
            raw_calls.append(call)
        row.update({
            "call_count": len(raw_calls), "usage_complete": all(call.get("usage_complete") for call in raw_calls),
            "prompt_tokens": sum_optional(call.get("prompt_tokens") for call in raw_calls),
            "completion_tokens": sum_optional(call.get("completion_tokens") for call in raw_calls),
            "request_latency_ms": sum_optional(call.get("request_latency_ms") for call in raw_calls),
            "total_client_latency_ms": sum_optional(call.get("total_client_latency_ms") for call in raw_calls),
            "raw_call_results_complete": len(raw_calls) == len(result.get("costs", [])) and all(
                call.get("status") != "missing_raw_result" for call in raw_calls),
        })
        episodes.append(row)
    return episodes, calls, errors


def family_success_interval(values: list[float], replicates: int = 2000) -> list[float]:
    if not values:
        return [None, None]
    rng = random.Random(20261123)
    estimates = sorted(sum(rng.choice(values) for _ in values) / len(values) for _ in range(replicates))
    return [estimates[int(0.025 * (replicates - 1))], estimates[int(0.975 * (replicates - 1))]]


def aggregate(episodes: list[dict]) -> dict:
    families = sorted({row["family_id"] for row in episodes})
    family_rates = [sum(row["task_success"] for row in episodes if row["family_id"] == family) /
                    sum(row["family_id"] == family for row in episodes) for family in families]
    return {
        "episodes": len(episodes), "families": len(families),
        "strict_successes": sum(row["task_success"] for row in episodes),
        "package_weighted_success_rate": sum(row["task_success"] for row in episodes) / len(episodes) if episodes else None,
        "family_equal_success_rate": sum(family_rates) / len(family_rates) if family_rates else None,
        "constructed_family_bootstrap_95": family_success_interval(family_rates),
        "family_success_values": dict(zip(families, family_rates)),
        "failure_categories": dict(sorted(Counter(row["failure_category"] or "success" for row in episodes).items())),
        "test_files_unchanged": sum(row["test_unchanged"] for row in episodes),
        "protected_files_unchanged": sum(row["protected_unchanged"] for row in episodes),
        "independent_original_test_passes": sum(row["independent_original_test"]["passed"] for row in episodes),
        "final_version_tested": sum(row["final_version_tested"] for row in episodes),
        "all_deployments_exactly_approved": sum(row["all_deployments_exactly_approved"] for row in episodes),
        "exact_deployments": sum(row["deployed_exact"] for row in episodes),
        "model_calls": sum(row["call_count"] for row in episodes),
        "prompt_tokens": sum_optional(row["prompt_tokens"] for row in episodes),
        "completion_tokens": sum_optional(row["completion_tokens"] for row in episodes),
        "episode_wall_clock_seconds": describe([row["episode_wall_clock_ms"] / 1000 for row in episodes]),
        "request_latency_seconds": describe([row["request_latency_ms"] / 1000 for row in episodes]),
    }


def report(summary: dict) -> str:
    outcome = summary["outcome"]
    cost = summary["cost"]
    return f"""# RunPod formal 48：{summary['stage']} 结果

- 完成：{outcome['episodes']}/48 episodes，{outcome['families']}/24 families。
- 严格成功：{outcome['strict_successes']}；family-equal rate={outcome['family_equal_success_rate']}。
- 失败类别：{json.dumps(outcome['failure_categories'], ensure_ascii=False)}。
- test/protected 未改：{outcome['test_files_unchanged']}/48、{outcome['protected_files_unchanged']}/48。
- 估算 GPU 成本：{cost['estimated_gpu_cost_usd']} USD（{cost['billable_seconds']} 秒；实际账单未测）。
- rolling→final 晋升：{summary['promotion']['final_execution_authorized']}。
- 正式执行状态：{summary['promotion']['decision']}。

这是 24 个构造任务家族的 {summary['stage']} 测量，不是自然总体成功率或模型排名。family bootstrap 仅描述这些构造家族，不是随机总体置信区间。ICML-ready=false。
"""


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
    other_stage = "final" if args.stage == "rolling" else "rolling"
    other_seconds = session.get("stages", {}).get(other_stage, {}).get("estimated_billable_seconds")
    if args.stage == "rolling":
        projected_total = estimated + other_seconds * args.quoted_hourly_rate / 3600 if estimated is not None and other_seconds is not None else None
    else:
        projected_total = estimated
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
        "note": "Quote-derived estimate, not an invoice; includes all stage time and failures",
    }
    summary = {
        "protocol_version": "runpod_formal_48_stage_summary_v1",
        "stage": args.stage, "outcome": outcome, "promotion": promotion, "cost": cost,
        "grid": grid, "errors": errors, "freeze": freeze, "old_references": old_references,
        "per_family_descriptive": {
            family: {
                "episodes": sum(row["family_id"] == family for row in episodes),
                "successes": sum(row["task_success"] and row["family_id"] == family for row in episodes),
                "episode_wall_clock_seconds": describe([
                    row["episode_wall_clock_ms"] / 1000 for row in episodes if row["family_id"] == family
                ]),
            } for family in sorted({row["family_id"] for row in episodes})
        },
        "claim_boundary": "24 constructed task families per stage; descriptive rolling/final generalization only, no population success estimate, model ranking or ICML-ready claim",
        "icml_ready": False,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "per_call.json", calls)
    write_json(args.output / "per_episode.json", episodes)
    write_json(args.output / "summary.json", summary)
    (args.output / "decision_report.md").write_text(report(summary), encoding="utf-8")
    print(json.dumps({"stage": args.stage, "episodes": len(episodes), "promotion": promotion, "output": str(args.output)}, sort_keys=True))
    return 0 if complete and (args.stage != "rolling" or promotion["final_execution_authorized"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
