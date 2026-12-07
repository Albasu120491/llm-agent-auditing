#!/usr/bin/env python3
"""Run a frozen natural-Pydantic episode list against an existing endpoint; no cloud provisioning."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "03_实验代码"))
sys.path.insert(0, str(ROOT / "15_icml_completion"))

from natural_pydantic_actor import DEFAULT_REQUEST_LIMIT
from natural_pydantic.common import utc_now, write_json

STAGE_EPISODES = {"a100_development": 96, "h100_rolling": 48}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=tuple(STAGE_EPISODES), required=True)
    parser.add_argument("--actor", type=Path, default=ROOT / "03_实验代码/natural_pydantic_actor.py")
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--model-revision", required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--image-digest", required=True)
    parser.add_argument("--launch-id", required=True)
    parser.add_argument("--pod-id", required=True)
    parser.add_argument("--api-key-env", default="VLLM_API_KEY")
    parser.add_argument("--model-artifact-manifest")
    parser.add_argument("--response-mode", choices=("stream", "non_stream"), default="stream")
    parser.add_argument("--request-limit", type=int, default=DEFAULT_REQUEST_LIMIT)
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text())
    expected = STAGE_EPISODES[args.stage]
    tasks = spec["tasks"]
    if len(tasks) != expected or spec.get("planned_episodes", expected) != expected:
        raise SystemExit(f"{args.stage} requires exactly {expected} planned episodes; found {len(tasks)}")
    ids = [task["task_id"] for task in tasks]
    if len(set(ids)) != expected:
        raise SystemExit("task_id values must be unique")
    if args.stage == "h100_rolling" and spec.get("stage") != "rolling":
        raise SystemExit("h100_rolling requires a spec with stage=rolling")

    args.run_root.mkdir(parents=True, exist_ok=True)
    log_root = args.run_root / "grid_logs"
    log_root.mkdir(exist_ok=True)
    started_at = utc_now()
    started = time.monotonic_ns()
    records = []
    for task in tasks:
        task_id = task["task_id"]
        try:
            seed = int(task_id.rsplit("_seed", 1)[1])
        except (IndexError, ValueError) as error:
            raise SystemExit(f"Invalid task seed suffix: {task_id}") from error
        command = [
            sys.executable, "-I", str(args.actor),
            "--spec", str(args.spec),
            "--run-root", str(args.run_root),
            "--task-id", task_id,
            "--seed", str(seed),
            "--model-id", args.model_id,
            "--model-revision", args.model_revision,
            "--base-url", args.base_url,
            "--image-digest", args.image_digest,
            "--launch-id", args.launch_id,
            "--pod-id", args.pod_id,
            "--api-key-env", args.api_key_env,
            "--response-mode", args.response_mode,
            "--request-limit", str(args.request_limit),
        ]
        if args.model_artifact_manifest:
            command.extend(["--model-artifact-manifest", args.model_artifact_manifest])
        episode_started = time.monotonic_ns()
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        (log_root / f"{task_id}.stdout.txt").write_text(completed.stdout, encoding="utf-8")
        (log_root / f"{task_id}.stderr.txt").write_text(completed.stderr, encoding="utf-8")
        result_paths = list(args.run_root.glob(f"*/{task_id}/actor_result.json"))
        result = json.loads(result_paths[0].read_text()) if len(result_paths) == 1 else None
        record = {
            "task_id": task_id,
            "seed": seed,
            "returncode": completed.returncode,
            "subprocess_wall_clock_ms": (time.monotonic_ns() - episode_started) / 1e6,
            "actor_result_exists": len(result_paths) == 1,
            "actor_result": str(result_paths[0]) if len(result_paths) == 1 else None,
            "closed": result.get("closed") if result else None,
            "external_model_calls": result.get("external_model_calls") if result else None,
        }
        records.append(record)
        print(json.dumps(record, sort_keys=True), flush=True)
    summary = {
        "schema_version": "natural_pydantic_grid_v1",
        "stage": args.stage,
        "launch_id": args.launch_id,
        "pod_id": args.pod_id,
        "started_at": started_at,
        "ended_at": utc_now(),
        "batch_wall_clock_ms": (time.monotonic_ns() - started) / 1e6,
        "expected_episodes": expected,
        "actor_results": sum(record["actor_result_exists"] for record in records),
        "complete_result_grid": all(record["actor_result_exists"] for record in records),
        "records": records,
        "cloud_resources_created_by_grid": False,
        "interpretation": "Nonzero actor returncodes are retained outcomes; a result file is not automatically a closed or successful episode.",
    }
    write_json(args.run_root / "grid_summary.json", summary)
    return 0 if summary["complete_result_grid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
