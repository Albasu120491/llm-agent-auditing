#!/usr/bin/env python3
"""Freeze v5 protocol/code after environment replay; never unseal final results."""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from typing import Any

from llm_proof_v5_common import CAMPAIGN_ROOT, CODE, PROTOCOL_VERSION, read_json, sha256_file, write_json

V5_FILES = [
    "llm_proof_v5_common.py",
    "llm_proof_v5_generate.py",
    "llm_proof_v5_collector.py",
    "llm_proof_v5_prompts.py",
    "llm_proof_v5_providers.py",
    "llm_proof_v5_runner.py",
    "llm_proof_v5_bridge.rb",
    "llm_proof_v5_summarize.py",
    "llm_proof_v5_freeze.py",
]
V4_REUSED_FILES = [
    "soundness_v4_collector.py",
    "run_plain_langgraph.py",
    "plain_tool_evidence.py",
    "independent_environment_labels.py",
    "local_proof_normalizer_v4_1.rb",
    "local_proof_normalizer_v4.rb",
    "local_proof_normalizer_v3.rb",
    "local_proof_normalizer_v2.rb",
    "local_proof_normalizer.rb",
    "schema_normalizer.rb",
    "schema_transforms.rb",
    "evidence_oracle_v4.rb",
    "evidence_oracle_v3.rb",
    "evidence_oracle_v2.rb",
    "evidence_oracle.rb",
    "gold_free_cascade_v4_1.rb",
    "gold_free_cascade_v4.rb",
]
PROTOCOL_FILES = [
    "protocol/scenario_specs.json",
    "protocol/splits.json",
    "protocol/glm_final_12.json",
    "protocol/model_matrix.json",
    "protocol/structure_validation.json",
    "analysis_plan.json",
]


def current_hashes(root: Path) -> dict[str, Any]:
    implementation = {name: sha256_file(CODE / name) for name in V5_FILES + V4_REUSED_FILES}
    protocol = {name: sha256_file(root / name) for name in PROTOCOL_FILES}
    combined = {
        "implementation_sha256": implementation,
        "protocol_sha256": protocol,
        "combined_protocol_sha256": __import__("hashlib").sha256(
            b"".join(name.encode() + b"\x00" + bytes.fromhex(protocol[name]) for name in sorted(protocol))
        ).hexdigest(),
    }
    return combined


def verify_prior_freeze(path: Path, root: Path) -> dict[str, Any]:
    frozen = read_json(path)
    current = current_hashes(root)
    mismatches = []
    for section in ("implementation_sha256", "protocol_sha256"):
        for name, expected in frozen.get(section, {}).items():
            if current[section].get(name) != expected:
                mismatches.append(f"{section}:{name}")
    if frozen.get("combined_protocol_sha256") != current["combined_protocol_sha256"]:
        mismatches.append("combined_protocol_sha256")
    if mismatches:
        raise ValueError(f"Prior freeze does not match current protocol/code: {mismatches}")
    return frozen


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["development", "rolling", "final"])
    parser.add_argument("--campaign-root", type=Path, default=CAMPAIGN_ROOT)
    parser.add_argument("--primary-run", type=Path, required=True, help="New v5 environment run for this stage")
    parser.add_argument("--replay-report", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    root = args.campaign_root
    output = args.output or root / "protocol" / f"{args.stage}_freeze.json"
    current = current_hashes(root)
    if args.verify:
        verify_prior_freeze(output, root)
        print(json.dumps({"verified": True, "freeze": str(output)}, sort_keys=True))
        return 0
    primary_validation = read_json(args.primary_run / "v5_validation.json")
    replay = read_json(args.replay_report)
    if not primary_validation.get("ok") or not replay.get("passed"):
        raise SystemExit("Environment primary/replay gates have not passed")
    expected_families = {"development": 18, "rolling": 24, "final": 24}[args.stage]
    if primary_validation.get("family_count") != expected_families:
        raise SystemExit(f"Wrong family count for {args.stage}: {primary_validation.get('family_count')}")
    if output.exists():
        raise SystemExit(f"Refusing to overwrite freeze: {output}")
    prior = None
    if args.stage in {"rolling", "final"}:
        prior_name = "development" if args.stage == "rolling" else "rolling"
        prior_path = root / "protocol" / f"{prior_name}_freeze.json"
        prior = verify_prior_freeze(prior_path, root)
    payload = {
        "protocol_version": PROTOCOL_VERSION,
        "stage": args.stage,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        **current,
        "primary_run": str(args.primary_run),
        "primary_v5_validation_sha256": sha256_file(args.primary_run / "v5_validation.json"),
        "replay_report": str(args.replay_report),
        "replay_report_sha256": sha256_file(args.replay_report),
        "prior_freeze": str(root / "protocol" / f"{prior_name}_freeze.json") if prior else None,
        "prior_freeze_sha256": sha256_file(root / "protocol" / f"{prior_name}_freeze.json") if prior else None,
        "real_model_execution_authorized": False,
        "final_sealed_unsealed": False,
        "gate_scope": "Protocol/code and independent environment replay only; fake tests and this freeze do not authorize a real model call",
        "old_final_repackaged": False,
        "icml_ready": False,
    }
    write_json(output, payload, overwrite=False)
    print(json.dumps({"freeze": str(output), "combined_protocol_sha256": payload["combined_protocol_sha256"], "real_model_execution_authorized": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
