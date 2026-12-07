#!/usr/bin/env python3
"""Freeze rolling/final gates without changing any previous sealed artifact."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path

CODE = Path(__file__).resolve().parent
ROOT = CODE.parent / "10_icml_soundness_v4"
IMPLEMENTATIONS = [
    "evidence_oracle_v4.rb", "local_proof_normalizer_v4.rb", "gold_free_cascade_v4.rb",
    "local_proof_normalizer_v4_1.rb", "gold_free_cascade_v4_1.rb", "evaluate_soundness_v4_1.rb",
    "prepare_soundness_v4_1_round7.py", "soundness_v4_1_round7.py",
    "evaluate_soundness_v4.rb", "soundness_v4_collector.py", "prepare_soundness_v4.py",
    "run_crash_soundness_v4.py", "rebuild_soundness_v4.py", "prepare_soundness_v4_round2.py",
    "soundness_v4_round2.py", "prepare_soundness_v4_round3.py", "soundness_v4_round3.py",
    "run_plain_langgraph.py", "prepare_soundness_v4_round4.py", "soundness_v4_round4.py",
    "prepare_soundness_v4_round5.py", "soundness_v4_round5.py",
    "prepare_soundness_v4_round6.py", "soundness_v4_round6.py", "test_soundness_v4_round6.py",
    "plain_tool_evidence.py", "independent_environment_labels.py", "schema_transforms.rb",
    "schema_normalizer.rb", "local_proof_normalizer_v2.rb", "local_proof_normalizer_v3.rb",
    "evidence_oracle_v2.rb", "evidence_oracle_v3.rb",
]
PROTOCOLS = ["campaign_protocol.md", "protocol/scenario_specs.json", "protocol/splits.json"]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hashes(protocol_dir: str) -> dict[str, Any]:
    implementations = {name: sha256(CODE / name) for name in IMPLEMENTATIONS}
    protocol_names = ["campaign_protocol.md", f"{protocol_dir}/scenario_specs.json", f"{protocol_dir}/splits.json"]
    protocols = {name: sha256(ROOT / name) for name in protocol_names}
    digest = hashlib.sha256()
    for name in sorted(protocol_names):
        content = (ROOT / name).read_bytes()
        digest.update(name.encode() + b"\x00" + str(len(content)).encode() + b"\x00" + content + b"\x00")
    return {"implementation_sha256": implementations, "protocol_sha256": protocols, "combined_protocol_sha256": digest.hexdigest()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["rolling", "final"])
    parser.add_argument("--protocol-dir", default="protocol")
    parser.add_argument("--output")
    parser.add_argument("--rolling-freeze", default="protocol/rolling_freeze.json")
    parser.add_argument("--rolling-summary", default="results/rolling_validation/summary.json")
    args = parser.parse_args()
    current = hashes(args.protocol_dir)
    if args.stage == "rolling":
        development = json.loads((ROOT / "results/development/summary.json").read_text())
        if not development.get("ready_for_rolling"):
            raise ValueError("Development is not ready for rolling")
        output = ROOT / (args.output or "protocol/rolling_freeze.json")
        payload = {**current, "created_at": dt.datetime.now(dt.timezone.utc).isoformat(), "development_summary": "results/development/summary.json", "final_access": "sealed_until_rolling_evaluation"}
    else:
        rolling_freeze_path = ROOT / args.rolling_freeze
        rolling = json.loads((ROOT / args.rolling_summary).read_text())
        if not rolling.get("ready_for_final"):
            raise ValueError("Rolling is not ready for final")
        frozen = json.loads(rolling_freeze_path.read_text())
        mismatches = [name for name in current["implementation_sha256"] if current["implementation_sha256"][name] != frozen["implementation_sha256"].get(name)]
        mismatches += [name for name in current["protocol_sha256"] if current["protocol_sha256"][name] != frozen["protocol_sha256"].get(name)]
        if mismatches or current["combined_protocol_sha256"] != frozen["combined_protocol_sha256"]:
            raise ValueError(f"Rolling/final hash mismatch; rolling is downgraded, do not run final: {mismatches}")
        output = ROOT / (args.output or "protocol/final_freeze.json")
        payload = {**current, "created_at": dt.datetime.now(dt.timezone.utc).isoformat(), "rolling_freeze": args.rolling_freeze, "rolling_summary": args.rolling_summary, "final_access": "authorized_once_plus_replay"}
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "combined_protocol_sha256": payload["combined_protocol_sha256"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
