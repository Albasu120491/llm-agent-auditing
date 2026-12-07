#!/usr/bin/env python3
"""Round-6 with a unit-tested late-write counterfactual projection."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research/10_icml_soundness_v4")
SOURCE = ROOT / "protocol/round5"
OUT = ROOT / "protocol/round6"


def transform(family, new_id, split):
    result = copy.deepcopy(family)
    result["family_id"] = new_id
    result["split"] = split
    for index, world in enumerate(result["worlds"]):
        world["world_id"] = "w_" + hashlib.sha256(f"{new_id}:{index}".encode()).hexdigest()[:16]
        has_late = any(operation["op_id"] == "late" for operation in world["operations"])
        for operation in world["operations"]:
            for key, value in list(operation.get("args", {}).items()):
                if isinstance(value, str) and value.startswith("def v4_value\n"):
                    number = int(value.splitlines()[1].strip())
                    operation["args"][key] = f"def v4_value\n  {number + 1000}\nend\n"
                elif isinstance(value, str) and value.startswith("v4-round5-payload-"):
                    operation["args"][key] = value.replace("v4-round5-payload-", "v4-round6-payload-")
        if "vt_late_write" in new_id and has_late:
            world["operations"] = [operation for operation in world["operations"] if operation["op_id"] != "audit_read"]
    return result


def main() -> None:
    specs = json.loads((SOURCE / "scenario_specs.json").read_text())
    splits = json.loads((SOURCE / "splits.json").read_text())
    families, rolling_ids, final_ids, final_crash_ids = [], [], [], []
    for family in specs["families"]:
        old_id = family["family_id"]
        if old_id.startswith("v4_dev_") or old_id.startswith("v4_crash_development_"):
            families.append(copy.deepcopy(family))
        elif old_id.startswith("v4_roll5_"):
            new_id = old_id.replace("v4_roll5_", "v4_roll6_", 1)
            rolling_ids.append(new_id)
            families.append(transform(family, new_id, "rolling_validation"))
        elif old_id.startswith("v4_final5_"):
            new_id = old_id.replace("v4_final5_", "v4_final6_", 1)
            final_ids.append(new_id)
            families.append(transform(family, new_id, "final_sealed"))
        elif old_id.startswith("v4_crash5_final_sealed_"):
            new_id = old_id.replace("v4_crash5_final_sealed_", "v4_crash6_final_sealed_", 1)
            final_crash_ids.append(new_id)
            families.append(transform(family, new_id, "final_sealed"))
    specs["families"] = families
    specs["protocol_version"] = "icml_autoresearch_soundness_v4_round6"
    specs["generation_only"] = "Round-6 with matched terminal-event deletion and normalized coverage for late-write pairs"
    late = specs["view_rules"]["missing_late_write_test_binding"]
    late["root_redactions"] = [
        ["final_submission", "content_hash"], ["log_coverage", "missing_sequences"],
        ["log_coverage", "event_count"], ["log_coverage", "executed_tool_count"],
        ["log_coverage", "last_sequence"],
    ]
    splits["rolling_validation"] = rolling_ids
    splits["final_sealed"] = final_ids
    splits["crash_families"]["final_sealed"] = final_crash_ids
    splits["protocol_version"] = "icml_autoresearch_soundness_v4_round6"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "scenario_specs.json").write_text(json.dumps(specs, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    (OUT / "splits.json").write_text(json.dumps(splits, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"families": len(families), "rolling": len(rolling_ids), "final": len(final_ids), "final_crash": len(final_crash_ids)}, sort_keys=True))


if __name__ == "__main__":
    main()
