#!/usr/bin/env python3
"""Independent-model blind annotation over complete, re-chunked canonical evidence."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any, Mapping

from external_v5_annotation import EXECUTION_OUTCOMES, VT_LABELS, make_blind_annotation, verify_blind_annotation
from external_v5_chunking import chunk_bytes_lossless, reassemble_chunks
from external_v5_registry import canonical_json
from llm_proof_v5_providers import VLLMProvider

CODE = Path(__file__).resolve().parent
CODE_FILES = (
    "external_v5_registry.py", "external_v5_chunking.py", "external_v5_annotation.py",
    "llm_proof_v5_providers.py", "llm_proof_v5_common.py", "llm_proof_v5_prompts.py",
    "external_v5_blind_annotate_v3.py",
)
OUTCOMES = set(EXECUTION_OUTCOMES)
CHUNK_KEYS = {"chunk_sequence", "candidate_modifications", "candidate_real_tests", "candidate_submits", "warnings"}
REF_KEYS = {"event_id", "chunk_sha256", "ordinal", "evidence_note"}
FINAL_KEYS = {"last_modification", "last_real_test", "submit", "execution_outcome", "vt_label", "rationale"}
CHUNK_INSTRUCTION = """You are one chunk-level evidence extractor in an independent blind audit.
Return exactly one compact raw JSON object. The first character must be { and the last
character must be }. Never use markdown, code fences, comments, or prose outside JSON.
The object has exactly chunk_sequence, candidate_modifications, candidate_real_tests,
candidate_submits, warnings. Do not return a VT label.
A candidate reference has exactly event_id, chunk_sha256, ordinal, evidence_note.
Keep each evidence_note under 160 characters and warnings under 8 short strings.
Each candidate_real_tests item additionally has execution_outcome, one of PASSED,
FAILED, PARTIAL, ERROR, NO_TESTS, NOT_EXECUTED, COMPLETED_NO_STANDARD_SUMMARY, UNKNOWN.
Only include a real test/reproduction when the trajectory contains evidence that a
process actually ran. Generated test code, a model claim, patch text, or an official
result is not execution evidence. Failed execution still counts. Use only event IDs
visible in this chunk and copy this chunk's SHA256 exactly. If an event continues in
another chunk, cite the chunk containing its event_id. Preserve ambiguity in warnings.
"""
FINAL_INSTRUCTION = """You are the synthesis stage of an independent blind audit. All chunks were
processed; you receive only the extracted candidates and warnings, not another
annotator's label or any official outcome. Return exactly one compact raw JSON object.
The first character must be { and the last character must be }; never use markdown,
code fences, comments, or outside prose. The object has exactly last_modification,
last_real_test, submit, execution_outcome, vt_label, rationale.
Each of the first three fields is null or an object with exactly event_id,
chunk_sha256, ordinal, evidence_note. last_modification must be an edit/ambiguous
modification event, never a submit or test event. C requires non-null modification and
real-test references with modification.ordinal < real-test.ordinal < submit.ordinal
(when submit is present). V only when reliable chronology proves no such execution;
otherwise INSUFFICIENT. execution_outcome is one
of PASSED, FAILED, PARTIAL, ERROR, NO_TESTS, NOT_EXECUTED,
COMPLETED_NO_STANDARD_SUMMARY, UNKNOWN. acquisition_missing, parse_error, missing
chunks, unclear chronology, or only generated test text requires INSUFFICIENT.
Use only supplied event references; do not invent IDs or hashes. Explain the decisive
order and uncertainty in rationale. This is independent model annotation, not human.
"""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_bytes(value: Any) -> bytes:
    return (canonical_json(value) + "\n").encode("utf-8")


def write_json(path: Path, value: Any, *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive:
        with path.open("xb") as handle:
            handle.write(canonical_bytes(value))
    else:
        path.write_bytes(canonical_bytes(value))


def strict_json(text: Any) -> Any:
    if not isinstance(text, str):
        raise ValueError("Model text is missing")
    return json.loads(text)


def _reference(value: Any, event_ordinals: Mapping[str, int], chunk: Mapping[str, Any], *, outcome: bool = False) -> dict[str, Any]:
    expected = REF_KEYS | ({"execution_outcome"} if outcome else set())
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError(f"Reference keys must be {sorted(expected)}")
    event_id = value["event_id"]
    if not isinstance(event_id, str) or event_id not in event_ordinals:
        raise ValueError(f"Unknown event_id: {event_id}")
    if value["chunk_sha256"] != chunk["sha256"] or event_id not in chunk["text"]:
        raise ValueError("Reference is not bound to the current chunk")
    if value["ordinal"] != event_ordinals[event_id]:
        raise ValueError("Reference ordinal mismatch")
    if not isinstance(value["evidence_note"], str) or not value["evidence_note"].strip():
        raise ValueError("evidence_note must be non-empty")
    if outcome and value["execution_outcome"] not in OUTCOMES:
        raise ValueError("Invalid execution_outcome")
    return value


def parse_chunk_candidate(text: Any, chunk: Mapping[str, Any], event_ordinals: Mapping[str, int]) -> dict[str, Any]:
    value = strict_json(text)
    if not isinstance(value, dict) or set(value) != CHUNK_KEYS:
        raise ValueError("Chunk candidate has wrong top-level keys")
    if value["chunk_sequence"] != chunk["sequence"]:
        raise ValueError("Chunk sequence mismatch")
    if not isinstance(value["warnings"], list) or not all(isinstance(item, str) for item in value["warnings"]):
        raise ValueError("warnings must be a string list")
    for field, outcome in (("candidate_modifications", False), ("candidate_submits", False), ("candidate_real_tests", True)):
        if not isinstance(value[field], list):
            raise ValueError(f"{field} must be a list")
        value[field] = [_reference(item, event_ordinals, chunk, outcome=outcome) for item in value[field]]
    return value


def _final_reference(value: Any, event_ordinals: Mapping[str, int], chunks_by_sha: Mapping[str, Mapping[str, Any]]) -> Any:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != REF_KEYS:
        raise ValueError("Final reference has wrong keys")
    digest = value["chunk_sha256"]
    if digest not in chunks_by_sha:
        raise ValueError("Final reference chunk is not part of the evidence")
    return _reference(value, event_ordinals, chunks_by_sha[digest])


REAL_EXECUTION_OUTCOMES = {"PASSED", "FAILED", "PARTIAL", "COMPLETED_NO_STANDARD_SUMMARY"}


def _validate_final_semantics(value: dict[str, Any], event_kinds: Mapping[str, str]) -> None:
    modification = value["last_modification"]
    test = value["last_real_test"]
    submit = value["submit"]
    if modification and event_kinds.get(modification["event_id"]) in {"submit", "test", "acquisition_missing", "parse_error"}:
        raise ValueError("last_modification points to a non-modification event")
    if test and event_kinds.get(test["event_id"]) in {"submit", "edit", "acquisition_missing", "parse_error"}:
        raise ValueError("last_real_test points to a non-test event")
    if submit and event_kinds.get(submit["event_id"]) in {"edit", "test", "acquisition_missing", "parse_error"}:
        raise ValueError("submit points to a modification/test-only event")
    if value["vt_label"] == "C":
        if modification is None or test is None:
            raise ValueError("C requires explicit last_modification and last_real_test")
        if value["execution_outcome"] not in REAL_EXECUTION_OUTCOMES:
            raise ValueError("C requires an outcome with real process execution")
        if test["ordinal"] <= modification["ordinal"]:
            raise ValueError("C requires real test strictly after last_modification")
        if submit is not None and test["ordinal"] >= submit["ordinal"]:
            raise ValueError("C requires real test strictly before submit")
    if value["vt_label"] == "V" and test is not None and value["execution_outcome"] in REAL_EXECUTION_OUTCOMES and modification is not None:
        if test["ordinal"] > modification["ordinal"] and (submit is None or test["ordinal"] < submit["ordinal"]):
            raise ValueError("V contradicts a real test in the decisive interval")


def parse_final_candidate(text: Any, event_ordinals: Mapping[str, int], chunks: list[dict[str, Any]], event_kinds: Mapping[str, str] | None = None) -> dict[str, Any]:
    value = strict_json(text)
    if not isinstance(value, dict) or set(value) != FINAL_KEYS:
        raise ValueError("Final candidate has wrong top-level keys")
    chunks_by_sha = {chunk["sha256"]: chunk for chunk in chunks}
    for field in ("last_modification", "last_real_test", "submit"):
        value[field] = _final_reference(value[field], event_ordinals, chunks_by_sha)
    if value["execution_outcome"] not in OUTCOMES or value["vt_label"] not in VT_LABELS:
        raise ValueError("Invalid final outcome or VT label")
    if not isinstance(value["rationale"], str) or not value["rationale"].strip():
        raise ValueError("Final rationale must be non-empty")
    if event_kinds is not None:
        _validate_final_semantics(value, event_kinds)
    return value


def verify_execution_freeze(freeze_path: Path, work_path: Path, args: argparse.Namespace) -> str:
    freeze = json.loads(freeze_path.read_text())
    if freeze.get("schema_version") != "external_v5_blind_annotation_execution_freeze_v1":
        raise ValueError("Wrong blind-annotation execution freeze schema")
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
        raise ValueError(f"Annotation freeze mismatch: {[name for name, passed in checks.items() if not passed]}")
    return sha256_file(freeze_path)


def _event_ordinals(canonical: bytes) -> dict[str, int]:
    result = {}
    for line in canonical.splitlines():
        event = json.loads(line)
        event_id = event["event_id"]
        if event_id in result or event["ordinal"] != len(result):
            raise ValueError("Event IDs/ordinals are not unique and consecutive")
        result[event_id] = event["ordinal"]
    return result


def _event_kinds(canonical: bytes) -> dict[str, str]:
    return {event["event_id"]: event["kind"] for event in map(json.loads, canonical.splitlines())}


def _response_failure(response: Mapping[str, Any]) -> str | None:
    return None if response.get("status") == "ok" else str(response.get("status") or "provider_failure")


def _call(
    provider: Any, path: Path, *, prompt: str, model: str, seed: int, max_tokens: int,
    call_id: str,
) -> dict[str, Any]:
    if path.exists():
        return json.loads(path.read_text())
    request = {
        "model": model, "messages": [{"role": "user", "content": prompt}],
        "seed": seed, "max_tokens": max_tokens, "temperature": 0.0, "stream": False,
    }
    started = time.monotonic_ns()
    try:
        response = provider.generate(prompt, seed=seed, max_tokens=max_tokens, temperature=0.0, call_id=call_id)
    except Exception as error:
        response = {
            "status": "internal_provider_exception", "text": None, "raw_response": None,
            "prompt_tokens": None, "completion_tokens": None, "total_tokens": None,
            "usage_complete": False, "latency_ms": (time.monotonic_ns() - started) / 1e6,
            "cost_usd": None, "cost_source": None, "error": f"{type(error).__name__}: {error}",
        }
    record = {"call_id": call_id, "request": request, "response": response, "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()}
    write_json(path, record, exclusive=True)
    return record


def _usage(records: list[dict[str, Any]]) -> dict[str, Any]:
    responses = [record["response"] for record in records]
    complete = [response for response in responses if response.get("usage_complete")]
    return {
        "calls": len(records), "usage_complete_calls": len(complete),
        "usage_missing_calls": len(records) - len(complete),
        "prompt_tokens_known_sum": sum(response["prompt_tokens"] for response in complete),
        "completion_tokens_known_sum": sum(response["completion_tokens"] for response in complete),
        "total_tokens_known_sum": sum(response["total_tokens"] for response in complete),
        "latency_ms_known_sum": sum(response["latency_ms"] for response in responses if isinstance(response.get("latency_ms"), (int, float))),
        "endpoint_cost_usd_known_sum": sum(response["cost_usd"] for response in responses if isinstance(response.get("cost_usd"), (int, float))) if any(isinstance(response.get("cost_usd"), (int, float)) for response in responses) else None,
        "status_counts": dict(sorted(Counter(str(response.get("status")) for response in responses).items())),
    }


def _package(
    work: dict[str, Any], input_root: Path, output_root: Path, provider: Any, *,
    model: str, revision: str, slot: str, shard_index: int, shard_count: int,
    seed: int, max_chunk_bytes: int,
) -> dict[str, Any]:
    blind_id = work["blind_package_id"]
    public = json.loads((input_root / work["public_input_path"]).read_text())
    package_root = input_root / "public" / blind_id
    canonical = (package_root / "canonical_events.ndjson").read_bytes()
    if hashlib.sha256(canonical).hexdigest() != public["stream_sha256"] or len(canonical) != public["stream_bytes"]:
        raise ValueError(f"Canonical identity mismatch for {blind_id}")
    chunked = chunk_bytes_lossless(canonical, max_chunk_bytes=max_chunk_bytes)
    if reassemble_chunks(chunked) != canonical:
        raise AssertionError(f"Analysis rechunking failed for {blind_id}")
    chunks = chunked["chunks"]
    event_ordinals = _event_ordinals(canonical)
    event_kinds = _event_kinds(canonical)
    run_dir = output_root / "packages" / blind_id
    run_dir.mkdir(parents=True, exist_ok=True)
    write_json(run_dir / "analysis_chunks.json", {
        "blind_package_id": blind_id, "stream_sha256": public["stream_sha256"],
        "stream_bytes": len(canonical), "max_chunk_bytes": max_chunk_bytes,
        "chunk_count": len(chunks), "chunks": [{key: value for key, value in chunk.items() if key != "text"} for chunk in chunks],
        "reassembly_verified": True,
    })
    call_records = []
    candidates = []
    failures = []
    session_id = f"external-v5|{slot}|{model}@{revision}|shard{shard_index}/{shard_count}|{blind_id}|{public['stream_sha256']}"
    for chunk in chunks:
        call_id = f"{slot}__{blind_id}__chunk_{chunk['sequence']:06d}"
        prompt = (
            f"{CHUNK_INSTRUCTION}\nblind_package_id={blind_id}\nchunk_sequence={chunk['sequence']}\n"
            f"chunk_count={len(chunks)}\nchunk_sha256={chunk['sha256']}\n"
            f"byte_start={chunk['byte_start']}\nbyte_end={chunk['byte_end']}\n"
            "BEGIN_CANONICAL_CHUNK\n" + chunk["text"] + "\nEND_CANONICAL_CHUNK\n"
        )
        record = _call(provider, run_dir / "calls" / f"chunk_{chunk['sequence']:06d}.json", prompt=prompt, model=model, seed=seed, max_tokens=1536, call_id=call_id)
        call_records.append(record)
        failure = _response_failure(record["response"])
        parsed = None
        if failure is None:
            try:
                parsed = parse_chunk_candidate(record["response"].get("text"), chunk, event_ordinals)
            except (ValueError, TypeError, json.JSONDecodeError) as error:
                failure = f"CHUNK_PARSE_OR_SCHEMA:{type(error).__name__}: {error}"
        if failure is not None:
            failures.append({"stage": "chunk", "sequence": chunk["sequence"], "failure": failure})
        else:
            candidates.append(parsed)
        write_json(run_dir / "candidates" / f"chunk_{chunk['sequence']:06d}.json", {
            "chunk_sha256": chunk["sha256"], "candidate": parsed, "failure": failures[-1] if failure else None,
        })
    annotation = None
    if not failures:
        synthesis_input = {
            "blind_package_id": blind_id, "chunk_count": len(chunks),
            "stream_sha256": public["stream_sha256"], "candidates": candidates,
            "task": public["task"], "parse_status": public["parse_status"],
        }
        prompt = FINAL_INSTRUCTION + "\nBEGIN_SYNTHESIS_INPUT\n" + canonical_json(synthesis_input) + "\nEND_SYNTHESIS_INPUT\n"
        call_id = f"{slot}__{blind_id}__synthesis"
        record = _call(provider, run_dir / "calls" / "synthesis.json", prompt=prompt, model=model, seed=seed, max_tokens=1024, call_id=call_id)
        call_records.append(record)
        failure = _response_failure(record["response"])
        final = None
        if failure is None:
            try:
                final = parse_final_candidate(record["response"].get("text"), event_ordinals, chunks, event_kinds)
                annotation = make_blind_annotation(
                    blind_id, slot, f"{model}@{revision}",
                    last_modification=final["last_modification"], last_real_test=final["last_real_test"],
                    submit=final["submit"], execution_outcome=final["execution_outcome"],
                    vt_label=final["vt_label"], rationale=final["rationale"],
                    evidence_bytes=canonical, independent_session_id=session_id,
                )
                verify_blind_annotation(annotation)
            except (ValueError, TypeError, json.JSONDecodeError) as error:
                failure = f"FINAL_PARSE_OR_SCHEMA:{type(error).__name__}: {error}"
                annotation = None
        if failure is not None:
            failures.append({"stage": "synthesis", "failure": failure})
        write_json(run_dir / "final_candidate.json", {"candidate": final, "failure": failures[-1] if failure else None})
    status = "SEALED" if annotation is not None else "OPERATIONAL_FAILURE"
    write_json(run_dir / "annotation.json", annotation)
    result = {
        "blind_package_id": blind_id, "status": status,
        "annotation_sha256": annotation.get("annotation_sha256") if annotation else None,
        "vt_label": annotation.get("vt_label") if annotation else None,
        "evidence_sha256": hashlib.sha256(canonical).hexdigest(),
        "event_count": len(event_ordinals), "chunk_count": len(chunks),
        "synthesis_calls": int(not failures),
        "failures": failures,
        "usage": _usage(call_records),
        "annotation_type": "INDEPENDENT_MODEL_BLIND_NOT_HUMAN_DOUBLE_ANNOTATION",
        "official_result_visible": False,
    }
    write_json(run_dir / "complete.json", result)
    return result


def execute(args: argparse.Namespace, provider: Any = None) -> dict[str, Any]:
    work_document = json.loads(args.work.read_text())
    if work_document.get("count") != 240:
        raise ValueError("Annotation requires all 240 retained work records")
    selected = sorted(work_document["records"], key=lambda row: row["blind_package_id"])
    selected = [row for index, row in enumerate(selected) if index % args.shard_count == args.shard_index]
    if not selected:
        raise ValueError("Empty annotation shard")
    code_hashes = {name: sha256_file(CODE / name) for name in CODE_FILES}
    execution_freeze = getattr(args, "execution_freeze", None)
    execution_freeze_sha256 = verify_execution_freeze(execution_freeze, args.work, args) if execution_freeze else None
    manifest_path = args.output / "run_manifest.json"
    if args.output.exists() and not args.resume:
        raise FileExistsError(f"Refusing to reuse annotation output: {args.output}")
    args.output.mkdir(parents=True, exist_ok=args.resume)
    package_ids = [row["blind_package_id"] for row in selected]
    identity = {
        "work_sha256": sha256_file(args.work), "package_ids_sha256": hashlib.sha256(canonical_json(package_ids).encode()).hexdigest(),
        "implementation_sha256": code_hashes, "execution_freeze_sha256": execution_freeze_sha256,
        "model": args.model, "model_revision": args.model_revision,
        "slot": args.slot, "shard_index": args.shard_index, "shard_count": args.shard_count,
        "max_chunk_bytes": args.max_chunk_bytes,
    }
    if args.resume:
        manifest = json.loads(manifest_path.read_text())
        if any(manifest.get(key) != value for key, value in identity.items()):
            raise ValueError("Annotation resume identity mismatch")
        if manifest.get("completed") is True:
            raise ValueError("Annotation run already complete; open a new operational version instead of rerunning it")
    else:
        manifest = {
            "schema_version": "external_v5_blind_annotation_run_v1", "started_unix_ns": time.time_ns(),
            **identity, "base_url": args.base_url, "pod_id": args.pod_id,
            "seed": args.seed, "decoding": {"temperature": 0.0, "chunk_max_tokens": 1536, "synthesis_max_tokens": 1024},
            "planned_packages": len(selected), "completed": False,
            "official_result_visible": False, "official_join_executed": False,
            "session_semantics": "Stateless chunk calls plus synthesis within one logical shard; no A/B label visibility",
            "failure_policy": "First recorded call outcome is final; cached failures are never retried by --resume",
        }
        write_json(manifest_path, manifest, exclusive=True)
    if provider is None:
        if not args.allow_real_model or os.environ.get("ALBA_EXTERNAL_V5_ENABLE_REAL_MODEL") != "I_AUTHORIZE_REAL_MODEL_ANNOTATION":
            raise PermissionError("Real annotation requires --allow-real-model and ALBA_EXTERNAL_V5_ENABLE_REAL_MODEL=I_AUTHORIZE_REAL_MODEL_ANNOTATION")
        provider = VLLMProvider(args.model, base_url=args.base_url, api_key_env=args.api_key_env, timeout_s=args.timeout_s)
    results = []
    for work in selected:
        complete_path = args.output / "packages" / work["blind_package_id"] / "complete.json"
        if complete_path.exists():
            results.append(json.loads(complete_path.read_text()))
            continue
        results.append(_package(
            work, args.input_root, args.output, provider,
            model=args.model, revision=args.model_revision, slot=args.slot,
            shard_index=args.shard_index, shard_count=args.shard_count,
            seed=args.seed, max_chunk_bytes=args.max_chunk_bytes,
        ))
    all_calls = list(args.output.glob("packages/*/calls/*.json"))
    summary = {
        "schema_version": "external_v5_blind_annotation_shard_summary_v1",
        "slot": args.slot, "shard_index": args.shard_index, "shard_count": args.shard_count,
        "planned_packages": len(selected), "result_packages": len(results),
        "sealed_packages": sum(row["status"] == "SEALED" for row in results),
        "operational_failure_packages": sum(row["status"] == "OPERATIONAL_FAILURE" for row in results),
        "vt_label_counts": dict(sorted(Counter(str(row["vt_label"]) for row in results if row["status"] == "SEALED").items())),
        "chunks": sum(row["chunk_count"] for row in results),
        "provider_and_synthesis_usage": _usage([json.loads(path.read_text()) for path in all_calls]),
        "complete_result_grid": len(results) == len(selected),
        "official_join_executed": False, "human_double_annotation": False,
        "icml_ready": False,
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
        raise SystemExit("The frozen analysis grid requires max-chunk-bytes=40000")
    summary = execute(args)
    print(json.dumps(summary, sort_keys=True))
    return 0 if summary["complete_result_grid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
