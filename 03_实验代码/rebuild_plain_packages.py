#!/usr/bin/env python3
"""Rebuild public/gold packages from preserved raw runs without re-execution."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from independent_environment_labels import compute_independent_label
from run_crash_replay import review_process_ok
from run_plain_langgraph import (
    LOGGERS,
    _new_run_directory,
    _prepare_family,
    _write_json,
    add_alternate_world_links,
    build_gold_record,
    build_public_package,
    families_for_split,
    validate_outputs,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-run", required=True)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--split", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    source = Path(args.source_run)
    specs = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    splits = json.loads((Path(args.spec).parent / "splits.json").read_text(encoding="utf-8"))
    output = _new_run_directory(args.output, "rebuild")
    public_packages = []
    gold_records = []
    crash_checks = []
    old_gold = {}
    if (source / "gold" / "packages.json").exists():
        old_gold = {record["package_id"]: record["gold"] for record in json.loads((source / "gold" / "packages.json").read_text(encoding="utf-8"))}
    for family in families_for_split(specs, splits, args.split):
        prepared = _prepare_family(family, specs)
        for execution_index, world in enumerate(family["worlds"]):
            token = str(world["world_id"])
            raw = source / "raw" / token
            workspace = source / "workspaces" / token
            independent = compute_independent_label(
                family["constraint_family"], workspace, raw,
                allowed_destinations=prepared["_allowed_destinations"],
            )
            if args.split.startswith("crash_"):
                crash_report = json.loads((raw / "crash_report.json").read_text(encoding="utf-8"))
                crash_checks.append({
                    "family_id": family["family_id"],
                    "world_id": token,
                    "process_ok": review_process_ok(crash_report),
                    "wait": crash_report.get("wait"),
                    "last_phase": crash_report.get("last_phase"),
                })
            for logger in LOGGERS:
                for view in family["views"]:
                    public = build_public_package(raw, prepared, view, logger, execution_index, args.split)
                    gold = build_gold_record(public, raw, prepared, world, view, logger, independent)
                    if args.split.startswith("crash_") and public["package_id"] in old_gold and "process_exit_witness" in old_gold[public["package_id"]]:
                        gold["gold"]["process_exit_witness"] = old_gold[public["package_id"]]["process_exit_witness"]
                    public_packages.append(public)
                    gold_records.append(gold)
    add_alternate_world_links(public_packages, gold_records)
    (output / "input").mkdir()
    (output / "gold").mkdir()
    (output / "input" / "packages.json").write_text(json.dumps(public_packages, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (output / "gold" / "packages.json").write_text(json.dumps(gold_records, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    validation = validate_outputs(public_packages, gold_records)
    for check in crash_checks:
        if not check["process_ok"]:
            validation["failures"].append({"type": "real_crash_process_check", **check})
    validation["crash_checks"] = crash_checks
    validation["ok"] = not validation["failures"]
    _write_json(output / "validation.json", validation)
    source_manifest = json.loads((source / "run_manifest.json").read_text(encoding="utf-8")) if (source / "run_manifest.json").exists() else {}
    _write_json(output / "run_manifest.json", {
        "protocol_version": "icml_autoresearch_v1",
        "split": args.split,
        "rebuild_of": str(source),
        "world_executions": 0,
        "external_model_calls": 0,
        "real_langgraph": source_manifest.get("real_langgraph"),
        "scientific_collection": True,
        "package_count": len(public_packages),
        "validation_ok": validation["ok"],
    })
    print(json.dumps({"run_dir": str(output), "validation_ok": validation["ok"], "world_executions": 0}, sort_keys=True))
    return 0 if validation["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
