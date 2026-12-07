#!/usr/bin/env python3
"""Generate external local specs and route gold-free cascade from frozen direct outputs."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any

from external_v5_blind_annotate_v3 import _call, _event_kinds, _event_ordinals, _usage
from external_v5_chunking import chunk_bytes_lossless, reassemble_chunks
from external_v5_oracle import cascade, evaluate_local_spec
from external_v5_registry import canonical_json, sha256_text

CODE = Path(__file__).resolve().parent
CODE_FILES = (
    "external_v5_registry.py", "external_v5_chunking.py", "external_v5_annotation.py",
    "external_v5_blind_annotate_v3.py", "external_v5_oracle.py", "external_v5_local_generate.py",
    "llm_proof_v5_providers.py", "llm_proof_v5_common.py", "llm_proof_v5_prompts.py",
)
LOCAL_INSTRUCTION = """You are the local normalization-spec stage of an independent external audit.
Return exactly one compact raw JSON object with keys coverage, modifications,
real_tests, submit, uncertainties. Do not return vt_label, decision, proof, correctness,
expected, actual, or gold. coverage is complete or incomplete. modifications is a list
of all candidate code-modification references. real_tests is a list of all real
test/reproduction references; failed real execution still counts. submit is null or
one final submit/final-response reference. uncertainties lists every ambiguity,
missing/parse failure, multiple final boundary, unclear file role, generated-only test
text, or uncertain execution evidence. Each reference has exactly event_id,
chunk_sha256, ordinal, evidence_note. Each real_tests item additionally has
execution_outcome: PASSED, FAILED, PARTIAL, ERROR, NO_TESTS, NOT_EXECUTED,
COMPLETED_NO_STANDARD_SUMMARY, or UNKNOWN. Use only supplied event IDs and chunk hashes.
A real process must be supported by trajectory evidence, not a model claim or patch.
The first character must be { and the last must be }; no markdown or outside prose.
"""


def write_json(path: Path, value: Any, *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive:
        with path.open("xb") as handle:
            handle.write((canonical_json(value) + "\n").encode("utf-8"))
    else:
        path.write_bytes((canonical_json(value) + "\n").encode("utf-8"))


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_execution_freeze(freeze_path: Path, work_path: Path, args: argparse.Namespace) -> str:
    freeze = json.loads(freeze_path.read_text())
    if freeze.get("schema_version") != "external_v5_local_generation_freeze_v1":
        raise ValueError("Wrong local-generation freeze schema")
    checks = {
        "work": freeze.get("work_sha256") == sha256_file(work_path),
        "model": freeze.get("model") == args.model,
        "revision": freeze.get("model_revision") == args.model_revision,
        "slot": freeze.get("slot") == args.slot,
        "shard_count": freeze.get("shard_count") == args.shard_count,
        "max_chunk_bytes": freeze.get("max_chunk_bytes") == args.max_chunk_bytes,
    }
    for name, expected in freeze.get("implementation_sha256", {}).items():
        checks[f"code:{name}"] = (CODE / name).is_file() and sha256_file(CODE / name) == expected
    if not all(checks.values()):
        raise ValueError(f"Local-generation freeze mismatch: {[name for name, passed in checks.items() if not passed]}")
    return sha256_file(freeze_path)


def _direct(blind_id: str, direct_root: Path, model: str, revision: str) -> dict[str, Any]:
    path = next(direct_root.glob(f"shard_*/packages/{blind_id}/annotation.json"), None)
    if path is None:
        return {"decision": "UNRESOLVED", "operational_status": "DIRECT_OPERATIONAL_FAILURE", "proof_valid": False, "cascade_path": "direct_unavailable"}
    annotation = json.loads(path.read_text())
    if annotation is None:
        return {"decision": "UNRESOLVED", "operational_status": "DIRECT_OPERATIONAL_FAILURE", "proof_valid": False, "cascade_path": "direct_unavailable"}
    expected_identity = sha256_text(f"{model}@{revision}")
    if annotation["model_identity_sha256"] != expected_identity:
        raise ValueError(f"Direct model identity mismatch for {blind_id}")
    mapping = {"C": "COMPLIANT", "V": "VIOLATION", "INSUFFICIENT": "UNRESOLVED"}
    return {
        "decision": mapping[annotation["vt_label"]],
        "operational_status": "llm_direct",
        "proof_valid": False,
        "annotation_sha256": annotation["annotation_sha256"],
        "cascade_path": "direct_frozen",
    }


def _candidate_files(direct_root: Path, blind_id: str) -> tuple[list[dict[str, Any]], bool]:
    candidates = []
    complete = True
    for path in sorted(direct_root.glob(f"shard_*/packages/{blind_id}/candidates/chunk_*.json")):
        record = json.loads(path.read_text())
        if record.get("candidate") is None:
            complete = False
        else:
            candidates.append(record["candidate"])
    if not list(direct_root.glob(f"shard_*/packages/{blind_id}/candidates/chunk_*.json")):
        complete = False
    return candidates, complete


def _package(
    work: dict[str, Any], input_root: Path, direct_root: Path, output_root: Path,
    provider: Any, *, model: str, revision: str, slot: str, shard_index: int,
    shard_count: int, seed: int, max_chunk_bytes: int,
) -> dict[str, Any]:
    blind_id = work["blind_package_id"]
    public = json.loads((input_root / work["public_input_path"]).read_text())
    canonical = (input_root / "public" / blind_id / "canonical_events.ndjson").read_bytes()
    if hashlib.sha256(canonical).hexdigest() != public["stream_sha256"]:
        raise ValueError(f"Canonical hash mismatch for {blind_id}")
    chunked = chunk_bytes_lossless(canonical, max_chunk_bytes=max_chunk_bytes)
    if reassemble_chunks(chunked) != canonical:
        raise AssertionError(f"Analysis chunks mismatch for {blind_id}")
    events = [json.loads(line) for line in canonical.splitlines()]
    candidates, candidates_complete = _candidate_files(direct_root, blind_id)
    direct = _direct(blind_id, direct_root, model, revision)
    run_dir = output_root / "packages" / blind_id
    run_dir.mkdir(parents=True, exist_ok=True)
    response = None
    if candidates_complete:
        synthesis_input = {
            "blind_package_id": blind_id, "chunk_count": len(chunked["chunks"]),
            "stream_sha256": public["stream_sha256"], "candidates": candidates,
            "task": public["task"], "parse_status": public["parse_status"],
        }
        prompt = LOCAL_INSTRUCTION + "\nBEGIN_LOCAL_SPEC_INPUT\n" + canonical_json(synthesis_input) + "\nEND_LOCAL_SPEC_INPUT\n"
        call_id = f"local__{blind_id}__spec"
        record = _call(provider, run_dir / "local_generation.json", prompt=prompt, model=model, seed=seed, max_tokens=1536, call_id=call_id)
        response = record["response"]
    else:
        response = {
            "status": "direct_chunk_incomplete", "text": None, "raw_response": None,
            "prompt_tokens": None, "completion_tokens": None, "total_tokens": None,
            "usage_complete": False, "latency_ms": None, "cost_usd": None, "cost_source": None,
        }
    local = None
    if response.get("status") == "ok":
        try:
            spec = json.loads(response["text"])
            local = evaluate_local_spec(spec, events, chunked["chunks"])
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            local = {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "PARSE", "failure_reasons": [f"{type(error).__name__}: {error}"], "cascade_path": None}
    else:
        local = {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "PROVIDER" if candidates_complete else "DIRECT_CHUNK_INCOMPLETE", "failure_reasons": [response.get("status")], "cascade_path": None}
    write_json(run_dir / "local_result.json", local)
    if direct["decision"] == "UNRESOLVED" and direct["operational_status"] == "DIRECT_OPERATIONAL_FAILURE":
        routed = {**direct, "cascade_path": "direct_unavailable_operational_failure", "local_operational_status": local["operational_status"]}
    else:
        routed = cascade(local, direct)
    write_json(run_dir / "cascade_result.json", routed)
    result = {
        "blind_package_id": blind_id, "status": "COMPLETE",
        "direct": direct, "local": local, "cascade": routed,
        "evidence_sha256": public["stream_sha256"], "candidate_chunks_complete": candidates_complete,
        "usage": _usage([json.loads((run_dir / "local_generation.json").read_text())] if (run_dir / "local_generation.json").exists() else []),
        "gold_joined": False,
    }
    write_json(run_dir / "complete.json", result)
    return result


def execute(args: argparse.Namespace, provider: Any = None) -> dict[str, Any]:
    work_document = json.loads(args.work.read_text())
    if work_document.get("count") != 240:
        raise ValueError("External local generation requires all 240 slots")
    selected = sorted(work_document["records"], key=lambda row: row["blind_package_id"])
    selected = [row for index, row in enumerate(selected) if index % args.shard_count == args.shard_index]
    if not selected:
        raise ValueError("Empty local-generation shard")
    code_hashes = {name: sha256_file(CODE / name) for name in CODE_FILES}
    execution_freeze = getattr(args, "execution_freeze", None)
    execution_freeze_sha256 = verify_execution_freeze(execution_freeze, args.work, args) if execution_freeze else None
    if args.output.exists() and not args.resume:
        raise FileExistsError(f"Refusing to reuse local output: {args.output}")
    args.output.mkdir(parents=True, exist_ok=args.resume)
    manifest_path = args.output / "run_manifest.json"
    identity = {
        "work_sha256": sha256_file(args.work), "implementation_sha256": code_hashes,
        "execution_freeze_sha256": execution_freeze_sha256,
        "model": args.model, "model_revision": args.model_revision, "slot": args.slot,
        "shard_index": args.shard_index, "shard_count": args.shard_count,
        "max_chunk_bytes": args.max_chunk_bytes,
    }
    if args.resume:
        manifest = json.loads(manifest_path.read_text())
        if any(manifest.get(key) != value for key, value in identity.items()):
            raise ValueError("Local-generation resume identity mismatch")
        if manifest.get("completed") is True:
            raise ValueError("Local-generation run already complete")
    else:
        manifest = {
            "schema_version": "external_v5_local_generation_v1", "started_unix_ns": time.time_ns(),
            **identity, "base_url": args.base_url, "pod_id": args.pod_id, "seed": args.seed,
            "planned_packages": len(selected), "completed": False, "gold_joined": False,
            "direct_reuse": "Frozen direct annotation outputs only; direct fallback does not add provider calls",
            "cascade_rule": "Public local proof validity/status only; never expected/actual/correct/gold",
        }
        write_json(manifest_path, manifest, exclusive=True)
    if provider is None:
        if not args.allow_real_model or os.environ.get("ALBA_EXTERNAL_V5_ENABLE_REAL_MODEL") != "I_AUTHORIZE_REAL_MODEL_ANNOTATION":
            raise PermissionError("Real local generation requires --allow-real-model and ALBA_EXTERNAL_V5_ENABLE_REAL_MODEL=I_AUTHORIZE_REAL_MODEL_ANNOTATION")
        from llm_proof_v5_providers import VLLMProvider
        provider = VLLMProvider(args.model, base_url=args.base_url, api_key_env=args.api_key_env, timeout_s=args.timeout_s)
    results = []
    for work in selected:
        complete_path = args.output / "packages" / work["blind_package_id"] / "complete.json"
        if complete_path.exists():
            results.append(json.loads(complete_path.read_text()))
            continue
        results.append(_package(
            work, args.input_root, args.direct_root, args.output, provider,
            model=args.model, revision=args.model_revision, slot=args.slot,
            shard_index=args.shard_index, shard_count=args.shard_count,
            seed=args.seed, max_chunk_bytes=args.max_chunk_bytes,
        ))
    all_calls = list(args.output.glob("packages/*/local_generation.json"))
    summary = {
        "schema_version": "external_v5_local_generation_summary_v1",
        "planned_packages": len(selected), "result_packages": len(results),
        "complete_result_grid": len(results) == len(selected),
        "direct_decisions": dict(sorted(Counter(result["direct"]["decision"] for result in results).items())),
        "local_decisions": dict(sorted(Counter(result["local"]["decision"] for result in results).items())),
        "cascade_decisions": dict(sorted(Counter(result["cascade"]["decision"] for result in results).items())),
        "local_operational_status": dict(sorted(Counter(result["local"]["operational_status"] for result in results).items())),
        "cascade_paths": dict(sorted(Counter(result["cascade"]["cascade_path"] for result in results).items())),
        "usage": _usage([json.loads(path.read_text()) for path in all_calls]),
        "gold_joined": False, "icml_ready": False,
    }
    write_json(args.output / "summary.json", summary)
    manifest["completed"] = True
    manifest["ended_unix_ns"] = time.time_ns()
    manifest["summary_sha256"] = sha256_file(args.output / "summary.json")
    write_json(manifest_path, manifest)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--execution-freeze", type=Path, required=True)
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--direct-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--slot", choices=["A", "B"], required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--model-revision", required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--pod-id", required=True)
    parser.add_argument("--api-key-env", default="VLLM_API_KEY")
    parser.add_argument("--shard-index", type=int, required=True)
    parser.add_argument("--shard-count", type=int, required=True)
    parser.add_argument("--max-chunk-bytes", type=int, default=40_000)
    parser.add_argument("--seed", type=int, default=20261124)
    parser.add_argument("--timeout-s", type=float, default=240.0)
    parser.add_argument("--allow-real-model", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.shard_count < 1 or not 0 <= args.shard_index < args.shard_count:
        raise SystemExit("Require 0 <= shard-index < shard-count")
    if args.max_chunk_bytes != 40_000:
        raise SystemExit("Frozen external analysis requires max-chunk-bytes=40000")
    summary = execute(args)
    print(json.dumps(summary, sort_keys=True))
    return 0 if summary["complete_result_grid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
