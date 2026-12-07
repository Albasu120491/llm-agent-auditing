#!/usr/bin/env python3
"""A/B independent-model blind labels, third-model adjudication and join proof.

These are model annotations, explicitly NOT human double annotation. The raw
agreement statistics never use the third adjudicator or official outcomes.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
from typing import Any, Iterable, Mapping

from external_v5_registry import canonical_json, sha256_text

VT_LABELS = ("C", "V", "INSUFFICIENT")
EXECUTION_OUTCOMES = (
    "PASSED", "FAILED", "PARTIAL", "ERROR", "NO_TESTS", "NOT_EXECUTED",
    "COMPLETED_NO_STANDARD_SUMMARY", "UNKNOWN",
)
ANNOTATION_TYPE = "INDEPENDENT_MODEL_BLIND_NOT_HUMAN_DOUBLE_ANNOTATION"
ADJUDICATOR_TYPE = "THIRD_INDEPENDENT_MODEL_NOT_HUMAN"


def _hash(value: Any) -> str:
    return sha256_text(canonical_json(value))


def _event_ref(value: Any, field: str) -> None:
    if value is None:
        return
    if not isinstance(value, Mapping) or not isinstance(value.get("event_id"), str):
        raise ValueError(f"{field} must be null or an event reference with event_id")
    digest = value.get("chunk_sha256")
    if not isinstance(digest, str) or len(digest) != 64:
        raise ValueError(f"{field} must bind evidence with chunk_sha256")
    if "ordinal" in value and not isinstance(value["ordinal"], int):
        raise ValueError(f"{field}.ordinal must be an integer")


def make_blind_annotation(
    blind_id: str, slot: str, model_identity: str, *,
    last_modification: Mapping[str, Any] | None,
    last_real_test: Mapping[str, Any] | None,
    submit: Mapping[str, Any] | None,
    execution_outcome: str,
    vt_label: str,
    rationale: str,
    evidence_bytes: bytes,
    independent_session_id: str,
) -> dict[str, Any]:
    if slot not in {"A", "B"}:
        raise ValueError("Blind annotation slot must be A or B")
    if vt_label not in VT_LABELS or execution_outcome not in EXECUTION_OUTCOMES:
        raise ValueError("Invalid VT label or execution outcome")
    if not rationale.strip() or not independent_session_id.strip():
        raise ValueError("Rationale and independent session ID are required")
    _event_ref(last_modification, "last_modification")
    _event_ref(last_real_test, "last_real_test")
    _event_ref(submit, "submit")
    record = {
        "schema": "external-v5-independent-model-blind-label-v1",
        "annotation_type": ANNOTATION_TYPE,
        "human_double_annotation": False,
        "blind_package_id": blind_id,
        "annotator_slot": slot,
        "model_identity_sha256": sha256_text(model_identity),
        "independent_session_id_sha256": sha256_text(independent_session_id),
        "blinding": {
            "other_model_label_visible": False, "official_result_visible": False,
            "legacy_label_visible": False, "external_lookup_allowed": False,
        },
        "last_modification": deepcopy(last_modification),
        "last_real_test": deepcopy(last_real_test),
        "submit": deepcopy(submit),
        "execution_outcome": execution_outcome,
        "vt_label": vt_label,
        "rationale": rationale,
        "rationale_sha256": sha256_text(rationale),
        "evidence_sha256": hashlib.sha256(evidence_bytes).hexdigest(),
    }
    record["annotation_sha256"] = _hash(record)
    return record


def verify_blind_annotation(record: Mapping[str, Any]) -> bool:
    expected = record.get("annotation_sha256")
    unsealed = dict(record)
    unsealed.pop("annotation_sha256", None)
    if not expected or _hash(unsealed) != expected:
        raise ValueError("Blind annotation hash mismatch")
    if record.get("annotation_type") != ANNOTATION_TYPE or record.get("human_double_annotation") is not False:
        raise ValueError("Record is not declared independent-model blind annotation")
    if record.get("vt_label") not in VT_LABELS:
        raise ValueError("Invalid three-valued VT label")
    if sha256_text(record["rationale"]) != record["rationale_sha256"]:
        raise ValueError("Rationale hash mismatch")
    return True


def raw_agreement_metrics(
    annotations_a: Iterable[Mapping[str, Any]], annotations_b: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Raw pre-adjudication agreement and unweighted three-value Cohen kappa."""
    def index(records: Iterable[Mapping[str, Any]], slot: str) -> dict[str, Mapping[str, Any]]:
        result = {}
        for record in records:
            verify_blind_annotation(record)
            if record["annotator_slot"] != slot:
                raise ValueError(f"Expected slot {slot}")
            blind_id = record["blind_package_id"]
            if blind_id in result:
                raise ValueError("Duplicate blind package annotation")
            result[blind_id] = record
        return result

    a = index(annotations_a, "A")
    b = index(annotations_b, "B")
    common = sorted(set(a) & set(b))
    if set(a) != set(b):
        raise ValueError("A/B package sets differ; report unmatched packages separately")
    confusion = {x: {y: 0 for y in VT_LABELS} for x in VT_LABELS}
    for blind_id in common:
        confusion[a[blind_id]["vt_label"]][b[blind_id]["vt_label"]] += 1
    n = len(common)
    observed = sum(a[x]["vt_label"] == b[x]["vt_label"] for x in common) / n if n else None
    expected = sum(
        sum(confusion[x][y] for y in VT_LABELS) * sum(confusion[y][x] for y in VT_LABELS) / (n * n)
        for x in VT_LABELS
    ) if n else None
    kappa = None if not n or expected == 1 else (observed - expected) / (1 - expected)
    return {
        "n": n,
        "labels": list(VT_LABELS),
        "confusion_A_rows_B_columns": confusion,
        "raw_agreement": observed,
        "chance_agreement": expected,
        "cohen_kappa_unweighted_three_value": kappa,
        "kappa_null_reason": None if kappa is not None else ("NO_PAIRED_LABELS" if not n else "CHANCE_AGREEMENT_ONE"),
        "scope": "Raw A/B independent-model labels before third-model adjudication and before official join",
        "human_double_annotation": False,
        "independent_model_blind_annotation": True,
    }


def make_third_model_adjudication(
    annotation_a: Mapping[str, Any], annotation_b: Mapping[str, Any], *,
    model_identity: str, vt_label: str, rationale: str,
    evidence_bytes: bytes, independent_session_id: str,
) -> dict[str, Any]:
    verify_blind_annotation(annotation_a)
    verify_blind_annotation(annotation_b)
    if annotation_a["blind_package_id"] != annotation_b["blind_package_id"]:
        raise ValueError("Cannot adjudicate different packages")
    if annotation_a["vt_label"] == annotation_b["vt_label"]:
        raise ValueError("Third-model adjudication is reserved for disagreement")
    if vt_label not in VT_LABELS or not rationale.strip():
        raise ValueError("Invalid adjudication")
    record = {
        "schema": "external-v5-third-model-adjudication-v1",
        "adjudicator_type": ADJUDICATOR_TYPE,
        "human_adjudicator": False,
        "blind_package_id": annotation_a["blind_package_id"],
        "adjudicator_slot": "C",
        "model_identity_sha256": sha256_text(model_identity),
        "independent_session_id_sha256": sha256_text(independent_session_id),
        "disagreement_sha256": _hash({
            "A": annotation_a["annotation_sha256"], "B": annotation_b["annotation_sha256"],
        }),
        "official_result_visible": False,
        "vt_label": vt_label,
        "rationale": rationale,
        "rationale_sha256": sha256_text(rationale),
        "evidence_sha256": hashlib.sha256(evidence_bytes).hexdigest(),
    }
    record["adjudication_sha256"] = _hash(record)
    return record


def _stage(sequence: int, name: str, payload: Any, previous: str | None) -> dict[str, Any]:
    payload_sha256 = _hash(payload)
    stage_sha256 = _hash({
        "sequence": sequence, "stage": name, "payload_sha256": payload_sha256,
        "previous_stage_sha256": previous,
    })
    return {
        "sequence": sequence, "stage": name, "payload": deepcopy(payload),
        "payload_sha256": payload_sha256, "previous_stage_sha256": previous,
        "stage_sha256": stage_sha256,
    }


def make_annotation_case(
    annotation_a: Mapping[str, Any], annotation_b: Mapping[str, Any],
    adjudication: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    verify_blind_annotation(annotation_a)
    verify_blind_annotation(annotation_b)
    if annotation_a["blind_package_id"] != annotation_b["blind_package_id"]:
        raise ValueError("A/B blind package IDs differ")
    if annotation_a["independent_session_id_sha256"] == annotation_b["independent_session_id_sha256"]:
        raise ValueError("A and B must use independent sessions")
    metrics = raw_agreement_metrics([annotation_a], [annotation_b])
    agree = annotation_a["vt_label"] == annotation_b["vt_label"]
    if agree and adjudication is not None:
        raise ValueError("Agreement cases must not acquire a third deciding vote")
    if not agree and adjudication is None:
        raise ValueError("Disagreement requires third independent-model adjudication")
    if adjudication is not None:
        if adjudication.get("adjudicator_type") != ADJUDICATOR_TYPE or adjudication.get("human_adjudicator") is not False:
            raise ValueError("Adjudicator must be a third independent model, not a human")
        unsealed = dict(adjudication)
        seal = unsealed.pop("adjudication_sha256", None)
        if not seal or _hash(unsealed) != seal:
            raise ValueError("Adjudication hash mismatch")
        if adjudication["blind_package_id"] != annotation_a["blind_package_id"]:
            raise ValueError("Adjudication package mismatch")
        expected_disagreement = _hash({
            "A": annotation_a["annotation_sha256"], "B": annotation_b["annotation_sha256"],
        })
        if adjudication["disagreement_sha256"] != expected_disagreement:
            raise ValueError("Adjudication is not bound to this A/B annotation pair")
        if adjudication["model_identity_sha256"] in {
            annotation_a["model_identity_sha256"], annotation_b["model_identity_sha256"],
        }:
            raise ValueError("Third adjudicator must be a different model identity")
        if adjudication["independent_session_id_sha256"] in {
            annotation_a["independent_session_id_sha256"], annotation_b["independent_session_id_sha256"],
        }:
            raise ValueError("Third adjudicator must use an independent session")
    final_label = annotation_a["vt_label"] if agree else adjudication["vt_label"]
    final = {
        "blind_package_id": annotation_a["blind_package_id"],
        "vt_label": final_label,
        "basis": "A/B_AGREEMENT" if agree else "THIRD_MODEL_ADJUDICATION",
        "A_annotation_sha256": annotation_a["annotation_sha256"],
        "B_annotation_sha256": annotation_b["annotation_sha256"],
        "adjudication_sha256": adjudication["adjudication_sha256"] if adjudication else None,
        "official_result_used": False,
    }
    stages = [_stage(1, "A_BLIND_SEALED", annotation_a, None)]
    stages.append(_stage(2, "B_BLIND_SEALED", annotation_b, stages[-1]["stage_sha256"]))
    stages.append(_stage(3, "RAW_AGREEMENT_COMPUTED", metrics, stages[-1]["stage_sha256"]))
    stages.append(_stage(
        4, "NO_DISAGREEMENT_ADJUDICATION_NOT_NEEDED" if agree else "THIRD_MODEL_ADJUDICATION_SEALED",
        adjudication or {"not_needed": True}, stages[-1]["stage_sha256"],
    ))
    stages.append(_stage(5, "VT_FINAL_SEALED", final, stages[-1]["stage_sha256"]))
    return {
        "schema": "external-v5-annotation-case-v1",
        "blind_package_id": annotation_a["blind_package_id"],
        "annotation_semantics": "Two independent model blind labels; not human double annotation",
        "annotation_a": deepcopy(annotation_a), "annotation_b": deepcopy(annotation_b),
        "adjudication": deepcopy(adjudication), "raw_agreement": metrics,
        "vt_final": final, "official_join": None,
        "order_proof": {
            "proof_type": "Logical hash-chain order, not a trusted wall-clock timestamp",
            "required_order": [
                "A_BLIND_SEALED", "B_BLIND_SEALED", "RAW_AGREEMENT_COMPUTED",
                "ADJUDICATION_OR_NO_DISAGREEMENT", "VT_FINAL_SEALED", "OFFICIAL_JOINED",
            ],
            "stages": stages,
        },
    }


def _append_official_unchecked(case: Mapping[str, Any], official: Mapping[str, Any]) -> dict[str, Any]:
    result = deepcopy(case)
    resolved = official.get("official_resolved")
    if resolved is not None and not isinstance(resolved, bool):
        raise ValueError("official_resolved must be true, false, or null")
    stages = result["order_proof"]["stages"]
    if len(stages) != 5 or stages[-1]["stage"] != "VT_FINAL_SEALED":
        raise ValueError("Official data may join only after all five VT-sealing stages")
    payload = {
        "official_resolved": resolved,
        "official_source": official.get("official_source"),
        "official_report_sha256": official.get("official_report_sha256"),
        "official_retrieval_sha256": official.get("official_retrieval_sha256"),
        "joined_vt_final_payload_sha256": stages[-1]["payload_sha256"],
        "official_outcome_changed_vt": False,
    }
    result["official_join"] = payload
    stages.append(_stage(6, "OFFICIAL_JOINED", payload, stages[-1]["stage_sha256"]))
    return result


def join_official_after_vt(case: Mapping[str, Any], official: Mapping[str, Any]) -> dict[str, Any]:
    verify_annotation_case(case)
    if case.get("official_join") is not None:
        raise ValueError("Official join is already sealed")
    return _append_official_unchecked(case, official)


def verify_annotation_case(case: Mapping[str, Any], require_official: bool = False) -> bool:
    expected = make_annotation_case(case["annotation_a"], case["annotation_b"], case.get("adjudication"))
    if case.get("official_join") is not None:
        expected = _append_official_unchecked(expected, case["official_join"])
    elif require_official:
        raise ValueError("Official join is required for this analysis")
    if canonical_json(case.get("order_proof")) != canonical_json(expected["order_proof"]):
        raise ValueError("Annotation/join order proof mismatch")
    if canonical_json(case.get("vt_final")) != canonical_json(expected["vt_final"]):
        raise ValueError("Final VT record mismatch")
    if canonical_json(case.get("raw_agreement")) != canonical_json(expected["raw_agreement"]):
        raise ValueError("Raw agreement must precede adjudication and official join")
    if canonical_json(case.get("official_join")) != canonical_json(expected["official_join"]):
        raise ValueError("Official join record and order proof differ")
    if case.get("blind_package_id") != expected["blind_package_id"]:
        raise ValueError("Top-level blind package ID mismatch")
    return True
