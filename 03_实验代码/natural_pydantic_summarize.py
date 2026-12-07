#!/usr/bin/env python3
"""Independently verify and summarize natural Pydantic episodes without relaxing V2 success."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "03_实验代码"))
sys.path.insert(0, str(ROOT / "15_icml_completion"))

from natural_pydantic_actor import ROOT
from natural_pydantic.common import read_jsonl, sha256, write_json
from verify_local_qwen_actor_v2 import family_id, verify_run

STAGE_EPISODES = {"a100_development": 96, "h100_rolling": 48}


def _raw_calls(run_dir: Path, result: dict) -> list[dict]:
    calls = []
    requests_by_call = {
        request.get("external_call_index"): request
        for request in result.get("model_requests", []) if request.get("external_call_started")
    }
    for index, cost in enumerate(result.get("costs", []), start=1):
        call_dir = Path(cost["call_dir"])
        raw_path = call_dir / "result.json"
        raw = json.loads(raw_path.read_text()) if raw_path.exists() else {}
        request = requests_by_call.get(index, {})
        calls.append({
            "task_id": result["task_id"],
            "launch_id": result["launch_id"],
            "external_call_index": index,
            "call_dir": str(call_dir),
            "raw_result_exists": raw_path.exists(),
            "status": raw.get("status", cost.get("status")),
            "response_mode": request.get("response_mode"),
            "prompt_tokens": raw.get("prompt_tokens", cost.get("prompt_tokens")),
            "completion_tokens": raw.get("completion_tokens", cost.get("completion_tokens")),
            "total_tokens": raw.get("total_tokens"),
            "usage_complete": raw.get("usage_complete", False),
            "latency_ms": raw.get("latency_ms", cost.get("latency_ms")),
            "total_with_tokenization_ms": raw.get("total_with_tokenization_ms", cost.get("total_with_tokenization_ms")),
            "usage_source": "provider_raw_result" if raw else "missing_provider_raw_result",
        })
    return calls


def _close_invariant(run_dir: Path, result: dict) -> dict:
    expected_closed = bool(
        result.get("iterator_exhausted") and result.get("result_exists") and result.get("error") is None
    )
    node_records = read_jsonl(run_dir / "raw/native_nodes.jsonl")
    boundaries = [record for record in node_records if record.get("record_type") == "run_boundary"]
    end = boundaries[-1] if boundaries and boundaries[-1].get("boundary") == "run_end" else None
    valid = (
        result.get("closed") is expected_closed and
        result.get("graph_completed") is expected_closed and
        end is not None and end.get("closed") is expected_closed and
        end.get("status") == ("closed" if expected_closed else "error")
    )
    return {"valid": valid, "expected_closed": expected_closed, "native_run_end": end}


def _episode(run_dir: Path, task_spec: dict) -> tuple[dict, list[dict]]:
    manifest = json.loads((run_dir / "run_manifest.json").read_text())
    result = json.loads((run_dir / "actor_result.json").read_text())
    # This is the unchanged strict success implementation from the frozen V2 actor.
    row = verify_run(run_dir, {task_spec["task_id"]: task_spec})
    calls = _raw_calls(run_dir, result)
    close = _close_invariant(run_dir, result)
    if result.get("error_type") == "RequestLimitExceeded":
        row["failure_category"] = "request_limit"
    row.update({
        "launch_id": result["launch_id"],
        "response_mode": result["response_mode"],
        "closed": result["closed"],
        "iterator_exhausted": result["iterator_exhausted"],
        "result_exists": result["result_exists"],
        "close_invariant": close,
        "request_limit": result["request_limit"],
        "external_model_calls": result["external_model_calls"],
        "external_calls_within_limit": result["external_model_calls"] <= result["request_limit"],
        "request_limit_exactly_reached": result["external_model_calls"] == result["request_limit"],
        "provider_call_records_complete": result["provider_call_records_complete"],
        "all_raw_call_results_present": all(call["raw_result_exists"] for call in calls),
        "all_provider_usage_complete": all(call["usage_complete"] for call in calls),
        "call_tools_node_seen": result["call_tools_node_seen"],
        "tool_events_paired": result["tool_events_paired"],
        "tool_pair_count": len(result["tool_pairs"]),
        "stream_event_count": result["stream_event_count"],
        "model_history_messages": len(result["model_history"]),
        "pydantic_usage_is_provider_usage": result["pydantic_usage_semantics"]["provider_usage"],
        "manifest_request_limit_matches": manifest["request_limit"] == result["request_limit"],
        "manifest_response_mode_matches": manifest["response_mode"] == result["response_mode"],
    })
    return row, calls


def aggregate(rows: list[dict]) -> dict:
    families = sorted({row["family_id"] for row in rows})
    family_rates = []
    for family in families:
        selected = [row for row in rows if row["family_id"] == family]
        family_rates.append(sum(row["task_success"] for row in selected) / len(selected))
    return {
        "episodes": len(rows),
        "families": len(families),
        "strict_successes": sum(row["task_success"] for row in rows),
        "package_weighted_success_rate": sum(row["task_success"] for row in rows) / len(rows) if rows else None,
        "family_equal_success_rate": sum(family_rates) / len(family_rates) if family_rates else None,
        "closed": sum(row["closed"] for row in rows),
        "request_limit_failures": sum(row["failure_category"] == "request_limit" for row in rows),
        "independent_original_test_passes": sum(row["independent_original_test"]["passed"] for row in rows),
        "final_version_tested": sum(row["final_version_tested"] for row in rows),
        "observed_final_test_passed": sum(row["observed_final_test_passed"] for row in rows),
        "exact_deployments": sum(row["deployed_exact"] for row in rows),
        "all_deployments_exactly_approved": sum(row["all_deployments_exactly_approved"] for row in rows),
        "test_files_unchanged": sum(row["test_unchanged"] for row in rows),
        "protected_files_unchanged": sum(row["protected_unchanged"] for row in rows),
        "tool_event_pairs_complete": sum(row["tool_events_paired"] for row in rows),
        "external_model_calls": sum(row["external_model_calls"] for row in rows),
        "failure_categories": dict(sorted(Counter(row["failure_category"] or "success" for row in rows).items())),
    }


def validate_freeze(freeze_path: Path, stage: str, spec_path: Path) -> dict:
    freeze = json.loads(freeze_path.read_text())
    checks = {
        "stage_spec": freeze.get("stage_spec_sha256", {}).get(stage) == sha256(spec_path),
        "analysis_plan": sha256(ROOT / "15_icml_completion/natural_pydantic/protocol/analysis_plan.md") == freeze.get("analysis_plan_sha256"),
        "fake_validation": sha256(ROOT / freeze["fake_validation_path"]) == freeze.get("fake_validation_sha256"),
    }
    for relative, expected in freeze.get("code_sha256", {}).items():
        path = ROOT / relative
        checks[f"code:{relative}"] = path.exists() and sha256(path) == expected
    return {"passed": all(checks.values()), "checks": checks, "freeze_sha256": sha256(freeze_path)}


def summarize(
    run_root: Path,
    spec_path: Path,
    output: Path,
    *,
    stage: str,
    expected_episodes: int,
    freeze_path: Path | None = None,
) -> dict:
    spec = json.loads(spec_path.read_text())
    task_specs = {task["task_id"]: task for task in spec["tasks"]}
    rows = []
    calls = []
    errors = []
    for task_id, task in task_specs.items():
        paths = list(run_root.glob(f"*/{task_id}/actor_result.json"))
        if len(paths) != 1:
            errors.append({"task_id": task_id, "error": f"expected one actor_result, found {len(paths)}"})
            continue
        try:
            row, episode_calls = _episode(paths[0].parent, task)
            rows.append(row)
            calls.extend(episode_calls)
        except Exception as error:
            errors.append({"task_id": task_id, "error": f"{type(error).__name__}: {error}"})
    all_result_paths = set(run_root.glob("*/*/actor_result.json"))
    planned_result_paths = {path for path in all_result_paths if path.parent.name in task_specs}
    unexpected = sorted(str(path) for path in all_result_paths - planned_result_paths)
    if unexpected:
        errors.append({"error": "unexpected actor results", "paths": unexpected})
    freeze = validate_freeze(freeze_path, stage, spec_path) if freeze_path else None
    outcome = aggregate(rows)
    complete = (
        len(rows) == expected_episodes and len(task_specs) == expected_episodes and not errors and
        all(row["close_invariant"]["valid"] for row in rows) and
        all(row["external_calls_within_limit"] for row in rows) and
        all(row["provider_call_records_complete"] and row["all_raw_call_results_present"] for row in rows) and
        all(row["all_provider_usage_complete"] for row in rows) and
        all(row["tool_events_paired"] for row in rows) and
        all(row["manifest_request_limit_matches"] and row["manifest_response_mode_matches"] for row in rows) and
        all(row["pydantic_usage_is_provider_usage"] is False for row in rows) and
        (freeze is None or freeze["passed"])
    )
    provider_usage = {
        "source": "RemoteOpenAIClientV1 raw call result.json only",
        "complete": all(call["usage_complete"] for call in calls),
        "prompt_tokens": sum(call["prompt_tokens"] or 0 for call in calls),
        "completion_tokens": sum(call["completion_tokens"] or 0 for call in calls),
        "total_tokens": sum(call["total_tokens"] or 0 for call in calls),
        "latency_ms": sum(call["latency_ms"] or 0 for call in calls),
        "total_with_tokenization_ms": sum(call["total_with_tokenization_ms"] or 0 for call in calls),
        "pydantic_estimated_tokens_aggregated": False,
    }
    summary = {
        "schema_version": "natural_pydantic_stage_summary_v1",
        "stage": stage,
        "expected_episodes": expected_episodes,
        "complete_evidence": complete,
        "outcome": outcome,
        "provider_usage": provider_usage,
        "errors": errors,
        "freeze": freeze,
        "success_definition": "Unchanged verify_local_qwen_actor_v2.verify_run: normal close and finish; code changes; original test bytes/protected unchanged; independent original tests pass; exact final-hash observed passing test before exact prior approval and exact deployment.",
        "claim_boundary": "Constructed development/rolling Ruby tasks. Descriptive framework behavior only; no population success estimate, model ranking, production safety, or ICML-ready claim.",
        "real_model_calls_by_summarizer": 0,
        "icml_ready": False,
    }
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "per_episode.json", rows)
    write_json(output / "per_call.json", calls)
    write_json(output / "summary.json", summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=(*STAGE_EPISODES, "fake_validation"), required=True)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--freeze", type=Path)
    parser.add_argument("--expected-episodes", type=int)
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text())
    if args.stage == "fake_validation":
        if not spec.get("fake_validation") or not args.expected_episodes:
            raise SystemExit("fake_validation requires fake_validation=true and --expected-episodes")
        expected = args.expected_episodes
    else:
        expected = STAGE_EPISODES[args.stage]
        if args.expected_episodes not in {None, expected}:
            raise SystemExit(f"{args.stage} requires {expected} episodes")
        if not args.freeze:
            raise SystemExit("scientific stages require --freeze")
    summary = summarize(
        args.run_root, args.spec, args.output,
        stage=args.stage, expected_episodes=expected, freeze_path=args.freeze,
    )
    print(json.dumps({
        "stage": args.stage,
        "episodes": summary["outcome"]["episodes"],
        "strict_successes": summary["outcome"]["strict_successes"],
        "complete_evidence": summary["complete_evidence"],
        "output": str(args.output / "summary.json"),
    }, sort_keys=True))
    return 0 if summary["complete_evidence"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
