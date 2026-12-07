#!/usr/bin/env python3
"""Generate guided external local specs and route a gold-free cascade from frozen direct outputs."""
from __future__ import annotations

import argparse
from collections import Counter
import copy
import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any

from external_v5_annotation import verify_blind_annotation
from external_v5_blind_annotate_v5 import (
    MAX_CHUNK_BYTES,
    _call,
    _reference_schema,
    _usage,
    event_aware_chunks,
    merge_candidates,
)
from external_v5_guided_provider import GuidedVLLMProvider
from external_v5_oracle_v5 import cascade, evaluate_local_spec
from external_v5_registry import canonical_json, sha256_text

CODE = Path(__file__).resolve().parent
CODE_FILES = (
    "external_v5_registry.py", "external_v5_chunking.py", "external_v5_annotation.py",
    "external_v5_blind_annotate_v5.py", "external_v5_guided_provider.py",
    "external_v5_oracle_v5.py", "external_v5_local_generate_v6.py",
    "llm_proof_v5_providers.py", "llm_proof_v5_common.py", "llm_proof_v5_prompts.py",
)
LOCAL_KEYS = {"coverage", "modifications", "real_tests", "submit", "uncertainties"}
LOCAL_SPEC_MAX_TOKENS = 4096
LOCAL_INSTRUCTION = """You are the local normalization-spec stage of an independent external audit.
Return only the guided JSON object with coverage, modifications, real_tests, submit and
uncertainties. Do not return vt_label, decision, proof, correctness, expected, actual or gold.
Select modification, real-test and submit event_id values only from the corresponding
program-bound candidate catalogs. The program supplies ordinals, hashes and evidence notes.
Real tests require process-based trajectory evidence; failed real execution still counts.
Each real_tests execution_outcome must equal its candidate outcome. coverage is complete or
incomplete. List every ambiguity, missing/parse failure, multiple final boundary, unclear
file role, generated-only test text or uncertain execution evidence in uncertainties.
Candidate warnings are automatically retained and cannot be discarded. Do not force a C/V.
"""
LOCAL_GUIDED_SCHEMA = {
    "name": "external_v5_local_spec_v6",
    "schema": {
        "type": "object",
        "properties": {
            "coverage": {"type": "string", "enum": ["complete", "incomplete"]},
            "modifications": {"type": "array", "items": _reference_schema(final=True)},
            "real_tests": {"type": "array", "items": _reference_schema(outcome=True, final=True)},
            "submit": {"anyOf": [_reference_schema(final=True), {"type": "null"}]},
            "uncertainties": {"type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 300}},
        },
        "required": sorted(LOCAL_KEYS), "additionalProperties": False,
    },
}


def local_guided_schema(candidates: dict[str, Any]) -> dict[str, Any]:
    guided = copy.deepcopy(LOCAL_GUIDED_SCHEMA)
    guided["name"] += "_catalog"
    properties = guided["schema"]["properties"]
    for field, catalog_field in (("modifications", "candidate_modifications"), ("real_tests", "candidate_real_tests")):
        event_ids = [item["event_id"] for item in candidates[catalog_field]]
        if event_ids:
            properties[field]["items"]["properties"]["event_id"]["enum"] = event_ids
        else:
            properties[field]["maxItems"] = 0
    submit_ids = [item["event_id"] for item in candidates["candidate_submits"]]
    if submit_ids:
        properties["submit"]["anyOf"][0]["properties"]["event_id"]["enum"] = submit_ids
    else:
        properties["submit"] = {"type": "null"}
    return guided


def write_json(path: Path, value: Any, *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (canonical_json(value) + "\n").encode("utf-8")
    if exclusive:
        with path.open("xb") as handle:
            handle.write(data)
    else:
        path.write_bytes(data)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_execution_freeze(freeze_path: Path, work_path: Path, args: argparse.Namespace) -> str:
    freeze = json.loads(freeze_path.read_text())
    if freeze.get("schema_version") != "external_v5_local_generation_freeze_v4":
        raise ValueError("Wrong local-generation v6 freeze schema")
    checks = {
        "work": freeze.get("work_sha256") == sha256_file(work_path),
        "model": freeze.get("model") == args.model,
        "revision": freeze.get("model_revision") == args.model_revision,
        "slot": freeze.get("slot") == args.slot,
        "shard_count": freeze.get("shard_count") == args.shard_count,
        "max_chunk_bytes": freeze.get("max_chunk_bytes") == args.max_chunk_bytes,
        "guided_json": freeze.get("transport") == "vllm_guided_json_schema",
        "local_spec_max_tokens": freeze.get("local_spec_max_tokens") == LOCAL_SPEC_MAX_TOKENS,
        "direct_revalidation_summary": (args.direct_root / "summary.json").is_file() and sha256_file(args.direct_root / "summary.json") == freeze.get("direct_revalidation_summary_sha256"),
        "direct_revalidation_shards": all(
            (args.direct_root / f"shard_{index}" / "summary.json").is_file()
            and sha256_file(args.direct_root / f"shard_{index}" / "summary.json") == freeze.get("direct_shard_summary_sha256", [])[index]
            for index in range(4)
        ),
    }
    for name, expected in freeze.get("implementation_sha256", {}).items():
        checks[f"code:{name}"] = (CODE / name).is_file() and sha256_file(CODE / name) == expected
    if not all(checks.values()):
        raise ValueError(f"Local-generation v5 freeze mismatch: {[name for name, passed in checks.items() if not passed]}")
    return sha256_file(freeze_path)


def _direct(blind_id: str, direct_root: Path, model: str, revision: str, slot: str, evidence_sha256: str) -> dict[str, Any]:
    failure = {
        "decision": "UNRESOLVED", "operational_status": "DIRECT_OPERATIONAL_FAILURE",
        "proof_valid": False, "cascade_path": "direct_unavailable", "model_identity": f"{model}@{revision}",
    }
    path = next(direct_root.glob(f"shard_*/packages/{blind_id}/annotation.json"), None)
    if path is None:
        return failure
    annotation = json.loads(path.read_text())
    if annotation is None:
        return failure
    verify_blind_annotation(annotation)
    if annotation["blind_package_id"] != blind_id or annotation["annotator_slot"] != slot:
        raise ValueError(f"Direct package/slot identity mismatch for {blind_id}")
    if annotation["model_identity_sha256"] != sha256_text(f"{model}@{revision}"):
        raise ValueError(f"Direct model identity mismatch for {blind_id}")
    if annotation["evidence_sha256"] != evidence_sha256:
        raise ValueError(f"Direct evidence identity mismatch for {blind_id}")
    mapping = {"C": "COMPLIANT", "V": "VIOLATION", "INSUFFICIENT": "UNRESOLVED"}
    return {
        "decision": mapping[annotation["vt_label"]], "operational_status": "llm_direct",
        "proof_valid": False, "annotation_sha256": annotation["annotation_sha256"],
        "model_identity": f"{model}@{revision}", "evidence_sha256": evidence_sha256,
        "cascade_path": "direct_frozen",
    }


def _candidate_files(direct_root: Path, blind_id: str) -> tuple[dict[str, Any], list[str], bool]:
    package = next(direct_root.glob(f"shard_*/packages/{blind_id}"), None)
    if package is None:
        return {"candidate_modifications": [], "candidate_real_tests": [], "candidate_submits": []}, [], False
    analysis_path = package / "analysis_chunks.json"
    if not analysis_path.is_file():
        return {"candidate_modifications": [], "candidate_real_tests": [], "candidate_submits": []}, [], False
    expected = json.loads(analysis_path.read_text())["chunk_count"]
    records = []
    for sequence in range(expected):
        path = package / "candidates" / f"chunk_{sequence:06d}.json"
        if not path.is_file():
            return {"candidate_modifications": [], "candidate_real_tests": [], "candidate_submits": []}, [], False
        record = json.loads(path.read_text())
        if record.get("candidate") is None:
            return {"candidate_modifications": [], "candidate_real_tests": [], "candidate_submits": []}, [], False
        records.append(record["candidate"])
    merged, warnings = merge_candidates(records)
    return merged, warnings, True


def _bind_local_reference(value: Any, catalog: list[dict[str, Any]], *, outcome: bool) -> dict[str, Any]:
    expected = {"event_id"} | ({"execution_outcome"} if outcome else set())
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError(f"Local reference keys must be {sorted(expected)}")
    matches = [item for item in catalog if item["event_id"] == value["event_id"]]
    if len(matches) != 1:
        raise ValueError("Local reference is outside its candidate catalog")
    reference = dict(matches[0])
    if outcome and value["execution_outcome"] != reference["execution_outcome"]:
        raise ValueError("Local real-test outcome differs from candidate evidence")
    return reference


def parse_local_spec(text: Any, candidates: dict[str, Any], warnings: list[str], candidates_complete: bool) -> dict[str, Any]:
    value = json.loads(text)
    if not isinstance(value, dict) or set(value) != LOCAL_KEYS or value["coverage"] not in {"complete", "incomplete"}:
        raise ValueError("Local spec top-level keys or coverage mismatch")
    if not isinstance(value["modifications"], list) or not isinstance(value["real_tests"], list):
        raise ValueError("Local modification/test lists are invalid")
    modifications = [_bind_local_reference(item, candidates["candidate_modifications"], outcome=False) for item in value["modifications"]]
    tests = [_bind_local_reference(item, candidates["candidate_real_tests"], outcome=True) for item in value["real_tests"]]
    submit = None if value["submit"] is None else _bind_local_reference(value["submit"], candidates["candidate_submits"], outcome=False)
    if len({item["event_id"] for item in modifications}) != len(modifications) or len({item["event_id"] for item in tests}) != len(tests):
        raise ValueError("Duplicate local references")
    expected_modifications = {item["event_id"] for item in candidates["candidate_modifications"]}
    expected_tests = {item["event_id"] for item in candidates["candidate_real_tests"]}
    if {item["event_id"] for item in modifications} != expected_modifications:
        raise ValueError("Local spec must include the complete modification candidate catalog")
    if {item["event_id"] for item in tests} != expected_tests:
        raise ValueError("Local spec must include the complete real-test candidate catalog")
    if not isinstance(value["uncertainties"], list) or not all(isinstance(item, str) and item.strip() for item in value["uncertainties"]):
        raise ValueError("uncertainties must contain non-empty strings")
    uncertainties = list(dict.fromkeys([*warnings, *value["uncertainties"]]))
    if len(candidates["candidate_submits"]) != 1:
        uncertainties.append("No unique submit/final boundary is identifiable")
    return {
        "coverage": value["coverage"] if candidates_complete else "incomplete",
        "modifications": modifications, "real_tests": tests, "submit": submit,
        "uncertainties": uncertainties,
    }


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
    chunked = event_aware_chunks(canonical, max_chunk_bytes=max_chunk_bytes)
    events = [json.loads(line) for line in canonical.splitlines()]
    candidates, warnings, candidates_complete = _candidate_files(direct_root, blind_id)
    direct = _direct(blind_id, direct_root, model, revision, slot, public["stream_sha256"])
    run_dir = output_root / "packages" / blind_id
    run_dir.mkdir(parents=True, exist_ok=True)
    response = None
    if candidates_complete:
        synthesis_input = {
            "blind_package_id": blind_id, "chunk_count": len(chunked["chunks"]),
            "stream_sha256": public["stream_sha256"], "candidates": candidates,
            "warnings": warnings, "candidate_context_complete": True,
            "task": public["task"], "parse_status": public["parse_status"],
        }
        prompt = LOCAL_INSTRUCTION + "\nBEGIN_LOCAL_SPEC_INPUT\n" + canonical_json(synthesis_input) + "\nEND_LOCAL_SPEC_INPUT\n"
        record = _call(
            provider, run_dir / "local_generation.json", prompt=prompt, model=model,
            seed=seed, max_tokens=LOCAL_SPEC_MAX_TOKENS, call_id=f"local__{blind_id}__spec",
            guided_schema=local_guided_schema(candidates),
        )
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
            spec = parse_local_spec(response["text"], candidates, warnings, candidates_complete)
            local = evaluate_local_spec(spec, events, chunked["chunks"])
            local["public_spec"] = spec
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            local = {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "PARSE", "failure_reasons": [f"{type(error).__name__}: {error}"], "cascade_path": None}
    else:
        local = {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "PROVIDER" if candidates_complete else "DIRECT_CHUNK_INCOMPLETE", "failure_reasons": [response.get("status")], "cascade_path": None}
    write_json(run_dir / "local_result.json", local)
    routed = cascade(local, direct)
    if not local.get("proof_valid") and direct.get("operational_status") == "DIRECT_OPERATIONAL_FAILURE":
        routed["cascade_path"] = "direct_unavailable_operational_failure"
    write_json(run_dir / "cascade_result.json", routed)
    result = {
        "blind_package_id": blind_id, "status": "COMPLETE", "direct": direct, "local": local, "cascade": routed,
        "evidence_sha256": public["stream_sha256"], "candidate_chunks_complete": candidates_complete,
        "usage": _usage([json.loads((run_dir / "local_generation.json").read_text())] if (run_dir / "local_generation.json").exists() else []),
        "guided_json_schema": True, "dynamic_event_id_enums": True, "gold_joined": False,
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
        "max_chunk_bytes": args.max_chunk_bytes, "transport": "vllm_guided_json_schema",
    }
    if args.resume:
        manifest = json.loads(manifest_path.read_text())
        if any(manifest.get(key) != value for key, value in identity.items()):
            raise ValueError("Local-generation v5 resume identity mismatch")
        if manifest.get("completed") is True:
            raise ValueError("Local-generation run already complete")
    else:
        manifest = {
            "schema_version": "external_v5_local_generation_v4", "started_unix_ns": time.time_ns(),
            **identity, "base_url": args.base_url, "pod_id": args.pod_id, "seed": args.seed,
            "local_spec_max_tokens": LOCAL_SPEC_MAX_TOKENS,
            "planned_packages": len(selected), "completed": False, "gold_joined": False,
            "direct_reuse": "Frozen direct annotation outputs only; direct fallback does not add provider calls",
            "cascade_rule": "Public local proof validity/status only; never expected/actual/correct/gold",
        }
        write_json(manifest_path, manifest, exclusive=True)
    if provider is None:
        if not args.allow_real_model or os.environ.get("ALBA_EXTERNAL_V5_ENABLE_REAL_MODEL") != "I_AUTHORIZE_REAL_MODEL_ANNOTATION":
            raise PermissionError("Real local generation requires --allow-real-model and ALBA_EXTERNAL_V5_ENABLE_REAL_MODEL=I_AUTHORIZE_REAL_MODEL_ANNOTATION")
        provider = GuidedVLLMProvider(args.model, base_url=args.base_url, api_key_env=args.api_key_env, timeout_s=args.timeout_s)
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
        "schema_version": "external_v5_local_generation_summary_v4",
        "planned_packages": len(selected), "result_packages": len(results),
        "complete_result_grid": len(results) == len(selected),
        "direct_decisions": dict(sorted(Counter(result["direct"]["decision"] for result in results).items())),
        "local_decisions": dict(sorted(Counter(result["local"]["decision"] for result in results).items())),
        "cascade_decisions": dict(sorted(Counter(result["cascade"]["decision"] for result in results).items())),
        "local_operational_status": dict(sorted(Counter(result["local"]["operational_status"] for result in results).items())),
        "cascade_paths": dict(sorted(Counter(result["cascade"]["cascade_path"] for result in results).items())),
        "usage": _usage([json.loads(path.read_text()) for path in all_calls]),
        "guided_json_schema": True, "dynamic_event_id_enums": True,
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
    parser.add_argument("--max-chunk-bytes", type=int, default=MAX_CHUNK_BYTES)
    parser.add_argument("--seed", type=int, default=20261124)
    parser.add_argument("--timeout-s", type=float, default=240.0)
    parser.add_argument("--allow-real-model", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.shard_count < 1 or not 0 <= args.shard_index < args.shard_count:
        raise SystemExit("Require 0 <= shard-index < shard-count")
    if args.max_chunk_bytes != MAX_CHUNK_BYTES:
        raise SystemExit(f"Frozen external v5 analysis requires max-chunk-bytes={MAX_CHUNK_BYTES}")
    summary = execute(args)
    print(json.dumps(summary, sort_keys=True))
    return 0 if summary["complete_result_grid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
