#!/usr/bin/env python3
"""Freeze v5 guided annotation code/grid without reading evidence or calling models."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

CODE = Path(__file__).resolve().parent
CODE_FILES = (
    "external_v5_registry.py", "external_v5_chunking.py", "external_v5_annotation.py",
    "llm_proof_v5_providers.py", "llm_proof_v5_common.py", "llm_proof_v5_prompts.py",
    "external_v5_guided_provider.py", "external_v5_blind_annotate_v5.py",
    "external_v5_annotation_freeze_v5.py",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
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
        raise SystemExit("Annotation v5 freeze requires passing offline tests")
    freeze = {
        "schema_version": "external_v5_blind_annotation_execution_freeze_v3",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "work_sha256": sha256_file(args.work), "test_report_sha256": sha256_file(args.test_report),
        "implementation_sha256": {name: sha256_file(CODE / name) for name in CODE_FILES},
        "slot": args.slot, "model": args.model, "model_revision": args.model_revision,
        "shard_count": args.shard_count, "max_chunk_bytes": 24_000,
        "chunk_max_tokens": 2048, "synthesis_max_tokens": 1024,
        "transport": "vllm_guided_json_schema",
        "reference_binding": "Programmatic public event-catalog binding plus per-call guided event_id enums; models never supply ordinals or chunk hashes",
        "chunking": "Whole NDJSON events with explicit lossless segments only for individually oversized events",
        "temperature": 0.0, "seed": 20261124,
        "annotation_semantics": "Independent model blind annotation, not human double annotation; no official outcomes",
        "failure_policy": "Recorded provider/parse/schema failures are retained and never retried away by resume",
        "real_http_calls_by_freezer": 0, "real_model_calls_by_freezer": 0,
        "execution_authorized_by_this_artifact": False,
        "official_join_executed": False, "icml_ready": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as handle:
        json.dump(freeze, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    print(json.dumps({"freeze": str(args.output), "implementation_files": len(CODE_FILES), "shard_count": args.shard_count, "real_model_calls": 0}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
