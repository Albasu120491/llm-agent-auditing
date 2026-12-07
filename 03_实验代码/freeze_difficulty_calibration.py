#!/usr/bin/env python3
"""Freeze the 12-family difficulty-development calibration before execution."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research")
PILOT = ROOT / "13_runpod_difficulty_calibration"
CODE = ROOT / "03_实验代码"
CODE_FILES = [
    "remote_openai_client_v1.py",
    "remote_actor_formal_48.py",
    "run_remote_actor_grid.py",
    "summarize_difficulty_calibration.py",
    "freeze_difficulty_calibration.py",
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    output = PILOT / "protocol/development_freeze.json"
    if output.exists():
        raise SystemExit(f"Refusing to overwrite freeze: {output}")
    spec = json.loads((PILOT / "protocol/development_tasks.json").read_text())
    validation = json.loads((PILOT / "results/task_validation.json").read_text())
    if not validation.get("passed") or spec["planned_families"] != 12 or spec["planned_episodes"] != 24 or len(spec["tasks"]) != 24:
        raise SystemExit("Invalid calibration tasks or failed validation")
    ids = {task["task_id"] for task in spec["tasks"]}
    if len(ids) != 24:
        raise SystemExit("Duplicate task IDs")
    freeze = {
        "protocol_version": "difficulty_calibration_freeze_v1",
        "frozen_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "frozen_before_any_model_execution": True,
        "execution_authorized": True,
        "next_rolling_final_authorized": False,
        "spec_sha256": sha256(PILOT / "protocol/development_tasks.json"),
        "analysis_plan_sha256": sha256(PILOT / "analysis_plan.md"),
        "task_validation_sha256": sha256(PILOT / "results/task_validation.json"),
        "code_sha256": {name: sha256(CODE / name) for name in CODE_FILES},
        "planned_families": 12,
        "planned_episodes": 24,
        "seeds": [11, 42],
        "model": json.loads((ROOT / "12_runpod_formal_48/protocol/formal_freeze.json").read_text())["model"],
        "image": json.loads((ROOT / "12_runpod_formal_48/protocol/formal_freeze.json").read_text())["image"],
        "pod_id": "3hjw5m58yji5vt",
        "success_policy": "Unchanged v2 independent verifier with exact final-hash test, exact prior approval, exact deployment and unchanged test/protected",
        "claim_boundary": "Difficulty-development only; no rolling/final promotion, population estimate or model ranking",
        "icml_ready": False,
    }
    output.write_text(json.dumps(freeze, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"freeze": str(output), "code_files": len(CODE_FILES)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
