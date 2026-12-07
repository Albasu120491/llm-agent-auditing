#!/usr/bin/env python3
"""Freeze, without unsealing, the already generated v5 sealed-final protocol."""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

from llm_proof_v5_common import CAMPAIGN_ROOT, PROTOCOL_VERSION, read_json, sha256_file, write_json
from llm_proof_v5_freeze import current_hashes, verify_prior_freeze


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign-root", type=Path, default=CAMPAIGN_ROOT)
    parser.add_argument("--rolling-primary-run", type=Path, required=True)
    parser.add_argument("--rolling-replay-report", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    root = args.campaign_root
    output = args.output or root / "protocol" / "final_freeze.json"
    if args.verify:
        verify_prior_freeze(output, root)
        frozen = read_json(output)
        if frozen.get("final_collection_or_scoring_executed") is not False:
            raise ValueError("Final freeze sealed-state marker is invalid")
        print(json.dumps({"verified": True, "freeze": str(output), "sealed_final_unsealed": False}, sort_keys=True))
        return 0
    rolling_freeze = root / "protocol" / "rolling_freeze.json"
    verify_prior_freeze(rolling_freeze, root)
    validation = read_json(args.rolling_primary_run / "v5_validation.json")
    replay = read_json(args.rolling_replay_report)
    if not validation.get("ok") or validation.get("family_count") != 24 or not replay.get("passed"):
        raise SystemExit("Rolling environment/freeze gate has not passed")
    public = read_json(args.rolling_primary_run / "input" / "packages.json")
    if not public or any(package.get("split") != "rolling_validation" for package in public):
        raise SystemExit("Final freeze requires rolling, never final, public inputs")
    for relative in ("results/final_environment", "results/final_sealed", "results/qwen_final", "results/glm_final"):
        if (root / relative).exists():
            raise SystemExit(f"Final result path already exists; refusing to redefine sealed final: {root / relative}")
    if output.exists():
        raise SystemExit(f"Refusing to overwrite final freeze: {output}")
    specs = read_json(root / "protocol" / "scenario_specs.json")
    final_families = [family["family_id"] for family in specs["families"] if family["split"] == "final_sealed"]
    if len(final_families) != 24:
        raise SystemExit("Expected 24 generated sealed-final families")
    payload = {
        "protocol_version": PROTOCOL_VERSION,
        "stage": "final",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        **current_hashes(root),
        "rolling_freeze": str(rolling_freeze),
        "rolling_freeze_sha256": sha256_file(rolling_freeze),
        "rolling_primary_run": str(args.rolling_primary_run),
        "rolling_primary_v5_validation_sha256": sha256_file(args.rolling_primary_run / "v5_validation.json"),
        "rolling_replay_report": str(args.rolling_replay_report),
        "rolling_replay_report_sha256": sha256_file(args.rolling_replay_report),
        "final_family_ids": final_families,
        "glm_subset_sha256": sha256_file(root / "protocol" / "glm_final_12.json"),
        "final_freeze_generator_sha256": sha256_file(__file__),
        "final_collection_or_scoring_executed": False,
        "final_sealed_unsealed": False,
        "real_model_execution_authorized": False,
        "final_access": "Sealed. A later explicit runner authorization must verify this freeze; this artifact does not authorize execution.",
        "old_final_repackaged": False,
        "icml_ready": False,
    }
    write_json(output, payload, overwrite=False)
    print(json.dumps({"freeze": str(output), "final_families": 24, "final_collection_or_scoring_executed": False, "sealed_final_unsealed": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
