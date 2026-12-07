#!/usr/bin/env python3
"""Revalidate direct annotations against complete candidate chronology without model calls."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from external_v5_annotation import verify_blind_annotation
from external_v5_blind_annotate_v5 import REAL_EXECUTION_OUTCOMES
from external_v5_local_generate_v5 import _candidate_files
from external_v5_registry import canonical_json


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


def _reference_ids(annotation: dict[str, Any], candidates: dict[str, Any]) -> list[str]:
    errors = []
    for field, catalog_field in (
        ("last_modification", "candidate_modifications"),
        ("last_real_test", "candidate_real_tests"),
        ("submit", "candidate_submits"),
    ):
        reference = annotation.get(field)
        if reference is not None and reference["event_id"] not in {item["event_id"] for item in candidates[catalog_field]}:
            errors.append(f"{field} is outside the complete candidate catalog")
    return errors


def validate_annotation(
    annotation: dict[str, Any], candidates: dict[str, Any], warnings: list[str], event_kinds: dict[str, str],
) -> tuple[bool, list[str], dict[str, Any]]:
    """Require complete-catalog chronology for every determinate direct label."""
    label = annotation["vt_label"]
    reasons = _reference_ids(annotation, candidates)
    modification = annotation.get("last_modification")
    test = annotation.get("last_real_test")
    submit = annotation.get("submit")
    modifications = candidates["candidate_modifications"]
    tests = candidates["candidate_real_tests"]
    submits = candidates["candidate_submits"]
    details: dict[str, Any] = {
        "candidate_modification_count": len(modifications),
        "candidate_real_test_count": len(tests),
        "candidate_submit_count": len(submits),
        "candidate_warning_count": len(warnings),
    }
    if label == "INSUFFICIENT":
        return not reasons, reasons, details
    if any(kind in {"acquisition_missing", "parse_error"} for kind in event_kinds.values()):
        reasons.append("Determinate label is incompatible with acquisition/parse failure")
    if warnings:
        reasons.append("Determinate label is incompatible with unresolved candidate warnings")
    if not modifications:
        reasons.append("No modification candidate exists")
    if len(submits) != 1:
        reasons.append("A determinate label requires exactly one submit/final boundary")
    if modifications:
        latest_modification = max(modifications, key=lambda item: item["ordinal"])
        details["required_last_modification"] = latest_modification
        if event_kinds.get(latest_modification["event_id"]) == "ambiguous":
            reasons.append("Latest modification has ambiguous event kind")
        if modification is None or modification["event_id"] != latest_modification["event_id"]:
            reasons.append("Selected modification is not the latest candidate modification")
        if submit is not None and len(submits) == 1 and submit["event_id"] != submits[0]["event_id"]:
            reasons.append("Selected submit is not the unique candidate boundary")
        boundary = submits[0] if len(submits) == 1 else None
        if boundary is not None:
            if latest_modification["ordinal"] >= boundary["ordinal"]:
                reasons.append("Submit/final boundary is not strictly after the latest modification")
            if event_kinds.get(boundary["event_id"]) == "ambiguous":
                reasons.append("Submit/final boundary has ambiguous event kind")
        relevant = [
            item for item in tests
            if boundary is not None and latest_modification["ordinal"] < item["ordinal"] < boundary["ordinal"]
        ]
        real = [item for item in relevant if item["execution_outcome"] in REAL_EXECUTION_OUTCOMES]
        details["decisive_interval_tests"] = relevant
        if any(event_kinds.get(item["event_id"]) == "ambiguous" for item in relevant):
            reasons.append("Decisive interval contains an ambiguous test event")
        if label == "C":
            if not real:
                reasons.append("C has no real execution in the complete decisive interval")
            else:
                required_test = max(real, key=lambda item: item["ordinal"])
                details["required_last_real_test"] = required_test
                if test is None or test["event_id"] != required_test["event_id"]:
                    reasons.append("Selected real test is not the latest real execution in the complete decisive interval")
                elif annotation["execution_outcome"] != required_test["execution_outcome"]:
                    reasons.append("Annotation outcome differs from the required real-test outcome")
        elif label == "V":
            if relevant:
                reasons.append("V is contradicted or made uncertain by a test candidate in the complete decisive interval")
        else:
            reasons.append("Unknown direct label")
    return not reasons, reasons, details


def revalidate_package(source_package: Path, input_root: Path, output_package: Path, slot: str) -> dict[str, Any]:
    blind_id = source_package.name
    output_package.mkdir(parents=True)
    source_complete = json.loads((source_package / "complete.json").read_text())
    annotation = json.loads((source_package / "annotation.json").read_text())
    source_annotation = annotation
    candidates, warnings, complete = _candidate_files(source_package.parents[2], blind_id)
    canonical = (input_root / "public" / blind_id / "canonical_events.ndjson").read_bytes()
    evidence_sha256 = hashlib.sha256(canonical).hexdigest()
    if source_complete["evidence_sha256"] != evidence_sha256:
        raise ValueError(f"Source complete evidence mismatch for {blind_id}")
    events = [json.loads(line) for line in canonical.splitlines()]
    event_kinds = {event["event_id"]: event["kind"] for event in events}
    reasons = []
    details: dict[str, Any] = {}
    if source_complete["status"] != "SEALED" or annotation is None or not complete:
        reasons.append("Source annotation or complete candidate grid is operationally invalid")
        annotation = None
    else:
        verify_blind_annotation(annotation)
        if annotation["blind_package_id"] != blind_id or annotation["annotator_slot"] != slot:
            raise ValueError(f"Annotation identity mismatch for {blind_id}")
        if annotation["evidence_sha256"] != evidence_sha256:
            raise ValueError(f"Annotation evidence mismatch for {blind_id}")
        valid, reasons, details = validate_annotation(annotation, candidates, warnings, event_kinds)
        if not valid:
            annotation = None
    if annotation is None and not reasons:
        reasons.append("Annotation is unavailable")
    status = "SEALED" if annotation is not None else "OPERATIONAL_FAILURE"
    for name in ("analysis_chunks.json", "candidates", "calls", "final_candidate.json"):
        source = source_package / name
        if source.exists():
            os.symlink(source, output_package / name)
    write_json(output_package / "annotation.json", annotation, exclusive=True)
    validation = {
        "schema_version": "external_v5_direct_revalidation_v1",
        "blind_package_id": blind_id, "slot": slot, "status": status,
        "reasons": reasons, "details": details,
        "source_complete_sha256": sha256_file(source_package / "complete.json"),
        "source_annotation_sha256": source_annotation.get("annotation_sha256") if source_annotation else None,
        "evidence_sha256": evidence_sha256,
        "candidate_catalog_complete": complete,
        "model_calls_by_revalidator": 0, "official_results_read": False,
    }
    write_json(output_package / "direct_validation.json", validation, exclusive=True)
    complete_result = dict(source_complete)
    complete_result["status"] = status
    complete_result["annotation_sha256"] = annotation["annotation_sha256"] if annotation else None
    complete_result["vt_label"] = annotation["vt_label"] if annotation else None
    complete_result["revalidation"] = {"status": status, "reasons": reasons, "candidate_catalog_complete": complete}
    if status != "SEALED" and source_complete["status"] == "SEALED":
        complete_result["failures"] = [*source_complete.get("failures", []), {"stage": "direct_revalidation", "failure": "; ".join(reasons)}]
    write_json(output_package / "complete.json", complete_result, exclusive=True)
    return complete_result


def execute(source_root: Path, input_root: Path, output: Path, slot: str) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(f"Refusing to reuse direct revalidation output: {output}")
    output.mkdir(parents=True)
    source_summaries = []
    for index in range(4):
        summary = json.loads((source_root / f"shard_{index}" / "summary.json").read_text())
        if not summary.get("complete_result_grid") or summary.get("planned_packages") != 60 or summary.get("result_packages") != 60:
            raise ValueError(f"Incomplete direct source shard {index}")
        source_summaries.append(summary)
    results = []
    for index in range(4):
        source_shard = source_root / f"shard_{index}"
        for source_package in sorted((source_shard / "packages").glob("BLIND_*")):
            results.append(revalidate_package(source_package, input_root, output / f"shard_{index}" / "packages" / source_package.name, slot))
        shard_results = results[-60:]
        source_summary = source_summaries[index]
        summary = {
            **source_summary,
            "schema_version": "external_v5_direct_revalidated_shard_summary_v1",
            "sealed_packages": sum(row["status"] == "SEALED" for row in shard_results),
            "operational_failure_packages": sum(row["status"] != "SEALED" for row in shard_results),
            "vt_label_counts": dict(sorted(Counter(str(row["vt_label"]) for row in shard_results if row["status"] == "SEALED").items())),
            "source_summary_sha256": sha256_file(source_shard / "summary.json"),
            "direct_revalidation": "Complete candidate catalog chronology for C/V; no model calls",
            "complete_revalidation_grid": len(shard_results) == 60,
            "model_calls_by_revalidator": 0,
            "official_results_read": False,
        }
        write_json(output / f"shard_{index}" / "summary.json", summary, exclusive=True)
    result = {
        "schema_version": "external_v5_direct_revalidation_summary_v1",
        "slot": slot, "packages": len(results),
        "sealed_packages": sum(row["status"] == "SEALED" for row in results),
        "operational_failure_packages": sum(row["status"] != "SEALED" for row in results),
        "vt_label_counts": dict(sorted(Counter(str(row["vt_label"]) for row in results if row["status"] == "SEALED").items())),
        "model_calls_by_revalidator": 0, "official_results_read": False,
        "production_external_validity": "open", "icml_ready": False,
    }
    write_json(output / "summary.json", result, exclusive=True)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--slot", choices=["A", "B"], required=True)
    args = parser.parse_args()
    summary = execute(args.source_root, args.input_root, args.output, args.slot)
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
