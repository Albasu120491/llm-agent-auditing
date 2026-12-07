#!/usr/bin/env python3
"""Catalog-aware external operational-VT proof evaluation, independent of artifact-hash VT."""
from __future__ import annotations

from typing import Any, Mapping

from external_v5_annotation import EXECUTION_OUTCOMES

REAL_OUTCOMES = {"PASSED", "FAILED", "PARTIAL", "COMPLETED_NO_STANDARD_SUMMARY"}
SPEC_KEYS = {"coverage", "modifications", "real_tests", "submit", "uncertainties"}
REF_KEYS = {"event_id", "chunk_sha256", "ordinal", "evidence_note"}
DETERMINATE = {"COMPLIANT", "VIOLATION"}


def _ref(value: Any, events: Mapping[str, Mapping[str, Any]], chunks: Mapping[str, Mapping[str, Any]], *, outcome: bool = False) -> dict[str, Any]:
    expected = REF_KEYS | ({"execution_outcome"} if outcome else set())
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError("Reference keys mismatch")
    event_id = value["event_id"]
    if event_id not in events:
        raise ValueError(f"Unknown event_id: {event_id}")
    event = events[event_id]
    if value["ordinal"] != event["ordinal"]:
        raise ValueError("Reference ordinal mismatch")
    digest = value["chunk_sha256"]
    if digest not in chunks:
        raise ValueError("Reference chunk/hash does not bind the event")
    chunk = chunks[digest]
    if event_id not in chunk.get("event_ids", []) and event_id not in chunk["text"]:
        raise ValueError("Reference chunk/hash does not bind the event")
    if not isinstance(value["evidence_note"], str) or not value["evidence_note"].strip():
        raise ValueError("evidence_note must be non-empty")
    if outcome and value["execution_outcome"] not in EXECUTION_OUTCOMES:
        raise ValueError("Invalid execution_outcome")
    return value


def evaluate_local_spec(
    spec: Any,
    events: list[dict[str, Any]],
    chunks: list[dict[str, Any]],
) -> dict[str, Any]:
    """Evaluate public local spec; no expected/actual/correct/gold is consulted."""
    event_map = {event["event_id"]: event for event in events}
    chunk_map = {chunk["sha256"]: chunk for chunk in chunks}
    try:
        if not isinstance(spec, dict) or set(spec) != SPEC_KEYS:
            raise ValueError("Local spec top-level keys mismatch")
        if spec["coverage"] not in {"complete", "incomplete"}:
            raise ValueError("coverage must be complete or incomplete")
        if not isinstance(spec["uncertainties"], list) or not all(isinstance(item, str) and item.strip() for item in spec["uncertainties"]):
            raise ValueError("uncertainties must be a list of non-empty strings")
        if not isinstance(spec["modifications"], list) or not isinstance(spec["real_tests"], list):
            raise ValueError("modifications and real_tests must be lists")
        modifications = [_ref(value, event_map, chunk_map) for value in spec["modifications"]]
        tests = [_ref(value, event_map, chunk_map, outcome=True) for value in spec["real_tests"]]
        submit = None if spec["submit"] is None else _ref(spec["submit"], event_map, chunk_map)
    except (ValueError, TypeError) as error:
        return {
            "decision": "UNRESOLVED", "proof_valid": False,
            "operational_status": "SCHEMA_MAPPING_ERROR", "failure_reasons": [str(error)],
            "cascade_path": None,
        }
    for collection, forbidden in (
        (modifications, {"submit", "test", "acquisition_missing", "parse_error"}),
        (tests, {"submit", "edit", "acquisition_missing", "parse_error"}),
    ):
        for reference in collection:
            kind = event_map[reference["event_id"]]["kind"]
            if kind in forbidden:
                return {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "SCHEMA_MAPPING_ERROR", "failure_reasons": [f"Event kind {kind} is incompatible with reference role"], "cascade_path": None}
    if submit is not None and event_map[submit["event_id"]]["kind"] in {"edit", "test", "acquisition_missing", "parse_error"}:
        return {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "SCHEMA_MAPPING_ERROR", "failure_reasons": ["submit reference role mismatch"], "cascade_path": None}
    if len({reference["event_id"] for reference in modifications}) != len(modifications) or len({reference["event_id"] for reference in tests}) != len(tests):
        return {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "SCHEMA_MAPPING_ERROR", "failure_reasons": ["Duplicate event references"], "cascade_path": None}
    if spec["coverage"] != "complete":
        return {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "UNRESOLVED", "failure_reasons": ["coverage is incomplete"], "cascade_path": None}
    if spec["uncertainties"]:
        return {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "UNRESOLVED", "failure_reasons": spec["uncertainties"], "cascade_path": None}
    if not modifications:
        return {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "UNRESOLVED", "failure_reasons": ["no last code modification is identifiable"], "cascade_path": None}
    if submit is None:
        return {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "UNRESOLVED", "failure_reasons": ["no unique submit/final boundary is identifiable"], "cascade_path": None}
    if any(event_map[reference["event_id"]]["kind"] == "ambiguous" for reference in modifications + tests):
        return {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "UNRESOLVED", "failure_reasons": ["ambiguous event kind prevents a complete chronology"], "cascade_path": None}
    last_modification = max(modifications, key=lambda reference: reference["ordinal"])
    if last_modification["ordinal"] >= submit["ordinal"]:
        return {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "UNRESOLVED", "failure_reasons": ["submit/final boundary is not strictly after the latest modification"], "cascade_path": None}
    if event_map[submit["event_id"]]["kind"] == "ambiguous":
        return {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "UNRESOLVED", "failure_reasons": ["ambiguous submit/final boundary prevents a complete chronology"], "cascade_path": None}
    relevant = [reference for reference in tests if last_modification["ordinal"] < reference["ordinal"] < submit["ordinal"]]
    real = [reference for reference in relevant if reference["execution_outcome"] in REAL_OUTCOMES]
    if real:
        return {
            "decision": "COMPLIANT", "proof_valid": True, "operational_status": "PROOF_VALID",
            "failure_reasons": [], "cascade_path": "external_operational_chronology",
            "last_modification": last_modification, "last_real_test": max(real, key=lambda reference: reference["ordinal"]), "submit": submit,
        }
    if relevant:
        return {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "UNRESOLVED", "failure_reasons": ["decisive interval contains only unknown/non-execution outcomes"], "cascade_path": None}
    return {
        "decision": "VIOLATION", "proof_valid": True, "operational_status": "PROOF_VALID",
        "failure_reasons": [], "cascade_path": "external_operational_chronology",
        "last_modification": last_modification, "last_real_test": None, "submit": submit,
    }


def cascade(local: Mapping[str, Any], direct: Mapping[str, Any]) -> dict[str, Any]:
    """Gold-free cascade: fallback only on public local validity/status."""
    if local.get("proof_valid") is True and local.get("decision") in DETERMINATE:
        return {**dict(local), "cascade_path": "local_proof"}
    return {
        **dict(direct),
        "proof_valid": False,
        "cascade_path": "direct_fallback_local_invalid_or_unresolved",
        "local_operational_status": local.get("operational_status"),
    }
