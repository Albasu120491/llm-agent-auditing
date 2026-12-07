#!/usr/bin/env python3
"""Finalize VT cases after third adjudication, then join official outcomes."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from typing import Any

from external_v5_annotation import join_official_after_vt, make_annotation_case, verify_annotation_case
from external_v5_registry import canonical_json


def canonical_bytes(value: Any) -> bytes:
    return (canonical_json(value) + "\n").encode("utf-8")


def write_json(path: Path, value: Any, *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive:
        with path.open("xb") as handle:
            handle.write(canonical_bytes(value))
    else:
        path.write_bytes(canonical_bytes(value))


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _official(record: dict[str, Any], asset_root: Path) -> dict[str, Any]:
    retrieval_sha256 = hashlib.sha256(canonical_json(record).encode()).hexdigest()
    if record["retrieval"] != "DOWNLOADED_ATOMIC":
        return {
            "official_resolved": None, "official_source": "UNLINKED_RETAINED",
            "official_report_sha256": None, "official_retrieval_sha256": retrieval_sha256,
        }
    path = asset_root / record["relative_destination"]
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != record["sha256"]:
        raise ValueError(f"Official report hash mismatch: {path}")
    document = json.loads(data)
    resolved = document.get("resolved") if isinstance(document, dict) else None
    if resolved is None and isinstance(document, dict):
        for key in ("result", "evaluation", record["instance_id"]):
            value = document.get(key)
            if isinstance(value, dict) and isinstance(value.get("resolved"), bool):
                resolved = value["resolved"]
                break
    if not isinstance(resolved, bool):
        raise ValueError(f"Cannot extract boolean official resolved from {path}")
    return {
        "official_resolved": resolved, "official_source": record["uri"],
        "official_report_sha256": record["sha256"], "official_retrieval_sha256": retrieval_sha256,
    }


def execute(preparation: Path, acquisition_records: Path, asset_root: Path, output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(f"Refusing to reuse finalization output: {output}")
    preparation_summary = json.loads((preparation / "summary.json").read_text())
    work = [json.loads(line) for line in (preparation / "adjudication_work.jsonl").read_text().splitlines() if line.strip()]
    adjudication_dir = preparation / "adjudications"
    missing = [item["blind_package_id"] for item in work if not (adjudication_dir / f"{item['blind_package_id']}.json").is_file()]
    if missing:
        raise ValueError(f"Third adjudications are incomplete; official data will not be read: {missing}")
    cases = {}
    for path in sorted((preparation / "agreement_cases").glob("*.json")):
        case = json.loads(path.read_text())
        verify_annotation_case(case)
        cases[case["blind_package_id"]] = case
    for item in work:
        adjudication = json.loads((adjudication_dir / f"{item['blind_package_id']}.json").read_text())
        case = make_annotation_case(item["annotation_A"], item["annotation_B"], adjudication)
        verify_annotation_case(case)
        cases[item["blind_package_id"]] = case
    expected = preparation_summary["sealed_pairs"]
    if len(cases) != expected:
        raise ValueError(f"VT cases incomplete: {len(cases)}/{expected}")
    records = [json.loads(line) for line in acquisition_records.read_text().splitlines() if line.strip()]
    reports = {record["package_id"]: record for record in records if record["role"] == "report"}
    package_mapping = json.loads((preparation / "package_mapping.json").read_text())
    output.mkdir(parents=True)
    official_counts = Counter()
    cross_tab = Counter()
    for blind_id, case in sorted(cases.items()):
        package_id = package_mapping[blind_id]
        if package_id not in reports:
            raise ValueError(f"No retained report slot for {blind_id}")
        official = _official(reports[package_id], asset_root)
        joined = join_official_after_vt(case, official)
        verify_annotation_case(joined, require_official=True)
        write_json(output / "final_cases" / f"{blind_id}.json", joined, exclusive=True)
        official_counts[str(official["official_resolved"])] += 1
        cross_tab[f"{joined['vt_final']['vt_label']}|resolved={official['official_resolved']}"] += 1
    summary = {
        "schema_version": "external_v5_annotation_final_summary_v1",
        "retained_slots": 240,
        "sealed_and_official_joined_cases": len(cases),
        "vt_final_counts": dict(sorted(Counter(case["vt_final"]["vt_label"] for case in cases.values()).items())),
        "official_resolved_counts": dict(sorted(official_counts.items())),
        "vt_official_cross_tab": dict(sorted(cross_tab.items())),
        "raw_agreement_metrics": preparation_summary["raw_agreement_metrics"],
        "third_adjudications": len(work),
        "unsealed_A": preparation_summary["unsealed_A"],
        "unsealed_B": preparation_summary["unsealed_B"],
        "operational_status_by_arm": preparation_summary["operational_status_by_arm"],
        "official_reports_read_only_after_all_vt_sealed": True,
        "human_double_annotation": False,
        "independent_model_blind_annotation": True,
        "official_resolved_is_not_vt_gold": True,
        "production_external_validity": "open",
        "icml_ready": False,
    }
    write_json(output / "summary.json", summary)
    write_json(output / "final_freeze.json", {
        "summary_sha256": sha256_file(output / "summary.json"),
        "final_case_sha256": {path.name: sha256_file(path) for path in sorted((output / "final_cases").glob("*.json"))},
        "official_join_after_vt_proof_verified": True,
    })
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preparation", type=Path, required=True)
    parser.add_argument("--acquisition-records", type=Path, required=True)
    parser.add_argument("--asset-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = execute(args.preparation, args.acquisition_records, args.asset_root, args.output)
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
