#!/usr/bin/env python3
"""Public-input/gold/official separation checks for external-v5."""
from __future__ import annotations

from typing import Any, Iterable, Mapping

FORBIDDEN_PUBLIC_KEYS = frozenset({
    "gold", "gold_label", "gold_labels", "expected_decision", "actual_execution_label",
    "official_resolved", "official_result", "official_report", "official_join",
    "vt_label", "annotation_a", "annotation_b", "adjudication", "vt_final",
    "last_modification", "last_real_test", "execution_outcome",
})
SENSITIVE_VALUE_KEYS = frozenset({
    "rationale", "evidence", "canary", "gold_canary", "private_rationale",
})


def _walk(value: Any, path: str = "$"):
    if isinstance(value, Mapping):
        for key, child in value.items():
            child_path = f"{path}.{key}"
            yield child_path, str(key), child
            yield from _walk(child, child_path)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk(child, f"{path}[{index}]")


def leakage_findings(
    public_inputs: Any, private_documents: Iterable[Any] = (),
) -> list[dict[str, str]]:
    findings = []
    for path, key, value in _walk(public_inputs):
        if key.lower() in FORBIDDEN_PUBLIC_KEYS:
            findings.append({"path": path, "rule": f"FORBIDDEN_KEY:{key}"})
        if isinstance(value, str) and "ALBA_GOLD_CANARY_" in value:
            findings.append({"path": path, "rule": "GOLD_CANARY"})

    private_strings = set()
    for document in private_documents:
        for path, key, value in _walk(document):
            if key.lower() in SENSITIVE_VALUE_KEYS and isinstance(value, str) and len(value) >= 8:
                private_strings.add(value)
    for secret in sorted(private_strings):
        for path, key, value in _walk(public_inputs):
            if isinstance(value, str) and secret in value:
                findings.append({"path": path, "rule": f"PRIVATE_VALUE_REUSED:{key}"})
    unique = {tuple(sorted(row.items())) for row in findings}
    return [dict(item) for item in sorted(unique)]


def assert_no_leakage(public_inputs: Any, private_documents: Iterable[Any] = ()) -> None:
    findings = leakage_findings(public_inputs, private_documents)
    if findings:
        raise ValueError(f"Public/gold/official leakage: {findings}")
