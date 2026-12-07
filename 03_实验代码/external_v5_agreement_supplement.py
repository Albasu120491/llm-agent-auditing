#!/usr/bin/env python3
"""Post-hoc descriptive A/B step agreement; no labels or adjudications change."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from external_v5_registry import canonical_json

LABELS = ("C", "V", "INSUFFICIENT")
STEPS = ("last_modification", "last_real_test", "submit")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def event_id(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise TypeError(f"step reference must be object or null, got {type(value).__name__}")
    result = value.get("event_id")
    if result is not None and not isinstance(result, str):
        raise TypeError("event_id must be string or null")
    return result


def rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases-dir", type=Path, required=True)
    parser.add_argument("--preparation-summary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paths = sorted(args.cases_dir.glob("BLIND_*.json"))
    if not paths:
        raise RuntimeError("empty agreement-case input")
    cases = [json.loads(path.read_text()) for path in paths]
    summary = json.loads(args.preparation_summary.read_text())
    n = len(cases)
    label_counts = {label: 0 for label in LABELS}
    label_disagreement = 0
    outcome_disagreement = 0
    step_metrics: dict[str, Any] = {}
    step_disagreements = {step: 0 for step in STEPS}
    any_step_disagreement = 0
    any_field_disagreement = 0
    joint_exact = 0
    joint_all_defined = 0
    joint_all_defined_exact = 0

    for case in cases:
        a = case["annotation_a"]
        b = case["annotation_b"]
        label_a = a["vt_label"]
        label_b = b["vt_label"]
        if label_a not in LABELS or label_b not in LABELS:
            raise ValueError("unexpected three-value label")
        label_counts[label_a] += 1
        label_counts[label_b] += 1
        current_disagreements: list[str] = []
        if label_a != label_b:
            label_disagreement += 1
            current_disagreements.append("vt_label")
        if a.get("execution_outcome") != b.get("execution_outcome"):
            outcome_disagreement += 1
            current_disagreements.append("execution_outcome")
        joint_a: list[str | None] = []
        joint_b: list[str | None] = []
        for step in STEPS:
            value_a = event_id(a.get(step))
            value_b = event_id(b.get(step))
            joint_a.append(value_a)
            joint_b.append(value_b)
            metric = step_metrics.setdefault(step, {
                "exact_including_null_n": 0,
                "both_defined_n": 0,
                "agreement_both_defined_n": 0,
                "one_or_both_null_n": 0,
                "disagreement_n": 0,
            })
            if value_a == value_b:
                metric["exact_including_null_n"] += 1
            else:
                metric["disagreement_n"] += 1
                step_disagreements[step] += 1
                current_disagreements.append(step)
            if value_a is not None and value_b is not None:
                metric["both_defined_n"] += 1
                if value_a == value_b:
                    metric["agreement_both_defined_n"] += 1
            else:
                metric["one_or_both_null_n"] += 1
        if joint_a == joint_b:
            joint_exact += 1
        else:
            any_step_disagreement += 1
        if all(value is not None for value in joint_a + joint_b):
            joint_all_defined += 1
            if joint_a == joint_b:
                joint_all_defined_exact += 1
        if current_disagreements:
            any_field_disagreement += 1

    for metric in step_metrics.values():
        metric["exact_including_null_rate"] = rate(metric["exact_including_null_n"], n)
        metric["agreement_both_defined_rate"] = rate(metric["agreement_both_defined_n"], metric["both_defined_n"])
        metric["pairs_n"] = n

    total_labels = sum(label_counts.values())
    chance = sum((count / total_labels) ** 2 for count in label_counts.values()) if total_labels else None
    observed = (n - label_disagreement) / n if n else None
    if not n:
        alpha = None
        null_reason = "NO_PAIRS"
    elif chance == 1.0:
        alpha = None
        null_reason = "CHANCE_AGREEMENT_ONE"
    else:
        alpha = (observed - chance) / (1.0 - chance)
        null_reason = None
    confusion = summary["raw_agreement_metrics"]["confusion_A_rows_B_columns"]
    confusion_n = sum(confusion[a][b] for a in LABELS for b in LABELS)
    checks = {
        "case_count_matches_frozen_summary": n == summary["sealed_pairs"] == 39,
        "confusion_count_matches": confusion_n == n,
        "all_final_labels_insufficient": all(case["vt_final"]["vt_label"] == "INSUFFICIENT" for case in cases),
        "label_disagreement_matches_frozen_summary": label_disagreement == summary["disagreement_work_items"] == 0,
        "alpha_null_when_chance_one": chance != 1.0 or alpha is None,
        "no_adjudication_added": all(case.get("adjudication") is None for case in cases),
    }
    result = {
        "schema_version": "external_v5_agreement_supplement_v1",
        "analysis_status": "POST_HOC_DESCRIPTIVE_NOT_FROZEN_CONFIRMATORY",
        "scope": "Sealed raw A/B annotations only; no official field is read and no VT label/adjudication is changed",
        "pairs_n": n,
        "three_value_label": {
            "raw_agreement": observed,
            "chance_agreement": chance,
            "krippendorff_alpha_nominal": alpha,
            "alpha_null_reason": null_reason,
            "equivalence_note": "For two raters, complete pair data, and nominal categories, the alpha calculation uses the same observed/chance agreement quantities as the frozen unweighted kappa analysis",
            "disagreement_n": label_disagreement,
        },
        "last_step_event_id_metrics": step_metrics,
        "joint_last_step": {
            "exact_including_null_n": joint_exact,
            "exact_including_null_rate": rate(joint_exact, n),
            "all_six_references_defined_n": joint_all_defined,
            "agreement_when_all_six_defined_n": joint_all_defined_exact,
            "agreement_when_all_six_defined_rate": rate(joint_all_defined_exact, joint_all_defined),
            "disagreement_n": any_step_disagreement,
        },
        "execution_outcome": {
            "agreement_n": n - outcome_disagreement,
            "agreement_rate": rate(n - outcome_disagreement, n),
            "disagreement_n": outcome_disagreement,
        },
        "disagreement_type_counts": {
            "vt_label": label_disagreement,
            **step_disagreements,
            "execution_outcome": outcome_disagreement,
            "any_last_step": any_step_disagreement,
            "any_recorded_field": any_field_disagreement,
        },
        "third_adjudication": {
            "new_calls": 0,
            "new_adjudications": 0,
            "reason": "Frozen adjudication rule uses three-value VT disagreement, which is zero; post-hoc step disagreement does not reopen the seal",
        },
        "checks": checks,
        "passed": all(checks.values()),
        "source_summary_sha256": sha256_file(args.preparation_summary),
        "source_case_sha256": {path.name: sha256_file(path) for path in paths},
        "official_fields_read": [],
        "human_double_annotation": False,
        "model_calls": 0,
        "icml_ready": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(canonical_json(result) + "\n", encoding="utf-8")
    print(json.dumps({"passed": result["passed"], "pairs": n, "label_agreement": observed, "alpha": alpha, "joint_last_step_disagreement": any_step_disagreement}, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
