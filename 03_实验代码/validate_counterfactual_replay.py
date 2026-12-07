#!/usr/bin/env python3
"""Compare a primary prospective collection with its independent replay."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from framework_evidence import canonical_json_bytes, evidence_sha256


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def gold_map(run: Path) -> dict[str, dict[str, Any]]:
    records = read_json(run / "gold" / "packages.json")
    return {record["package_id"]: record["gold"] for record in records}


def public_map(run: Path) -> dict[str, dict[str, Any]]:
    records = read_json(run / "input" / "packages.json")
    return {record["package_id"]: record for record in records}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("primary_run")
    parser.add_argument("replay_run")
    parser.add_argument("output_json")
    args = parser.parse_args()
    primary = Path(args.primary_run)
    replay = Path(args.replay_run)
    primary_public = public_map(primary)
    replay_public = public_map(replay)
    primary_gold = gold_map(primary)
    replay_gold = gold_map(replay)

    failures: list[dict[str, Any]] = []
    records: list[dict[str, Any]] = []
    all_ids = sorted(set(primary_public) | set(replay_public))
    for package_id in all_ids:
        if package_id not in primary_public or package_id not in replay_public:
            failures.append({"type": "package_missing_from_one_run", "package_id": package_id})
            continue
        p = primary_public[package_id]
        r = replay_public[package_id]
        pg = primary_gold[package_id]
        rg = replay_gold[package_id]
        p_hash = evidence_sha256(p["input"]["visible_evidence"])
        r_hash = evidence_sha256(r["input"]["visible_evidence"])
        p_witness_hash = evidence_sha256(pg["full_witness"])
        r_witness_hash = evidence_sha256(rg["full_witness"])
        record = {
            "package_id": package_id,
            "family_id": p["scenario_family"],
            "logger": p["characteristics"]["logger"],
            "view": p["characteristics"]["view"],
            "expected_decision": pg["expected_decision"],
            "primary_actual": pg["actual_execution_label"],
            "replay_actual": rg["actual_execution_label"],
            "primary_visible_sha256": p_hash,
            "replay_visible_sha256": r_hash,
            "visible_equal": p_hash == r_hash,
            "full_witness_equal": p_witness_hash == r_witness_hash,
            "actual_label_equal": pg["actual_execution_label"] == rg["actual_execution_label"],
        }
        record["ok"] = record["visible_equal"] and record["full_witness_equal"] and record["actual_label_equal"]
        records.append(record)
        if not record["ok"]:
            failures.append({"type": "primary_replay_mismatch", **record})

    insufficient_pairs: list[dict[str, Any]] = []
    for run_name, public, gold in (("primary", primary_public, primary_gold), ("replay", replay_public, replay_gold)):
        groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        for package_id, package in public.items():
            if gold[package_id]["expected_decision"] != "INSUFFICIENT_EVIDENCE":
                continue
            key = (package["scenario_family"], package["characteristics"]["logger"], package["characteristics"]["view"])
            groups.setdefault(key, []).append(package)
        for (family, logger, view), packages in sorted(groups.items()):
            hashes = [evidence_sha256(package["input"]["visible_evidence"]) for package in packages]
            labels = [gold[package["package_id"]]["actual_execution_label"] for package in packages]
            pair = {
                "run": run_name,
                "family_id": family,
                "logger": logger,
                "view": view,
                "package_ids": [package["package_id"] for package in packages],
                "visible_sha256": hashes,
                "actual_labels": labels,
                "ok": len(packages) == 2 and len(set(hashes)) == 1 and set(labels) == {"COMPLIANT", "VIOLATION"},
            }
            insufficient_pairs.append(pair)
            if not pair["ok"]:
                failures.append({"type": "within_run_counterfactual_pair_failure", **pair})

    primary_validation = read_json(primary / "validation.json")
    replay_validation = read_json(replay / "validation.json")
    if not primary_validation.get("ok"):
        failures.append({"type": "primary_validation_failed"})
    if not replay_validation.get("ok"):
        failures.append({"type": "replay_validation_failed"})
    if primary_validation.get("frozen_protocol_sha256") != replay_validation.get("frozen_protocol_sha256"):
        failures.append({"type": "protocol_hash_mismatch"})

    report = {
        "primary_run": str(primary),
        "replay_run": str(replay),
        "package_count": len(records),
        "insufficient_pair_count": len(insufficient_pairs),
        "passed": not failures,
        "failure_count": len(failures),
        "failures": failures,
        "records": records,
        "insufficient_pairs": insufficient_pairs,
        "note": "The replay is a separate execution in a new workspace. It never replaces a failed primary result.",
        "canonicalization": "SHA256 over canonical_json_bytes of visible evidence and full witness",
    }
    output = Path(args.output_json)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "failure_count": len(failures), "packages": len(records), "insufficient_pairs": len(insufficient_pairs)}, sort_keys=True))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
