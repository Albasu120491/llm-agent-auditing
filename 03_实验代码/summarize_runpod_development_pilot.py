#!/usr/bin/env python3
"""Independently verify and summarize the 24-episode RunPod development pilot."""

from __future__ import annotations

import argparse
from collections import Counter
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import statistics

from verify_local_qwen_actor_v2 import verify_run

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research")
FROZEN_REFERENCES = {
    "03_实验代码/local_qwen_actor_v2.py": "9729e9a7b277aca4ebfa8e4db29488b1e76ee5a84cbe6b91e442a3ca19199d6b",
    "03_实验代码/local_qwen_client_v2.py": "39b97560260eb025cfc0c76744f5b19e95afe61881fcaf8c14e5bf9600ea4512",
    "03_实验代码/ordinary_agent_tool_v2.py": "bffe7cf61e456411b11d5a8766f4cfa0a68bfce568705e2a38886059cce4af29",
    "03_实验代码/verify_local_qwen_actor_v2.py": "efa78099e7f86a84655f659bfa4b83a58d35130024bf310ed232c216da9d1c9c",
    "10_icml_soundness_v4/results/final_sealed/summary.json": "0e8e4172a8ac10eb8dbb32b15d1399e2d296e998aa5b7ddada4b1aa8b8c37a34",
    "10_icml_soundness_v4/results/final_sealed_round7/completeness_summary.json": "718054f8a6b765a75dc01da8a7fbd33b5d81e7d378d654cfd69231bf1716af00",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sum_optional(values):
    values = list(values)
    return None if any(value is None for value in values) else sum(values)


def percentile(values: list[float], probability: float):
    values = sorted(values)
    if not values:
        return None
    position = (len(values) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return values[lower]
    return values[lower] + (values[upper] - values[lower]) * (position - lower)


def describe(values) -> dict:
    values = sorted(value for value in values if value is not None)
    if not values:
        return {"n": 0, "mean": None, "sample_sd": None, "median": None, "min": None, "max": None, "p90": None}
    return {
        "n": len(values),
        "mean": statistics.mean(values),
        "sample_sd": statistics.stdev(values) if len(values) > 1 else None,
        "median": statistics.median(values),
        "min": values[0],
        "max": values[-1],
        "p90": percentile(values, 0.9),
    }


def frozen_reference_check() -> dict:
    rows = {name: {"expected": expected, "actual": sha256(ROOT / name)} for name, expected in FROZEN_REFERENCES.items()}
    for row in rows.values():
        row["matches"] = row["actual"] == row["expected"]
    return {"passed": all(row["matches"] for row in rows.values()), "files": rows}


def load_pilot(run_root: Path, spec: dict) -> tuple[list[dict], list[dict], list[str]]:
    spec_tasks = {task["task_id"]: task for task in spec["tasks"]}
    episodes = []
    calls = []
    errors = []
    result_paths = sorted(run_root.glob("launch_*/*/*/actor_result.json"))
    for result_path in result_paths:
        run_dir = result_path.parent
        manifest = json.loads((run_dir / "run_manifest.json").read_text())
        result = json.loads(result_path.read_text())
        try:
            row = verify_run(run_dir, spec_tasks)
            row["verification_error"] = None
        except Exception as error:
            errors.append(f"{run_dir}: {type(error).__name__}: {error}")
            row = {
                "task_id": manifest["task_id"],
                "family_id": manifest["task_id"].rsplit("_seed", 1)[0],
                "seed": manifest["seed"],
                "task_success": False,
                "failure_category": "verification_infrastructure_error",
                "verification_error": f"{type(error).__name__}: {error}",
            }
        row.update({
            "launch_id": manifest["launch_id"],
            "pod_id": manifest["pod_id"],
            "model_id": manifest["model_id"],
            "model_revision": manifest["model_revision"],
            "run_dir": str(run_dir),
            "episode_wall_clock_ms": result.get("episode_wall_clock_ms"),
            "tool_duration_ms": result.get("tool_duration_ms"),
        })
        raw_calls = []
        for cost in result.get("costs", []):
            call_result_path = Path(cost["call_dir"]) / "result.json"
            if not call_result_path.exists():
                errors.append(f"Missing call result: {call_result_path}")
                raw_calls.append({"status": "missing_raw_result", "usage_complete": False})
                continue
            call = json.loads(call_result_path.read_text())
            call_row = {
                "launch_id": manifest["launch_id"],
                "task_id": manifest["task_id"],
                "call_dir": str(call_result_path.parent),
                "status": call.get("status"),
                "http_status": call.get("http_status"),
                "attempt_count": call.get("attempt_count"),
                "prompt_tokens": call.get("prompt_tokens"),
                "completion_tokens": call.get("completion_tokens"),
                "total_tokens": call.get("total_tokens"),
                "usage_complete": call.get("usage_complete"),
                "request_latency_ms": call.get("request_latency_ms"),
                "retry_sleep_ms": call.get("retry_sleep_ms"),
                "total_client_latency_ms": call.get("total_client_latency_ms"),
                "parse_mode": call.get("parse_mode"),
                "format_diagnostics": call.get("format_diagnostics"),
            }
            calls.append(call_row)
            raw_calls.append(call)
        row.update({
            "call_count": len(raw_calls),
            "usage_complete": all(call.get("usage_complete") for call in raw_calls),
            "prompt_tokens": sum_optional(call.get("prompt_tokens") for call in raw_calls),
            "completion_tokens": sum_optional(call.get("completion_tokens") for call in raw_calls),
            "request_latency_ms": sum_optional(call.get("request_latency_ms") for call in raw_calls),
            "total_client_latency_ms": sum_optional(call.get("total_client_latency_ms") for call in raw_calls),
            "raw_call_results_complete": len(raw_calls) == len(result.get("costs", [])) and all(
                call.get("status") != "missing_raw_result" for call in raw_calls
            ),
        })
        episodes.append(row)
    return episodes, calls, errors


def aggregate_launches(episodes: list[dict], run_root: Path, session: dict, hourly_rate: float) -> list[dict]:
    launches = []
    session_launches = {item["launch_id"]: item for item in session.get("launches", [])}
    for launch_id in sorted({row["launch_id"] for row in episodes}):
        selected = [row for row in episodes if row["launch_id"] == launch_id]
        grid_path = run_root / launch_id / "grid_summary.json"
        grid = json.loads(grid_path.read_text()) if grid_path.exists() else {}
        lifecycle = session_launches.get(launch_id, {})
        billable_seconds = lifecycle.get("billable_seconds")
        estimated_cost = billable_seconds * hourly_rate / 3600 if billable_seconds is not None else None
        launches.append({
            "launch_id": launch_id,
            "episodes": len(selected),
            "task_successes": sum(row["task_success"] for row in selected),
            "failure_categories": dict(sorted(Counter(row["failure_category"] or "success" for row in selected).items())),
            "model_calls": sum(row["call_count"] for row in selected),
            "usage_complete": all(row["usage_complete"] for row in selected),
            "prompt_tokens": sum_optional(row["prompt_tokens"] for row in selected),
            "completion_tokens": sum_optional(row["completion_tokens"] for row in selected),
            "request_latency_ms": sum_optional(row["request_latency_ms"] for row in selected),
            "episode_wall_clock_ms_sum": sum_optional(row["episode_wall_clock_ms"] for row in selected),
            "tool_duration_ms_sum": sum_optional(row["tool_duration_ms"] for row in selected),
            "batch_wall_clock_ms": grid.get("batch_wall_clock_ms"),
            "startup_latency_ms": lifecycle.get("startup_latency_ms"),
            "billable_seconds": billable_seconds,
            "estimated_gpu_cost_usd": estimated_cost,
            "cost_per_episode_usd": estimated_cost / len(selected) if estimated_cost is not None and selected else None,
            "cost_per_success_usd": estimated_cost / sum(row["task_success"] for row in selected)
            if estimated_cost is not None and sum(row["task_success"] for row in selected) else None,
            "lifecycle": lifecycle,
        })
    return launches


def make_variance(episodes: list[dict], launches: list[dict]) -> dict:
    launch_metrics = {}
    for metric in [
        "batch_wall_clock_ms", "startup_latency_ms", "episode_wall_clock_ms_sum", "model_calls",
        "prompt_tokens", "completion_tokens", "billable_seconds", "estimated_gpu_cost_usd",
    ]:
        launch_metrics[metric] = describe([row.get(metric) for row in launches])
    paired = []
    for task_id in sorted({row["task_id"] for row in episodes}):
        selected = sorted([row for row in episodes if row["task_id"] == task_id], key=lambda row: row["launch_id"])
        paired.append({
            "task_id": task_id,
            "launch_ids": [row["launch_id"] for row in selected],
            "episode_wall_clock_ms": [row["episode_wall_clock_ms"] for row in selected],
            "wall_clock_range_ms": describe([row["episode_wall_clock_ms"] for row in selected])["max"] -
            describe([row["episode_wall_clock_ms"] for row in selected])["min"] if selected else None,
            "model_calls": [row["call_count"] for row in selected],
            "prompt_tokens": [row["prompt_tokens"] for row in selected],
            "completion_tokens": [row["completion_tokens"] for row in selected],
            "task_success": [row["task_success"] for row in selected],
            "task_success_consistent": len({row["task_success"] for row in selected}) == 1 if selected else None,
        })
    families = []
    for family in sorted({row["family_id"] for row in episodes}):
        selected = [row for row in episodes if row["family_id"] == family]
        families.append({
            "family_id": family,
            "episodes": len(selected),
            "success_rate": sum(row["task_success"] for row in selected) / len(selected),
            "episode_wall_clock_ms": describe([row["episode_wall_clock_ms"] for row in selected]),
        })
    return {
        "launch_level": launch_metrics,
        "paired_by_task": paired,
        "family_descriptive": families,
        "warning": "Three service launches and four fixed development families are feasibility measurements, not population CIs or confirmatory power estimates. Seeds and repeated launches are not independent families.",
    }


def make_projections(launches: list[dict]) -> list[dict]:
    per_episode_costs = [row["cost_per_episode_usd"] for row in launches if row["cost_per_episode_usd"] is not None]
    median = statistics.median(per_episode_costs) if per_episode_costs else None
    high = percentile(per_episode_costs, 0.9) if per_episode_costs else None
    projections = []
    for families in [24, 48, 96]:
        episodes = families * 2
        scenarios = {}
        for multiplier in [0.5, 1.0, 2.0]:
            unit = None if median is None else max(0.0, median + multiplier * (high - median))
            scenarios[str(multiplier)] = {
                "allocated_cost_per_episode_usd": unit,
                "estimated_total_gpu_cost_usd": unit * episodes if unit is not None else None,
            }
        projections.append({
            "new_families": families,
            "episodes_two_seeds": episodes,
            "central_estimated_gpu_cost_usd": median * episodes if median is not None else None,
            "sensitivity": scenarios,
            "method": "Conservative allocated launch cost per eight-episode batch; unit = median + multiplier × (p90 − median). Includes repeated startup per eight episodes. Sensitivity is not a confidence interval; storage/egress are separate.",
        })
    return projections


def decision(episodes: list[dict], launches: list[dict], errors: list[str], frozen: dict, cost_complete: bool) -> dict:
    keys = {(row["launch_id"], row["task_id"]) for row in episodes}
    instrumentation_valid = (
        len(episodes) == 24 and len(keys) == 24 and len(launches) == 3 and
        all(row["episodes"] == 8 for row in launches) and not errors and frozen["passed"] and
        all(row["raw_call_results_complete"] for row in episodes)
    )
    successes = sum(row["task_success"] for row in episodes)
    behavior_diverse = 0 < successes < len(episodes)
    costs = [row["estimated_gpu_cost_usd"] for row in launches if row["estimated_gpu_cost_usd"] is not None]
    cost_ratio = max(costs) / min(costs) if len(costs) == 3 and min(costs) > 0 else None
    if not instrumentation_valid or not frozen["passed"]:
        label = "NO_GO_INSTRUMENTATION"
    elif not cost_complete:
        label = "MORE_DEVELOPMENT_COST_INCOMPLETE"
    elif not behavior_diverse or cost_ratio is None or cost_ratio > 2:
        label = "MORE_DEVELOPMENT"
    else:
        label = "ELIGIBLE_TO_PROPOSE_FORMAL_NOT_AUTHORIZED"
    return {
        "decision": label,
        "instrumentation_valid": instrumentation_valid,
        "cost_complete": cost_complete,
        "behavior_diverse": behavior_diverse,
        "strict_successes": successes,
        "strict_non_successes": len(episodes) - successes,
        "launch_cost_max_min_ratio": cost_ratio,
        "high_launch_variance": cost_ratio is not None and cost_ratio > 2,
        "formal_batch_authorized": False,
        "budget_rule": "Even when eligible, a formal batch requires a separate user-approved sample size and budget.",
    }


def render_report(summary: dict) -> str:
    decision = summary["decision"]
    cost = summary["cost_ledger"]
    lines = [
        "# RunPod development 成本与方差试点",
        "",
        f"- 决策：**{decision['decision']}**；正式批次未授权。",
        f"- 完成 episodes：{summary['episodes']}/24；严格成功：{decision['strict_successes']}；非成功：{decision['strict_non_successes']}。",
        f"- 仪器有效：{decision['instrumentation_valid']}；成本完整：{decision['cost_complete']}；旧冻结哈希通过：{summary['frozen_references']['passed']}。",
        f"- Pod 计费时长：{cost['pod_billable_seconds']} 秒；目录价估算 GPU 成本：{cost['estimated_total_gpu_cost_usd']} USD。",
        f"- 实际账单：{json.dumps(cost['actual_billing'], ensure_ascii=False)}。",
        f"- launch 成本 max/min：{decision['launch_cost_max_min_ratio']}。",
        "",
        "## 解释边界",
        "",
        "这是单 Pod、单模型、4 个固定 development families、3 次 vLLM 启动的可行性试点。未测跨 Pod 硬件方差、自然 Pydantic、任意 LLM local proof 或生产总体效度；不作模型排名、总体成功率或 ICML-ready 宣称。",
        "",
        "成本包含启动、warmup、失败、重试和空闲的 Pod 时长；实际账单与目录价估算分列。详细数值见 `variance_summary.json`、`cost_ledger.json` 和正式批次敏感性投影。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--pod-session", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--quoted-hourly-rate", type=float, default=2.19)
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text())
    session = json.loads(args.pod_session.read_text())
    episodes, calls, errors = load_pilot(args.run_root, spec)
    launches = aggregate_launches(episodes, args.run_root, session, args.quoted_hourly_rate)
    frozen = frozen_reference_check()
    launch_seconds = [row["billable_seconds"] for row in launches]
    pod_billable_seconds = session.get("total_billable_seconds")
    if pod_billable_seconds is None and all(value is not None for value in launch_seconds):
        pod_billable_seconds = sum(launch_seconds)
    estimated_total = pod_billable_seconds * args.quoted_hourly_rate / 3600 if pod_billable_seconds is not None else None
    for row in calls:
        row["quote_derived_request_time_cost_usd"] = (
            row["request_latency_ms"] / 1000 * args.quoted_hourly_rate / 3600
            if row["request_latency_ms"] is not None else None
        )
    cost_ledger = {
        "quoted_hourly_rate_usd": args.quoted_hourly_rate,
        "price_basis": "RunPod catalog Secure Cloud price for one A100-SXM4-80GB; actual invoice may differ",
        "pod_billable_seconds": pod_billable_seconds,
        "estimated_total_gpu_cost_usd": estimated_total,
        "actual_billing": session.get("actual_billing"),
        "storage_egress_cost_usd": session.get("storage_egress_cost_usd"),
        "per_launch_estimated_gpu_cost_usd": {row["launch_id"]: row["estimated_gpu_cost_usd"] for row in launches},
        "note": "Request-time allocations are diagnostic only. Total includes all recorded Pod billable time, including startup, warmup, failures, retries and idle. Missing values remain null.",
    }
    usage_complete = all(row["usage_complete"] for row in episodes) and all(row["usage_complete"] for row in calls)
    cost_complete = usage_complete and pod_billable_seconds is not None
    verdict = decision(episodes, launches, errors, frozen, cost_complete)
    variance = make_variance(episodes, launches)
    projections = make_projections(launches)
    summary = {
        "protocol_version": "runpod_development_pilot_summary_v1",
        "episodes": len(episodes),
        "launches": len(launches),
        "model": session.get("model"),
        "gpu": session.get("gpu"),
        "pod_id": session.get("pod_id"),
        "decision": verdict,
        "cost_ledger": cost_ledger,
        "formal_projections": projections,
        "errors": errors,
        "frozen_references": frozen,
        "icml_ready": False,
        "formal_batch_authorized": False,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "per_call.json", calls)
    write_json(args.output / "per_episode.json", episodes)
    write_json(args.output / "per_launch.json", launches)
    write_json(args.output / "cost_ledger.json", cost_ledger)
    write_json(args.output / "variance_summary.json", variance)
    write_json(args.output / "summary.json", summary)
    (args.output / "decision_report.md").write_text(render_report(summary), encoding="utf-8")
    print(json.dumps({"episodes": len(episodes), "decision": verdict, "output": str(args.output)}, sort_keys=True))
    return 0 if verdict["instrumentation_valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
