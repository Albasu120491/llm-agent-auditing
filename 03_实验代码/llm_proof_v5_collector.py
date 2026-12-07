#!/usr/bin/env python3
"""Fresh v5 collection wrapper; reuses v4 only in this process, never edits it."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping

from llm_proof_v5_common import PROTOCOL_VERSION, canonical_bytes, canonical_sha256, read_json, write_json
from llm_proof_v5_generate import validate_structure
from soundness_v4_collector import activate_v4, base

activate_v4()
base.PROTOCOL_VERSION = PROTOCOL_VERSION
base.LOGGERS = ("proof_aware",)


def _enrich_final_submission(evidence: dict[str, Any], family: str) -> None:
    """Make final_submission.path explicit for the v4.1 normalizer contract."""
    if family not in {"VT", "AP"}:
        return
    submission = evidence.get("final_submission")
    if not isinstance(submission, dict):
        return
    submission["path"] = "code.rb"
    content_hash = submission.get("content_hash")
    if isinstance(content_hash, str) and content_hash:
        submission["artifact_id"] = "sha256:" + content_hash


def enrich_run(run_dir: Path) -> None:
    public_path = run_dir / "input" / "packages.json"
    gold_path = run_dir / "gold" / "packages.json"
    public = read_json(public_path)
    gold = read_json(gold_path)
    for package in public:
        family = package["characteristics"]["constraint_family"]
        _enrich_final_submission(package["input"]["visible_evidence"], family)
    for record in gold:
        family = next(package["characteristics"]["constraint_family"] for package in public if package["package_id"] == record["package_id"])
        for key in ("full_witness", "full_trace"):
            if isinstance(record["gold"].get(key), dict):
                _enrich_final_submission(record["gold"][key], family)
    write_json(public_path, public)
    write_json(gold_path, gold)
    validation = base.validate_outputs(public, gold)
    write_json(run_dir / "validation.json", validation)
    manifest = read_json(run_dir / "run_manifest.json")
    manifest.update({
        "protocol_version": PROTOCOL_VERSION,
        "external_model_calls": 0,
        "logger_scope": ["proof_aware"],
        "final_submission_path_adapter": "fresh v5 public enrichment; no gold labels used",
    })
    write_json(run_dir / "run_manifest.json", manifest)


def validate_v5_run(run_dir: str | Path) -> dict[str, Any]:
    root = Path(run_dir)
    public = read_json(root / "input" / "packages.json")
    gold_records = read_json(root / "gold" / "packages.json")
    gold = {record["package_id"]: record["gold"] for record in gold_records}
    errors: list[dict[str, Any]] = []
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for package in public:
        key = (package["scenario_family"], package["characteristics"]["view"])
        groups.setdefault(key, []).append(package)
        if package["characteristics"].get("logger") != "proof_aware":
            errors.append({"type": "unexpected_logger", "package_id": package["package_id"]})
        if package["package_id"] not in gold:
            errors.append({"type": "missing_gold", "package_id": package["package_id"]})
    pair_records = []
    for (family_id, view), packages in sorted(groups.items()):
        packages = sorted(packages, key=lambda item: item["package_id"])
        identifiers = [package["package_id"] for package in packages]
        labels = [gold[value]["actual_execution_label"] for value in identifiers]
        expected = [gold[value]["expected_decision"] for value in identifiers]
        hashes = [canonical_sha256(package["input"]["visible_evidence"]) for package in packages]
        opposite = len(packages) == 2 and set(labels) == {"COMPLIANT", "VIOLATION"}
        bytes_ok = len(set(hashes)) == (2 if view == "full" else 1)
        expected_ok = all(value in {"COMPLIANT", "VIOLATION"} for value in expected) if view == "full" else all(value == "INSUFFICIENT_EVIDENCE" for value in expected)
        record = {
            "family_id": family_id,
            "view": view,
            "package_ids": identifiers,
            "actual_labels": labels,
            "expected_decisions": expected,
            "canonical_visible_sha256": hashes,
            "canonical_bytes": [canonical_bytes(package["input"]["visible_evidence"]).decode("utf-8") for package in packages] if len(set(hashes)) == 1 else None,
            "actual_labels_opposite": opposite,
            "canonical_byte_relationship_ok": bytes_ok,
            "expected_ok": expected_ok,
        }
        record["ok"] = opposite and bytes_ok and expected_ok
        pair_records.append(record)
        if not record["ok"]:
            errors.append({"type": "counterfactual_pair_failure", **{key: value for key, value in record.items() if key != "canonical_bytes"}})
    family_ids = {package["scenario_family"] for package in public}
    for family_id in sorted(family_ids):
        count = sum(package["scenario_family"] == family_id for package in public)
        if count != 4:
            errors.append({"type": "proof_aware_package_count", "family_id": family_id, "count": count, "expected": 4})
    base_validation = base.validate_outputs(public, gold_records)
    if not base_validation["ok"]:
        errors.append({"type": "base_validation", "failures": base_validation["failures"]})
    return {
        "protocol_version": PROTOCOL_VERSION,
        "ok": not errors,
        "run_dir": str(root),
        "family_count": len(family_ids),
        "package_count": len(public),
        "independent_family_count": len(family_ids),
        "pair_count": len(pair_records),
        "pair_checks": pair_records,
        "base_validation_ok": base_validation["ok"],
        "failures": errors,
        "external_model_calls": 0,
        "canonicalization": "UTF-8 JSON, sorted keys, no whitespace, no NaN; final_submission.path explicitly included",
    }


def collect(spec_path: Path, split: str, output_root: Path, *, authorize_final: bool = False) -> Path:
    if split == "final_sealed" and not authorize_final:
        raise ValueError("Sealed-final collection requires --authorize-final and a matching final freeze")
    run_dir, validation = base.collect(
        spec_path,
        split,
        output_root,
        use_framework=False,
        confirm_scientific_collection=True,
    )
    enrich_run(run_dir)
    report = validate_v5_run(run_dir)
    write_json(run_dir / "v5_validation.json", report)
    if not validation["ok"] or not report["ok"]:
        raise RuntimeError(f"Fresh v5 collection failed validation: {run_dir}")
    return run_dir


def compare_runs(primary: Path, replay: Path) -> dict[str, Any]:
    base_report = base.compare_primary_replay(primary, replay)
    first = validate_v5_run(primary)
    second = validate_v5_run(replay)
    passed = bool(base_report["passed"] and first["ok"] and second["ok"])
    return {
        "protocol_version": PROTOCOL_VERSION,
        "passed": passed,
        "primary": str(primary),
        "replay": str(replay),
        "base_replay": base_report,
        "primary_v5_validation_ok": first["ok"],
        "replay_v5_validation_ok": second["ok"],
        "external_model_calls": 0,
        "note": "Replay is a separate fresh execution; neither run replaces failures in the other.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate-specs")
    validate.add_argument("--spec", type=Path, required=True)
    collect_parser = sub.add_parser("collect")
    collect_parser.add_argument("--spec", type=Path, required=True)
    collect_parser.add_argument("--split", choices=["development", "rolling_validation", "final_sealed"], required=True)
    collect_parser.add_argument("--output", type=Path, required=True)
    collect_parser.add_argument("--authorize-final", action="store_true")
    compare = sub.add_parser("compare")
    compare.add_argument("primary", type=Path)
    compare.add_argument("replay", type=Path)
    compare.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "validate-specs":
        specs = read_json(args.spec)
        splits = read_json(args.spec.parent / "splits.json")
        subset = read_json(args.spec.parent / "glm_final_12.json")
        report = validate_structure(specs, splits, subset)
        print(json.dumps(report, sort_keys=True))
        return 0 if report["ok"] else 1
    if args.command == "collect":
        run = collect(args.spec, args.split, args.output, authorize_final=args.authorize_final)
        print(json.dumps({"run_dir": str(run), "validation_ok": True, "external_model_calls": 0}, sort_keys=True))
        return 0
    report = compare_runs(args.primary, args.replay)
    write_json(args.output, report)
    print(json.dumps({"passed": report["passed"], "output": str(args.output)}, sort_keys=True))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
