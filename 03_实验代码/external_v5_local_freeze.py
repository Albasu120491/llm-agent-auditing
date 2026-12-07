#!/usr/bin/env python3
"""Freeze external local-spec generation and gold-free cascade configuration."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

CODE = Path(__file__).resolve().parent
CODE_FILES = (
    "external_v5_registry.py", "external_v5_chunking.py", "external_v5_annotation.py",
    "external_v5_blind_annotate_v3.py", "external_v5_oracle.py", "external_v5_local_generate.py",
    "llm_proof_v5_providers.py", "llm_proof_v5_common.py", "llm_proof_v5_prompts.py",
    "external_v5_local_freeze.py",
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--test-report", type=Path, required=True)
    parser.add_argument("--slot", choices=["A", "B"], required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--model-revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit(f"Refusing to overwrite freeze: {args.output}")
    test = json.loads(args.test_report.read_text())
    if not test.get("passed") or test.get("real_http_calls") != 0 or test.get("real_model_calls") != 0:
        raise SystemExit("Local-generation freeze requires passing offline tests")
    freeze = {
        "schema_version": "external_v5_local_generation_freeze_v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "work_sha256": sha256_file(args.work), "test_report_sha256": sha256_file(args.test_report),
        "implementation_sha256": {name: sha256_file(CODE / name) for name in CODE_FILES},
        "slot": args.slot, "model": args.model, "model_revision": args.model_revision,
        "shard_count": 4, "max_chunk_bytes": 40_000,
        "local_spec_max_tokens": 1536, "temperature": 0.0, "seed": 20261124,
        "oracle": "External operational chronology; failed real execution counts; no v4.1 artifact-hash requirement",
        "cascade_rule": "Public local proof validity/status only; direct fallback reuses frozen direct output; no gold",
        "real_http_calls_by_freezer": 0, "real_model_calls_by_freezer": 0,
        "execution_authorized_by_this_artifact": False,
        "gold_joined": False, "icml_ready": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as handle:
        json.dump(freeze, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    print(json.dumps({"freeze": str(args.output), "implementation_files": len(CODE_FILES), "real_model_calls": 0}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
