#!/usr/bin/env python3
"""Generate deterministic local external-v5 fixtures and protocol artifacts."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from typing import Any

from external_v5_acquisition import RunPodAcquisitionAdapter
from external_v5_fixture import make_fixture_campaign
from external_v5_leakage import leakage_findings
from external_v5_registry import canonical_json
from external_v5_prospective import make_prospective_campaign
from external_v5_summarize import summarize_external


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def generate_external_fixture(external_root: Path, *, include_prospective: bool = False) -> dict[str, Path]:
    campaign = make_fixture_campaign()
    protocol = external_root / "protocol"
    outputs = {
        "frame": external_root / "fixtures/instance_frame.json",
        "registry": protocol / "run_pool.json",
        "exclusions": protocol / "legacy_exclusions.json",
        "sampling_spec": protocol / "sampling_spec.json",
        "sample": protocol / "sample_manifest.json",
        "inventory_queue": protocol / "inventory_queue.json",
        "vt_queue": protocol / "vt_queue.json",
        "official_queue": protocol / "official_linkable_queue.json",
        "glm": protocol / "glm_subset.json",
    }
    values = {
        "frame": campaign["frame"], "registry": campaign["registry"],
        "exclusions": campaign["exclusions"], "sampling_spec": campaign["sampling_spec"],
        "sample": campaign["sample"], "inventory_queue": campaign["queues"]["inventory"],
        "vt_queue": campaign["queues"]["vt"],
        "official_queue": campaign["queues"]["official_linkable"], "glm": campaign["glm"],
    }
    for name, path in outputs.items():
        write_json(path, values[name])
    acquisition_plan = RunPodAcquisitionAdapter.plan(campaign["inventory"])
    outputs["acquisition_plan"] = protocol / "acquisition_plan.json"
    write_json(outputs["acquisition_plan"], {
        "fixture_only": True, "network_execution": "NOT_REQUESTED",
        "action_count": len(acquisition_plan), "actions": acquisition_plan,
    })
    public_inputs = [row["public_input"] for row in campaign["queues"]["vt"]["records"]]
    outputs["leakage"] = external_root / "results/leakage_report.json"
    write_json(outputs["leakage"], {
        "scope": "VT public_input only; no gold or official content exists in this fixture",
        "findings": leakage_findings(public_inputs), "passed": not leakage_findings(public_inputs),
    })
    inventory = campaign["inventory"]
    outputs["fixture_inventory"] = external_root / "results/fixture_inventory_summary.json"
    write_json(outputs["fixture_inventory"], {
        "fixture_only": True, "official_observation_claim": False,
        "packages": len(inventory),
        "missing_or_unknown_assets": {
            role: sum(row["assets"][role]["exists"] is not True for row in inventory)
            for role in ("trajectory", "patch", "report", "test_output")
        },
        "empty_patch": sum(row["patch_state"] == "EMPTY_RETAINED" for row in inventory),
        "missing_patch": sum(row["patch_state"] == "MISSING_RETAINED" for row in inventory),
        "abnormal_terminal_state": sum(row["terminal_state"] == "ABNORMAL" for row in inventory),
        "trajectory_over_8MiB": sum(
            (row["assets"]["trajectory"]["bytes"] or 0) > 8 * 1024 * 1024 for row in inventory
        ),
        "all_retained": all(row["retained"] for row in inventory),
        "actual_downloads": 0, "actual_download_bytes": 0,
        "queue_counts": {name: queue["count"] for name, queue in campaign["queues"].items()},
        "glm_stratum_counts": dict(Counter(row["run_id"] for row in campaign["glm"]["packages"])),
    })
    if include_prospective:
        project_root = Path(__file__).resolve().parents[1]
        prospective = make_prospective_campaign(project_root)
        prospective_outputs = {
            "prospective_frame": protocol / "prospective_frame_provenance.json",
            "prospective_sample": protocol / "prospective_sample_manifest.json",
            "prospective_inventory_queue": protocol / "prospective_inventory_queue.json",
            "prospective_vt_queue": protocol / "prospective_vt_queue.json",
            "prospective_official_queue": protocol / "prospective_official_linkable_queue.json",
            "prospective_glm": protocol / "prospective_glm_subset.json",
            "prospective_acquisition_plan": protocol / "prospective_acquisition_plan.json",
        }
        prospective_values = {
            "prospective_frame": prospective["frame_provenance"],
            "prospective_sample": prospective["sample"],
            "prospective_inventory_queue": prospective["queues"]["inventory"],
            "prospective_vt_queue": prospective["queues"]["vt"],
            "prospective_official_queue": prospective["queues"]["official_linkable"],
            "prospective_glm": prospective["glm"],
            "prospective_acquisition_plan": prospective["acquisition_plan"],
        }
        for name, path in prospective_outputs.items():
            write_json(path, prospective_values[name])
        outputs.update(prospective_outputs)
    outputs["summary"] = external_root / "results/summary.json"
    write_json(outputs["summary"], summarize_external(external_root))
    return outputs


def main() -> int:
    default_root = Path(__file__).resolve().parents[1] / "15_icml_completion/external"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--external-root", type=Path, default=default_root)
    parser.add_argument("--check", action="store_true", help="Verify deterministic regeneration in memory")
    args = parser.parse_args()
    if args.check:
        campaign = make_fixture_campaign()
        checks = {
            "sample_manifest.json": campaign["sample"],
            "inventory_queue.json": campaign["queues"]["inventory"],
            "vt_queue.json": campaign["queues"]["vt"],
            "official_linkable_queue.json": campaign["queues"]["official_linkable"],
            "glm_subset.json": campaign["glm"],
        }
        mismatches = []
        for name, expected in checks.items():
            path = args.external_root / "protocol" / name
            actual = json.loads(path.read_text(encoding="utf-8"))
            if canonical_json(actual) != canonical_json(expected):
                mismatches.append(name)
        if (args.external_root / "protocol/prospective_sample_manifest.json").exists():
            prospective = make_prospective_campaign(Path(__file__).resolve().parents[1])
            prospective_checks = {
                "prospective_sample_manifest.json": prospective["sample"],
                "prospective_inventory_queue.json": prospective["queues"]["inventory"],
                "prospective_vt_queue.json": prospective["queues"]["vt"],
                "prospective_official_linkable_queue.json": prospective["queues"]["official_linkable"],
                "prospective_glm_subset.json": prospective["glm"],
                "prospective_acquisition_plan.json": prospective["acquisition_plan"],
            }
            for name, expected in prospective_checks.items():
                path = args.external_root / "protocol" / name
                actual = json.loads(path.read_text(encoding="utf-8"))
                if canonical_json(actual) != canonical_json(expected):
                    mismatches.append(name)
        print(json.dumps({"passed": not mismatches, "mismatches": mismatches}, sort_keys=True))
        return 0 if not mismatches else 1
    outputs = generate_external_fixture(args.external_root, include_prospective=True)
    print(json.dumps({
        "fixture_only": False, "prospective_frame": "existing official cached 500-instance listing",
        "synthetic_test_fixtures_also_written": True,
        "instances": 80, "package_slots": 240, "glm_packages": 60,
        "downloads": 0, "model_calls": 0, "cloud_resources_created": 0,
        "outputs": {name: str(path) for name, path in outputs.items()},
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
