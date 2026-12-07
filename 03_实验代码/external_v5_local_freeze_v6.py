#!/usr/bin/env python3
"""Freeze guided external local-spec generation and gold-free cascade configuration."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

CODE = Path(__file__).resolve().parent
CODE_FILES = (
    "external_v5_registry.py", "external_v5_chunking.py", "external_v5_annotation.py",
    "external_v5_blind_annotate_v5.py", "external_v5_guided_provider.py",
    "external_v5_oracle_v5.py", "external_v5_local_generate_v6.py",
    "llm_proof_v5_providers.py", "llm_proof_v5_common.py", "llm_proof_v5_prompts.py",
    "external_v5_local_freeze_v6.py",
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--direct-root", type=Path, required=True)
    parser.add_argument("--test-report", type=Path, required=True)
    parser.add_argument("--slot", choices=["A", "B"], required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--model-revision", required=True)
    parser.add_argument("--shard-count", type=int, default=4)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.shard_count <= 240:
        raise SystemExit("shard-count must be in 1..240")
    if args.output.exists():
        raise SystemExit(f"Refusing to overwrite freeze: {args.output}")
    test = json.loads(args.test_report.read_text())
    if not test.get("passed") or test.get("real_http_calls") != 0 or test.get("real_model_calls") != 0:
        raise SystemExit("Local-generation v6 freeze requires passing offline tests")
    direct_summary_path = args.direct_root / "summary.json"
    if not direct_summary_path.is_file():
        raise SystemExit("Local-generation v6 requires a revalidated direct summary")
    direct_summary = json.loads(direct_summary_path.read_text())
    if direct_summary.get("schema_version") != "external_v5_direct_revalidation_summary_v1":
        raise SystemExit("Local-generation v6 requires the direct revalidation gate")
    direct_shard_hashes = []
    for index in range(4):
        shard_summary = args.direct_root / f"shard_{index}" / "summary.json"
        if not shard_summary.is_file():
            raise SystemExit(f"Missing revalidated direct shard summary: {shard_summary}")
        direct_shard_hashes.append(sha256_file(shard_summary))
    freeze = {
        "schema_version": "external_v5_local_generation_freeze_v4",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "work_sha256": sha256_file(args.work), "test_report_sha256": sha256_file(args.test_report),
        "direct_revalidation_summary_sha256": sha256_file(direct_summary_path),
        "direct_shard_summary_sha256": direct_shard_hashes,
        "implementation_sha256": {name: sha256_file(CODE / name) for name in CODE_FILES},
        "slot": args.slot, "model": args.model, "model_revision": args.model_revision,
        "shard_count": args.shard_count, "max_chunk_bytes": 24_000,
        "local_spec_max_tokens": 4096, "temperature": 0.0, "seed": 20261124,
        "transport": "vllm_guided_json_schema",
        "reference_binding": "Per-call event_id enums plus programmatic ordinal/chunk hash binding; candidate warnings retained",
        "oracle": "Catalog-aware external operational chronology; failed real execution counts; no artifact-hash requirement",
        "cascade_rule": "Valid local proof first even when direct is unavailable; direct fallback only for invalid/unresolved local proof; never gold",
        "chronology_requirement": "Complete modification and real-test candidate catalogs plus unique submit/final boundary; selective omission is invalid",
        "real_http_calls_by_freezer": 0, "real_model_calls_by_freezer": 0,
        "execution_authorized_by_this_artifact": False,
        "gold_joined": False, "icml_ready": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as handle:
        json.dump(freeze, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    print(json.dumps({"freeze": str(args.output), "implementation_files": len(CODE_FILES), "shard_count": args.shard_count, "real_model_calls": 0}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
