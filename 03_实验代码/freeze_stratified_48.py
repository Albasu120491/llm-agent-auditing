#!/usr/bin/env python3
"""Freeze stratified rolling and the preserved, not-yet-executed original final."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research")
PILOT = ROOT / "14_runpod_stratified_48"
CODE = ROOT / "03_实验代码"
CODE_FILES = [
    "remote_openai_client_v1.py",
    "remote_actor_formal_48.py",
    "run_remote_actor_grid.py",
    "summarize_stratified_48.py",
    "finalize_runpod_formal_48.py",
    "freeze_stratified_48.py",
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    output = PILOT / "protocol/stratified_freeze.json"
    if output.exists():
        raise SystemExit(f"Refusing to overwrite freeze: {output}")
    spec = json.loads((PILOT / "protocol/rolling_tasks.json").read_text())
    validation = json.loads((PILOT / "results/task_validation.json").read_text())
    if not validation.get("passed") or spec["planned_families"] != 24 or len(spec["tasks"]) != 48:
        raise SystemExit("Invalid rolling tasks or validation")
    final_spec = ROOT / "12_runpod_formal_48/protocol/final_tasks.json"
    if (ROOT / "12_runpod_formal_48/results/final").exists():
        raise SystemExit("Original final already has results; refusing to redefine its status")
    source_freeze = ROOT / "12_runpod_formal_48/protocol/formal_freeze.json"
    model = json.loads(source_freeze.read_text())["model"]
    image = json.loads(source_freeze.read_text())["image"]
    freeze = {
        "protocol_version": "stratified_48_freeze_v1",
        "frozen_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "frozen_before_any_model_execution": True,
        "execution_authorized": True,
        "final_execution_preauthorized": False,
        "stage_specs": {
            "rolling": "14_runpod_stratified_48/protocol/rolling_tasks.json",
            "final": "12_runpod_formal_48/protocol/final_tasks.json",
        },
        "stage_spec_sha256": {
            "rolling": sha256(PILOT / "protocol/rolling_tasks.json"),
            "final": sha256(final_spec),
        },
        "stage_families": {"rolling": 24, "final": 24},
        "stage_episodes": {"rolling": 48, "final": 48},
        "seeds": [11, 42],
        "analysis_plan_sha256": sha256(PILOT / "analysis_plan.md"),
        "task_validation_sha256": sha256(PILOT / "results/task_validation.json"),
        "blocked_rolling_summary_sha256": sha256(ROOT / "12_runpod_formal_48/results/rolling/summary.json"),
        "source_formal_freeze_sha256": sha256(source_freeze),
        "code_sha256": {name: sha256(CODE / name) for name in CODE_FILES},
        "model": model,
        "image": image,
        "pod_id": "3hjw5m58yji5vt",
        "gpu": {"id": "NVIDIA A100-SXM4-80GB", "count": 1, "cloud": "SECURE", "quoted_hourly_rate_usd": 2.19},
        "decoding": {"temperature": 0.0, "max_tokens": 384, "recursion_limit": 24, "concurrency": 1},
        "budget": {"internal_cap_usd": 25, "final_estimated_billable_seconds": 1800},
        "success_policy": "Unchanged v2 independent verifier with exact final-hash passing test, exact prior approval, exact deployment and unchanged test/protected",
        "rolling_promotion_policy": "48/48 complete evidence, behavior diversity, unchanged freeze and old references, projected rolling+final cost <= USD 25",
        "original_final_unexecuted": True,
        "claim_boundary": "Stratified rolling plus preserved original final; no paired superiority, population estimate, model ranking or ICML-ready claim",
        "icml_ready": False,
    }
    output.write_text(json.dumps(freeze, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"freeze": str(output), "code_files": len(CODE_FILES), "stage_spec_sha256": freeze["stage_spec_sha256"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
