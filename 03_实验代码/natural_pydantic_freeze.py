#!/usr/bin/env python3
"""Generate an exclusive development freeze for future A100/H100 execution, without launching it."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "03_实验代码"))
sys.path.insert(0, str(ROOT / "15_icml_completion"))

from natural_pydantic_actor import ROOT
from natural_pydantic.common import DEVELOPMENT_ROOT, sha256, utc_now, write_json

CODE_FILES = [
    "03_实验代码/natural_pydantic_actor.py",
    "03_实验代码/natural_pydantic_grid.py",
    "03_实验代码/natural_pydantic_summarize.py",
    "03_实验代码/natural_pydantic_freeze.py",
    "03_实验代码/natural_pydantic_fake_validate.py",
    "03_实验代码/test_natural_pydantic_actor.py",
    "15_icml_completion/natural_pydantic/__init__.py",
    "15_icml_completion/natural_pydantic/actor.py",
    "15_icml_completion/natural_pydantic/bridge.py",
    "15_icml_completion/natural_pydantic/common.py",
    "15_icml_completion/natural_pydantic/fake_remote.py",
    "03_实验代码/local_qwen_actor_v2.py",
    "03_实验代码/local_qwen_client_v2.py",
    "03_实验代码/ordinary_agent_tool_v2.py",
    "03_实验代码/verify_local_qwen_actor_v2.py",
    "03_实验代码/remote_openai_client_v1.py",
]
STAGES = {"a100_development": (96, 48), "h100_rolling": (48, 24)}


def validate_spec(path: Path, stage: str) -> dict:
    spec = json.loads(path.read_text())
    episodes, families = STAGES[stage]
    tasks = spec.get("tasks", [])
    ids = [task.get("task_id") for task in tasks]
    family_ids = [task_id.rsplit("_seed", 1)[0] for task_id in ids if isinstance(task_id, str)]
    if len(tasks) != episodes or spec.get("planned_episodes", episodes) != episodes:
        raise ValueError(f"{stage} requires {episodes} episodes")
    if len(set(ids)) != episodes or len(set(family_ids)) != families:
        raise ValueError(f"{stage} requires {families} unique families and unique task IDs")
    if any(not task_id.endswith(("_seed11", "_seed42")) for task_id in ids):
        raise ValueError("Development tasks must use explicit seed11/seed42 suffixes")
    if stage == "h100_rolling" and spec.get("stage") != "rolling":
        raise ValueError("h100_rolling requires stage=rolling")
    for task in tasks:
        if not isinstance(task.get("code"), str) or not isinstance(task.get("tests"), str):
            raise ValueError(f"Missing Ruby code/tests for {task.get('task_id')}")
    return spec


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--a100-spec", type=Path, required=True)
    parser.add_argument("--h100-spec", type=Path, required=True)
    parser.add_argument("--fake-validation", type=Path, default=DEVELOPMENT_ROOT / "results/fake_validation.json")
    parser.add_argument("--output", type=Path, default=DEVELOPMENT_ROOT / "protocol/development_freeze.json")
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit(f"Refusing to overwrite development freeze: {args.output}")
    specs = {
        "a100_development": args.a100_spec.resolve(),
        "h100_rolling": args.h100_spec.resolve(),
    }
    for stage, path in specs.items():
        validate_spec(path, stage)
    validation_path = args.fake_validation.resolve()
    validation = json.loads(validation_path.read_text())
    if not validation.get("passed") or validation.get("real_model_calls") != 0 or validation.get("cloud_resources_created") != 0:
        raise SystemExit("Freeze requires a passing offline fake validation with zero real calls/resources")
    standard_runs = DEVELOPMENT_ROOT / "runs"
    if standard_runs.exists():
        raise SystemExit(f"Recorded development runs already exist: {standard_runs}")
    missing = [relative for relative in CODE_FILES if not (ROOT / relative).is_file()]
    if missing:
        raise SystemExit(f"Missing first-party/frozen code: {missing}")
    analysis_plan = DEVELOPMENT_ROOT / "protocol/analysis_plan.md"
    freeze = {
        "schema_version": "natural_pydantic_development_freeze_v1",
        "frozen_at": utc_now(),
        "stage_specs": {stage: str(path) for stage, path in specs.items()},
        "stage_spec_sha256": {stage: sha256(path) for stage, path in specs.items()},
        "stage_episodes": {"a100_development": 96, "h100_rolling": 48},
        "stage_families": {"a100_development": 48, "h100_rolling": 24},
        "analysis_plan_sha256": sha256(analysis_plan),
        "code_sha256": {relative: sha256(ROOT / relative) for relative in CODE_FILES},
        "fake_validation_path": str(validation_path.relative_to(ROOT)) if validation_path.is_relative_to(ROOT) else str(validation_path),
        "fake_validation_sha256": sha256(validation_path),
        "fake_validation_tests": validation.get("tests_run"),
        "decoding": {
            "temperature": 0.0,
            "max_tokens_per_turn": 384,
            "request_limit": 12,
            "concurrency": 1,
            "response_modes_validated_offline": ["stream", "non_stream"],
        },
        "success_policy": "Unchanged verify_local_qwen_actor_v2.verify_run plus native close/pair/call-count invariants",
        "frozen_before_recorded_development_execution": True,
        "execution_authorized": False,
        "cloud_resources_created_by_freezer": False,
        "separate_endpoint_and_launch_authorization_required": True,
        "claim_boundary": "Natural PydanticAI development/rolling only; no production estimate, model ranking, paired superiority, or ICML-ready claim",
        "icml_ready": False,
    }
    write_json(args.output, freeze, exclusive=True)
    print(json.dumps({
        "freeze": str(args.output),
        "code_files": len(CODE_FILES),
        "stage_spec_sha256": freeze["stage_spec_sha256"],
        "execution_authorized": False,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
