#!/usr/bin/env python3
"""Guided independent-model blind annotation with programmatic evidence binding."""
from __future__ import annotations

import argparse
import copy
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any, Mapping

from external_v5_annotation import EXECUTION_OUTCOMES, VT_LABELS, make_blind_annotation, verify_blind_annotation
from external_v5_chunking import chunk_bytes_lossless
from external_v5_guided_provider import GuidedVLLMProvider
from external_v5_registry import canonical_json

CODE = Path(__file__).resolve().parent
CODE_FILES = (
    "external_v5_registry.py", "external_v5_chunking.py", "external_v5_annotation.py",
    "llm_proof_v5_providers.py", "llm_proof_v5_common.py", "llm_proof_v5_prompts.py",
    "external_v5_guided_provider.py", "external_v5_blind_annotate_v5.py",
)
OUTCOMES = set(EXECUTION_OUTCOMES)
REAL_EXECUTION_OUTCOMES = {"PASSED", "FAILED", "PARTIAL", "COMPLETED_NO_STANDARD_SUMMARY"}
CHUNK_KEYS = {"chunk_sequence", "candidate_modifications", "candidate_real_tests", "candidate_submits", "warnings"}
FINAL_KEYS = {"last_modification", "last_real_test", "submit", "execution_outcome", "vt_label", "rationale"}
CHUNK_MAX_TOKENS = 2048
SYNTHESIS_MAX_TOKENS = 1024
MAX_CHUNK_BYTES = 24_000

CHUNK_INSTRUCTION = """You are one chunk-level evidence extractor in an independent blind audit.
Return only the guided JSON object. Identify code modifications, real process-based
test/reproduction executions, and submit/final boundaries visible in this chunk.
Generated test code, a model claim, patch text, or an official result is not real
execution. Failed execution still counts. Use only event_id values in the supplied
EVENT_CATALOG. Do not invent or copy ordinals or chunk hashes: the audit program binds
those fields. Some chunks contain a partial oversized event; its catalog identity is
authoritative, but mark uncertain outcomes UNKNOWN and preserve ambiguity in warnings.
Each candidate_real_tests item has execution_outcome: PASSED, FAILED, PARTIAL, ERROR,
NO_TESTS, NOT_EXECUTED, COMPLETED_NO_STANDARD_SUMMARY, or UNKNOWN. Keep each
evidence_note under 160 characters and use at most 8 short warnings. Do not assign C/V.
"""
FINAL_INSTRUCTION = """You are the synthesis stage of an independent blind audit. All chunks were
processed without operational failure. You receive the complete program-bound candidate
catalog, event kinds/ordinals, and warnings, not another annotator or official outcome.
Return only the guided JSON object. last_modification, last_real_test and submit are null
or an object containing only event_id selected from the corresponding candidate list.
The program supplies ordinals, hashes and evidence notes. C requires a modification and a
real test with modification.ordinal < real_test.ordinal < submit.ordinal (when submit is
present). V only when reliable chronology proves no such execution; otherwise
INSUFFICIENT. Generated text is not execution; failed real execution counts. The final
execution_outcome must equal the selected real-test candidate outcome. acquisition_missing,
parse_error, unclear chronology, or conflicting evidence requires INSUFFICIENT. Explain the
decisive order and uncertainty. This is independent model annotation, not human annotation.
"""


def _reference_schema(*, outcome: bool = False, final: bool = False) -> dict[str, Any]:
    properties: dict[str, Any] = {"event_id": {"type": "string", "minLength": 1}}
    required = ["event_id"]
    if not final:
        properties["evidence_note"] = {"type": "string", "minLength": 1, "maxLength": 160}
        required.append("evidence_note")
    if outcome:
        properties["execution_outcome"] = {"type": "string", "enum": list(EXECUTION_OUTCOMES)}
        required.append("execution_outcome")
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


CHUNK_GUIDED_SCHEMA = {
    "name": "external_v5_chunk_candidates_v5",
    "schema": {
        "type": "object",
        "properties": {
            "chunk_sequence": {"type": "integer", "minimum": 0},
            "candidate_modifications": {"type": "array", "items": _reference_schema()},
            "candidate_real_tests": {"type": "array", "items": _reference_schema(outcome=True)},
            "candidate_submits": {"type": "array", "items": _reference_schema()},
            "warnings": {"type": "array", "maxItems": 8, "items": {"type": "string", "maxLength": 200}},
        },
        "required": sorted(CHUNK_KEYS),
        "additionalProperties": False,
    },
}
FINAL_GUIDED_SCHEMA = {
    "name": "external_v5_final_annotation_v5",
    "schema": {
        "type": "object",
        "properties": {
            "last_modification": {"anyOf": [_reference_schema(final=True), {"type": "null"}]},
            "last_real_test": {"anyOf": [_reference_schema(final=True), {"type": "null"}]},
            "submit": {"anyOf": [_reference_schema(final=True), {"type": "null"}]},
            "execution_outcome": {"type": "string", "enum": list(EXECUTION_OUTCOMES)},
            "vt_label": {"type": "string", "enum": list(VT_LABELS)},
            "rationale": {"type": "string", "minLength": 1, "maxLength": 2000},
        },
        "required": sorted(FINAL_KEYS),
        "additionalProperties": False,
    },
}


def chunk_guided_schema(chunk: Mapping[str, Any]) -> dict[str, Any]:
    """Bind generation to this chunk's sequence and finite public event-ID set."""
    guided = copy.deepcopy(CHUNK_GUIDED_SCHEMA)
    guided["name"] += "_catalog"
    properties = guided["schema"]["properties"]
    properties["chunk_sequence"] = {"const": chunk["sequence"]}
    event_ids = list(chunk["event_ids"])
    for field in ("candidate_modifications", "candidate_real_tests", "candidate_submits"):
        array_schema = properties[field]
        if event_ids:
            array_schema["items"]["properties"]["event_id"]["enum"] = event_ids
        else:
            array_schema["maxItems"] = 0
    return guided


def final_guided_schema(candidates: Mapping[str, Any]) -> dict[str, Any]:
    """Bind each final role to its own candidate IDs, or force null when empty."""
    guided = copy.deepcopy(FINAL_GUIDED_SCHEMA)
    guided["name"] += "_catalog"
    properties = guided["schema"]["properties"]
    for field, catalog_field in (
        ("last_modification", "candidate_modifications"),
        ("last_real_test", "candidate_real_tests"),
        ("submit", "candidate_submits"),
    ):
        event_ids = [item["event_id"] for item in candidates[catalog_field]]
        if event_ids:
            properties[field]["anyOf"][0]["properties"]["event_id"]["enum"] = event_ids
        else:
            properties[field] = {"type": "null"}
    return guided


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


def _event_metadata(canonical: bytes) -> tuple[list[dict[str, Any]], dict[str, int], dict[str, str]]:
    metadata = []
    ordinals: dict[str, int] = {}
    kinds: dict[str, str] = {}
    for line in canonical.splitlines():
        event = json.loads(line)
        event_id = event["event_id"]
        if event_id in ordinals or event["ordinal"] != len(metadata):
            raise ValueError("Event IDs/ordinals are not unique and consecutive")
        item = {"event_id": event_id, "ordinal": event["ordinal"], "kind": event["kind"]}
        metadata.append(item)
        ordinals[event_id] = event["ordinal"]
        kinds[event_id] = event["kind"]
    return metadata, ordinals, kinds


def event_aware_chunks(canonical: bytes, max_chunk_bytes: int = MAX_CHUNK_BYTES) -> dict[str, Any]:
    """Losslessly chunk complete events; only an individually oversized event is segmented."""
    if max_chunk_bytes < 1:
        raise ValueError("max_chunk_bytes must be positive")
    metadata, _, _ = _event_metadata(canonical)
    lines = canonical.splitlines(keepends=True)
    if len(lines) != len(metadata):
        raise ValueError("Canonical event metadata does not match NDJSON lines")
    chunks: list[dict[str, Any]] = []
    pending = bytearray()
    pending_catalog: list[dict[str, Any]] = []
    pending_start = 0
    offset = 0

    def append(data: bytes, catalog: list[dict[str, Any]], partial: bool, start: int) -> None:
        text = data.decode("utf-8")
        chunks.append({
            "sequence": len(chunks), "byte_start": start, "byte_end": start + len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "text": text,
            "event_catalog": catalog, "event_ids": [item["event_id"] for item in catalog],
            "partial_event": partial,
        })

    def flush() -> None:
        nonlocal pending, pending_catalog
        if pending or pending_catalog:
            append(bytes(pending), pending_catalog, False, pending_start)
            pending = bytearray()
            pending_catalog = []

    for meta, line in zip(metadata, lines):
        if len(line) > max_chunk_bytes:
            flush()
            segmented = chunk_bytes_lossless(line, max_chunk_bytes=max_chunk_bytes)
            if b"".join(chunk["text"].encode("utf-8") for chunk in segmented["chunks"]) != line:
                raise AssertionError("Oversized event segmentation is not lossless")
            for segment in segmented["chunks"]:
                data = segment["text"].encode("utf-8")
                append(data, [meta], True, offset)
                offset += len(data)
            pending_start = offset
            continue
        if pending and len(pending) + len(line) > max_chunk_bytes:
            flush()
            pending_start = offset
        if not pending:
            pending_start = offset
        pending.extend(line)
        pending_catalog.append(meta)
        offset += len(line)
    flush()
    if not chunks:
        append(b"", [], False, 0)
    if offset != len(canonical) or b"".join(chunk["text"].encode("utf-8") for chunk in chunks) != canonical:
        raise AssertionError("Event-aware reassembly failed")
    return {
        "stream_sha256": hashlib.sha256(canonical).hexdigest(), "stream_bytes": len(canonical),
        "chunks": chunks, "reassembly_verified": True,
        "whole_event_policy": "Complete NDJSON events except explicit partial oversized events",
    }


def _bind_chunk_reference(
    value: Any, chunk: Mapping[str, Any], ordinals: Mapping[str, int], *, outcome: bool,
) -> dict[str, Any]:
    expected = {"event_id", "evidence_note"} | ({"execution_outcome"} if outcome else set())
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError(f"Guided reference keys must be {sorted(expected)}")
    event_id = value["event_id"]
    if event_id not in chunk["event_ids"] or event_id not in ordinals:
        raise ValueError(f"event_id is outside this chunk catalog: {event_id}")
    if not isinstance(value["evidence_note"], str) or not value["evidence_note"].strip() or len(value["evidence_note"]) > 160:
        raise ValueError("evidence_note must contain 1..160 characters")
    result = {
        "event_id": event_id, "chunk_sha256": chunk["sha256"],
        "ordinal": ordinals[event_id], "evidence_note": value["evidence_note"],
    }
    if outcome:
        if value["execution_outcome"] not in OUTCOMES:
            raise ValueError("Invalid execution_outcome")
        result["execution_outcome"] = value["execution_outcome"]
    return result


def parse_chunk_candidate(text: Any, chunk: Mapping[str, Any], ordinals: Mapping[str, int]) -> dict[str, Any]:
    value = strict_json(text)
    if not isinstance(value, dict) or set(value) != CHUNK_KEYS:
        raise ValueError("Chunk candidate has wrong top-level keys")
    if value["chunk_sequence"] != chunk["sequence"]:
        raise ValueError("Chunk sequence mismatch")
    if not isinstance(value["warnings"], list) or len(value["warnings"]) > 8 or not all(isinstance(item, str) for item in value["warnings"]):
        raise ValueError("warnings must contain at most 8 strings")
    for field, outcome in (("candidate_modifications", False), ("candidate_submits", False), ("candidate_real_tests", True)):
        if not isinstance(value[field], list):
            raise ValueError(f"{field} must be a list")
        value[field] = [_bind_chunk_reference(item, chunk, ordinals, outcome=outcome) for item in value[field]]
    return value


def merge_candidates(candidates: list[dict[str, Any]]) -> tuple[dict[str, Any], list[str]]:
    merged: dict[str, Any] = {}
    warnings: list[str] = []
    for field in ("candidate_modifications", "candidate_submits", "candidate_real_tests"):
        grouped: dict[str, list[dict[str, Any]]] = {}
        for candidate in candidates:
            for reference in candidate[field]:
                grouped.setdefault(reference["event_id"], []).append(reference)
        values = []
        for event_id, references in sorted(grouped.items(), key=lambda item: item[1][0]["ordinal"]):
            reference = dict(references[-1])
            if field == "candidate_real_tests":
                outcomes = {item["execution_outcome"] for item in references}
                substantive = outcomes - {"UNKNOWN", "NOT_EXECUTED", "NO_TESTS"}
                if len(substantive) == 1:
                    outcome = next(iter(substantive))
                    reference = dict(next(item for item in reversed(references) if item["execution_outcome"] == outcome))
                elif len(substantive) > 1:
                    outcome = "UNKNOWN"
                    warnings.append(f"Conflicting real-test outcomes for {event_id}: {sorted(substantive)}")
                elif len(outcomes) == 1:
                    outcome = next(iter(outcomes))
                else:
                    outcome = "UNKNOWN"
                    warnings.append(f"Ambiguous real-test outcomes for {event_id}: {sorted(outcomes)}")
                reference["execution_outcome"] = outcome
            values.append(reference)
        merged[field] = values
    for candidate in candidates:
        warnings.extend(candidate["warnings"])
    return merged, warnings


def _final_reference(value: Any, catalog: list[dict[str, Any]], field: str) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"event_id"}:
        raise ValueError(f"{field} must be null or contain only event_id")
    matches = [item for item in catalog if item["event_id"] == value["event_id"]]
    if len(matches) != 1:
        raise ValueError(f"{field} event_id is not in its candidate catalog")
    reference = dict(matches[0])
    reference.pop("execution_outcome", None)
    return reference


def parse_final_candidate(
    text: Any,
    candidates: dict[str, Any],
    event_kinds: Mapping[str, str],
) -> dict[str, Any]:
    value = strict_json(text)
    if not isinstance(value, dict) or set(value) != FINAL_KEYS:
        raise ValueError("Final candidate has wrong top-level keys")
    raw_modification = value["last_modification"]
    raw_test = value["last_real_test"]
    for field, catalog_field in (
        ("last_modification", "candidate_modifications"),
        ("last_real_test", "candidate_real_tests"),
        ("submit", "candidate_submits"),
    ):
        value[field] = _final_reference(value[field], candidates[catalog_field], field)
    if value["execution_outcome"] not in OUTCOMES or value["vt_label"] not in VT_LABELS:
        raise ValueError("Invalid final outcome or VT label")
    if not isinstance(value["rationale"], str) or not value["rationale"].strip():
        raise ValueError("Final rationale must be non-empty")
    modification, test, submit = value["last_modification"], value["last_real_test"], value["submit"]
    if modification and event_kinds.get(modification["event_id"]) in {"submit", "test", "acquisition_missing", "parse_error"}:
        raise ValueError("last_modification points to a non-modification event")
    if test and event_kinds.get(test["event_id"]) in {"submit", "edit", "acquisition_missing", "parse_error"}:
        raise ValueError("last_real_test points to a non-test event")
    if submit and event_kinds.get(submit["event_id"]) in {"edit", "test", "acquisition_missing", "parse_error"}:
        raise ValueError("submit points to a modification/test-only event")
    if raw_test is not None:
        selected = next(item for item in candidates["candidate_real_tests"] if item["event_id"] == raw_test["event_id"])
        if value["execution_outcome"] != selected["execution_outcome"]:
            raise ValueError("Final execution_outcome differs from selected real-test candidate")
    elif value["execution_outcome"] in REAL_EXECUTION_OUTCOMES:
        raise ValueError("Real execution outcome requires a real-test reference")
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
    if value["vt_label"] != "INSUFFICIENT" and any(kind in {"acquisition_missing", "parse_error"} for kind in event_kinds.values()):
        raise ValueError("Acquisition/parse failures require INSUFFICIENT")
    return value


def _response_failure(response: Mapping[str, Any]) -> str | None:
    return None if response.get("status") == "ok" else str(response.get("status") or "provider_failure")


def _call(
    provider: Any, path: Path, *, prompt: str, model: str, seed: int, max_tokens: int,
    call_id: str, guided_schema: dict[str, Any],
) -> dict[str, Any]:
    if path.exists():
        return json.loads(path.read_text())
    request = {
        "model": model, "messages": [{"role": "user", "content": prompt}],
        "seed": seed, "max_tokens": max_tokens, "temperature": 0.0, "stream": False,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": guided_schema["name"], "strict": True, "schema": guided_schema["schema"]},
        },
    }
    started = time.monotonic_ns()
    try:
        response = provider.generate(
            prompt, seed=seed, max_tokens=max_tokens, temperature=0.0,
            call_id=call_id, schema=guided_schema,
        )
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


def verify_execution_freeze(freeze_path: Path, work_path: Path, args: argparse.Namespace) -> str:
    freeze = json.loads(freeze_path.read_text())
    if freeze.get("schema_version") != "external_v5_blind_annotation_execution_freeze_v3":
        raise ValueError("Wrong v5 blind-annotation execution freeze schema")
    checks = {
        "work": freeze.get("work_sha256") == sha256_file(work_path),
        "model": freeze.get("model") == args.model,
        "revision": freeze.get("model_revision") == args.model_revision,
        "slot": freeze.get("slot") == args.slot,
        "shard_count": freeze.get("shard_count") == args.shard_count,
        "max_chunk_bytes": freeze.get("max_chunk_bytes") == args.max_chunk_bytes,
        "guided_json": freeze.get("transport") == "vllm_guided_json_schema",
        "token_limits": freeze.get("chunk_max_tokens") == CHUNK_MAX_TOKENS and freeze.get("synthesis_max_tokens") == SYNTHESIS_MAX_TOKENS,
    }
    for name, expected in freeze.get("implementation_sha256", {}).items():
        checks[f"code:{name}"] = (CODE / name).is_file() and sha256_file(CODE / name) == expected
    if not all(checks.values()):
        raise ValueError(f"Annotation v5 freeze mismatch: {[name for name, passed in checks.items() if not passed]}")
    return sha256_file(freeze_path)


def _package(
    work: dict[str, Any], input_root: Path, output_root: Path, provider: Any, *,
    model: str, revision: str, slot: str, shard_index: int, shard_count: int,
    seed: int, max_chunk_bytes: int,
) -> dict[str, Any]:
    blind_id = work["blind_package_id"]
    public = json.loads((input_root / work["public_input_path"]).read_text())
    canonical = (input_root / "public" / blind_id / "canonical_events.ndjson").read_bytes()
    if hashlib.sha256(canonical).hexdigest() != public["stream_sha256"] or len(canonical) != public["stream_bytes"]:
        raise ValueError(f"Canonical identity mismatch for {blind_id}")
    chunked = event_aware_chunks(canonical, max_chunk_bytes)
    chunks = chunked["chunks"]
    _, event_ordinals, event_kinds = _event_metadata(canonical)
    run_dir = output_root / "packages" / blind_id
    run_dir.mkdir(parents=True, exist_ok=True)
    write_json(run_dir / "analysis_chunks.json", {
        "blind_package_id": blind_id, "stream_sha256": public["stream_sha256"],
        "stream_bytes": len(canonical), "max_chunk_bytes": max_chunk_bytes,
        "chunk_count": len(chunks), "chunks": [{key: value for key, value in chunk.items() if key != "text"} for chunk in chunks],
        "reassembly_verified": True, "event_aware": True,
    })
    call_records, candidates, failures = [], [], []
    session_id = f"external-v5-v5|{slot}|{model}@{revision}|shard{shard_index}/{shard_count}|{blind_id}|{public['stream_sha256']}"
    for chunk in chunks:
        call_id = f"{slot}__{blind_id}__chunk_{chunk['sequence']:06d}"
        prompt = (
            f"{CHUNK_INSTRUCTION}\nblind_package_id={blind_id}\nchunk_sequence={chunk['sequence']}\n"
            f"chunk_count={len(chunks)}\npartial_event={str(chunk['partial_event']).lower()}\n"
            "EVENT_CATALOG\n" + canonical_json(chunk["event_catalog"]) + "\n"
            "BEGIN_CANONICAL_CHUNK\n" + chunk["text"] + "\nEND_CANONICAL_CHUNK\n"
        )
        record = _call(
            provider, run_dir / "calls" / f"chunk_{chunk['sequence']:06d}.json",
            prompt=prompt, model=model, seed=seed, max_tokens=CHUNK_MAX_TOKENS,
            call_id=call_id, guided_schema=chunk_guided_schema(chunk),
        )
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
            "chunk_sha256": chunk["sha256"], "event_ids": chunk["event_ids"],
            "candidate": parsed, "failure": failures[-1] if failure else None,
        })
    annotation = None
    synthesis_calls = 0
    if not failures:
        merged, warnings = merge_candidates(candidates)
        candidate_ids = {
            reference["event_id"]
            for field in ("candidate_modifications", "candidate_real_tests", "candidate_submits")
            for reference in merged[field]
        }
        synthesis_input = {
            "blind_package_id": blind_id, "chunk_count": len(chunks),
            "stream_sha256": public["stream_sha256"], "candidates": merged,
            "candidate_event_catalog": [
                {"event_id": event_id, "ordinal": event_ordinals[event_id], "kind": event_kinds[event_id]}
                for event_id in sorted(candidate_ids, key=event_ordinals.get)
            ],
            "warnings": warnings, "candidate_context_complete": True,
            "task": public["task"], "parse_status": public["parse_status"],
        }
        prompt = FINAL_INSTRUCTION + "\nBEGIN_SYNTHESIS_INPUT\n" + canonical_json(synthesis_input) + "\nEND_SYNTHESIS_INPUT\n"
        record = _call(
            provider, run_dir / "calls" / "synthesis.json", prompt=prompt,
            model=model, seed=seed, max_tokens=SYNTHESIS_MAX_TOKENS,
            call_id=f"{slot}__{blind_id}__synthesis", guided_schema=final_guided_schema(merged),
        )
        call_records.append(record)
        synthesis_calls = 1
        failure = _response_failure(record["response"])
        final = None
        if failure is None:
            try:
                final = parse_final_candidate(record["response"].get("text"), merged, event_kinds)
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
        "synthesis_calls": synthesis_calls, "failures": failures, "usage": _usage(call_records),
        "guided_json_schema": True, "programmatic_evidence_binding": True, "dynamic_event_id_enums": True,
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
        "max_chunk_bytes": args.max_chunk_bytes, "transport": "vllm_guided_json_schema",
    }
    if args.resume:
        manifest = json.loads(manifest_path.read_text())
        if any(manifest.get(key) != value for key, value in identity.items()):
            raise ValueError("Annotation v5 resume identity mismatch")
        if manifest.get("completed") is True:
            raise ValueError("Annotation run already complete; open a new operational version instead of rerunning it")
    else:
        manifest = {
            "schema_version": "external_v5_blind_annotation_run_v3", "started_unix_ns": time.time_ns(),
            **identity, "base_url": args.base_url, "pod_id": args.pod_id,
            "seed": args.seed,
            "decoding": {"temperature": 0.0, "chunk_max_tokens": CHUNK_MAX_TOKENS, "synthesis_max_tokens": SYNTHESIS_MAX_TOKENS},
            "planned_packages": len(selected), "completed": False,
            "official_result_visible": False, "official_join_executed": False,
            "session_semantics": "Stateless guided chunk calls plus synthesis within one logical shard; no A/B label visibility",
            "failure_policy": "First recorded call outcome is final; cached failures are never retried by --resume",
        }
        write_json(manifest_path, manifest, exclusive=True)
    if provider is None:
        if not args.allow_real_model or os.environ.get("ALBA_EXTERNAL_V5_ENABLE_REAL_MODEL") != "I_AUTHORIZE_REAL_MODEL_ANNOTATION":
            raise PermissionError("Real annotation requires --allow-real-model and ALBA_EXTERNAL_V5_ENABLE_REAL_MODEL=I_AUTHORIZE_REAL_MODEL_ANNOTATION")
        provider = GuidedVLLMProvider(args.model, base_url=args.base_url, api_key_env=args.api_key_env, timeout_s=args.timeout_s)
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
        "schema_version": "external_v5_blind_annotation_shard_summary_v3",
        "slot": args.slot, "shard_index": args.shard_index, "shard_count": args.shard_count,
        "planned_packages": len(selected), "result_packages": len(results),
        "sealed_packages": sum(row["status"] == "SEALED" for row in results),
        "operational_failure_packages": sum(row["status"] == "OPERATIONAL_FAILURE" for row in results),
        "vt_label_counts": dict(sorted(Counter(str(row["vt_label"]) for row in results if row["status"] == "SEALED").items())),
        "chunks": sum(row["chunk_count"] for row in results),
        "provider_and_synthesis_usage": _usage([json.loads(path.read_text()) for path in all_calls]),
        "complete_result_grid": len(results) == len(selected),
        "guided_json_schema": True, "programmatic_evidence_binding": True, "dynamic_event_id_enums": True,
        "official_join_executed": False, "human_double_annotation": False, "icml_ready": False,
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
    parser.add_argument("--max-chunk-bytes", type=int, default=MAX_CHUNK_BYTES)
    parser.add_argument("--seed", type=int, default=20261124)
    parser.add_argument("--timeout-s", type=float, default=240.0)
    parser.add_argument("--allow-real-model", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.shard_count < 1 or not 0 <= args.shard_index < args.shard_count:
        raise SystemExit("Require 0 <= shard-index < shard-count")
    if args.max_chunk_bytes != MAX_CHUNK_BYTES:
        raise SystemExit(f"The frozen v5 analysis grid requires max-chunk-bytes={MAX_CHUNK_BYTES}")
    summary = execute(args)
    print(json.dumps(summary, sort_keys=True))
    return 0 if summary["complete_result_grid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
