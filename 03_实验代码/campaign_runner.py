#!/usr/bin/env python3
"""Locked, content-aware resume runner for the ICML autoResearch campaign."""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research/09_icml_autoresearch")
REGISTRY = ROOT / "experiment_registry.json"
LOCK = ROOT / "campaign.lock"
EVENTS = ROOT / "logs" / "runner_events.jsonl"


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def load() -> dict:
    return json.loads(REGISTRY.read_text(encoding="utf-8"))


def save(registry: dict) -> None:
    temporary = REGISTRY.with_suffix(".tmp")
    temporary.write_text(json.dumps(registry, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, REGISTRY)


def event(kind: str, **fields) -> None:
    EVENTS.parent.mkdir(parents=True, exist_ok=True)
    with EVENTS.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"timestamp": now(), "event": kind, **fields}, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def digest_files(paths: list[str]) -> str:
    digest = hashlib.sha256()
    for name in paths:
        path = ROOT / name
        content = path.read_bytes()
        digest.update(name.encode("utf-8") + b"\x00" + str(len(content)).encode("ascii") + b"\x00" + content + b"\x00")
    return digest.hexdigest()


def result_exists(task: dict) -> bool:
    result = task.get("result")
    return bool(result and (ROOT / result).exists())


def dependencies_complete(task: dict, tasks: dict[str, dict]) -> bool:
    return all(tasks.get(dependency, {}).get("state") == "completed" for dependency in task.get("depends_on", []))


def refresh(registry: dict) -> None:
    for task in registry["tasks"]:
        if result_exists(task) and task["state"] not in {"blocked_missing_credentials", "blocked_session_interface"}:
            if task["state"] != "completed":
                task["state"] = "completed"
                task["completed_at"] = now()
                event("task_completed", task_id=task["task_id"], result=task.get("result"))


def instrumentation(registry: dict) -> None:
    task = next(task for task in registry["tasks"] if task["task_id"] == "instrumentation_and_protocol")
    inputs = ["campaign_protocol.md", "experiment_registry.json", "protocol/splits.json"]
    hashes = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in inputs}
    source_dir = ROOT.parent / "03_实验代码"
    source_names = [
        "ordinary_agent_tool.py", "natural_actor_sink.py", "prepare_natural_actor.py",
        "campaign_runner.py", "evidence_oracle_v3.rb", "local_proof_normalizer_v3.rb",
        "gold_free_cascade_v3.rb", "run_plain_langgraph.py", "plain_tool_evidence.py",
        "independent_environment_labels.py", "run_crash_replay.py", "run_pydantic_prospective.py",
        "pydantic_evidence.py", "prepare_swebench_vt.py",
    ]
    source_hashes = {name: hashlib.sha256((source_dir / name).read_bytes()).hexdigest() for name in source_names if (source_dir / name).exists()}
    output = ROOT / "protocol" / "implementation_hashes.json"
    output.write_text(json.dumps({"created_at": now(), "protocol_inputs": hashes, "implementations": source_hashes, "registry_input_hash": digest_files(inputs)}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    task["state"] = "completed"
    task["completed_at"] = now()
    task["result"] = "protocol/implementation_hashes.json"
    event("task_completed", task_id=task["task_id"], result=task["result"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--max-tasks", type=int, default=1)
    args = parser.parse_args()
    with LOCK.open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"status": "locked", "detail": "another campaign runner is active"}))
            return 0
        registry = load()
        refresh(registry)
        if args.status:
            print(json.dumps({"generation_calls_used": registry["generation_calls_used"], "tasks": [{key: task.get(key) for key in ("task_id", "state", "depends_on", "result")} for task in registry["tasks"]]}, indent=2))
        if args.resume:
            if any(task["task_id"] == "instrumentation_and_protocol" and task["state"] != "completed" for task in registry["tasks"]):
                instrumentation(registry)
            tasks = {task["task_id"]: task for task in registry["tasks"]}
            completed = 0
            for task in registry["tasks"]:
                if completed >= args.max_tasks:
                    break
                if task["state"] != "pending" or not dependencies_complete(task, tasks):
                    continue
                if task["task_id"] in {"rolling_validation_gate", "pydantic_rolling_validation"} and not (ROOT / "protocol" / "rolling_validation_freeze.json").exists():
                    continue
                if task["task_id"] == "final_sealed" and not (ROOT / "protocol" / "final_freeze.json").exists():
                    continue
                command = task.get("command")
                if not command:
                    event("task_pending_external_execution", task_id=task["task_id"])
                    continue
                if registry["generation_calls_used"] + task.get("budget_calls", 0) > registry["global_generation_call_budget"]:
                    task["state"] = "blocked_budget"
                    event("task_blocked_budget", task_id=task["task_id"])
                    continue
                task["state"] = "running"
                task["started_at"] = now()
                save(registry)
                event("task_started", task_id=task["task_id"], command=command)
                result = subprocess.run(command, cwd=ROOT.parent, capture_output=True, text=True, check=False)
                log_path = ROOT / "logs" / f"{task['task_id']}.log"
                log_path.write_text(result.stdout + result.stderr, encoding="utf-8")
                if result.returncode == 0 and result_exists(task):
                    task["state"] = "completed"
                    task["completed_at"] = now()
                    registry["generation_calls_used"] += task.get("budget_calls", 0)
                    completed += 1
                    event("task_completed", task_id=task["task_id"], result=task.get("result"))
                else:
                    task["state"] = "failed"
                    task["failed_at"] = now()
                    task["returncode"] = result.returncode
                    event("task_failed", task_id=task["task_id"], returncode=result.returncode, log=str(log_path))
                save(registry)
            save(registry)
        if not args.status and not args.resume:
            parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
