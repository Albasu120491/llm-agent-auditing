#!/usr/bin/env python3
"""Execute one frozen eight-episode launch without hiding model/task failures."""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
import subprocess
import sys
import time

from remote_actor_development import exclusive_json


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--actor", type=Path, required=True)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--model-revision", required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--image-digest", required=True)
    parser.add_argument("--launch-id", required=True)
    parser.add_argument("--pod-id", required=True)
    parser.add_argument("--api-key-env", default="VLLM_API_KEY")
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text())
    args.run_root.mkdir(parents=True, exist_ok=True)
    log_root = args.run_root / "grid_logs"
    log_root.mkdir(exist_ok=True)
    started_at = utc_now()
    started = time.monotonic_ns()
    records = []
    for task in spec["tasks"]:
        task_id = task["task_id"]
        seed = int(task_id.rsplit("_seed", 1)[1])
        command = [
            sys.executable,
            str(args.actor),
            "--spec",
            str(args.spec),
            "--run-root",
            str(args.run_root),
            "--task-id",
            task_id,
            "--seed",
            str(seed),
            "--model-id",
            args.model_id,
            "--model-revision",
            args.model_revision,
            "--base-url",
            args.base_url,
            "--image-digest",
            args.image_digest,
            "--launch-id",
            args.launch_id,
            "--pod-id",
            args.pod_id,
            "--api-key-env",
            args.api_key_env,
        ]
        episode_started = time.monotonic_ns()
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        record = {
            "task_id": task_id,
            "seed": seed,
            "returncode": completed.returncode,
            "subprocess_wall_clock_ms": (time.monotonic_ns() - episode_started) / 1e6,
        }
        (log_root / f"{task_id}.stdout.txt").write_text(completed.stdout, encoding="utf-8")
        (log_root / f"{task_id}.stderr.txt").write_text(completed.stderr, encoding="utf-8")
        result_paths = list(args.run_root.glob(f"*/{task_id}/actor_result.json"))
        record["actor_result_exists"] = len(result_paths) == 1
        record["actor_result"] = str(result_paths[0]) if len(result_paths) == 1 else None
        records.append(record)
        print(json.dumps(record, sort_keys=True), flush=True)
    summary = {
        "protocol_version": "runpod_actor_grid_v1",
        "launch_id": args.launch_id,
        "pod_id": args.pod_id,
        "started_at": started_at,
        "batch_wall_clock_ms": (time.monotonic_ns() - started) / 1e6,
        "expected_episodes": len(spec["tasks"]),
        "actor_results": sum(record["actor_result_exists"] for record in records),
        "complete_result_grid": all(record["actor_result_exists"] for record in records),
        "records": records,
        "interpretation": "Nonzero actor returncodes are retained as model/workflow outcomes; completeness requires an actor_result for every planned task.",
    }
    summary["ended_at"] = utc_now()
    exclusive_json(args.run_root / "grid_summary.json", summary)
    return 0 if summary["complete_result_grid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
