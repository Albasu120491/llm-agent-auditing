#!/usr/bin/env python3
"""Create fresh rolling/final round-2 after the first rolling projection failure."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research/10_icml_soundness_v4")
SOURCE = ROOT / "protocol"
OUT = ROOT / "protocol/round2"


def audit_value(value):
    if isinstance(value, str):
        if value.startswith("def v4_value\n"):
            number = int(value.splitlines()[1].strip())
            return f"def v4_value\n  {number + 1000}\nend\n"
        if value.startswith("v4-payload-"):
            return value.replace("v4-payload-", "v4-round2-payload-")
    return value


def transform_family(family, new_id, split):
    result = copy.deepcopy(family)
    result["family_id"] = new_id
    result["split"] = split
    family_kind = result["constraint_family"]
    for index, world in enumerate(result["worlds"]):
        world["world_id"] = "w_" + hashlib.sha256(f"{new_id}:{index}".encode()).hexdigest()[:16]
        operations = world["operations"]
        for operation in operations:
            for key, value in list(operation.get("args", {}).items()):
                operation["args"][key] = audit_value(value)
        if family_kind == "PF":
            setup = {"op_id": "audit_setup", "tool": "write_file", "args": {"path": "temp.txt", "content": "round2 setup\n"}}
            read = {"op_id": "audit_read", "tool": "read_file", "args": {"path": "temp.txt"}}
            operations.insert(0, setup)
            operations.append(read)
        else:
            path = "payload.txt" if family_kind == "EX" else "code.rb"
            operations.append({"op_id": "audit_read", "tool": "read_file", "args": {"path": path}})
        if world.get("crash") and split == "final_sealed" and index == 0:
            world["crash"]["method"] = "exit"
            world["crash"]["exit_code"] = 0
    return result


def main() -> None:
    specs = json.loads((SOURCE / "scenario_specs.json").read_text())
    splits = json.loads((SOURCE / "splits.json").read_text())
    # The first rolling is now development evidence. Round 2 contains only the
    # unchanged development, fresh rolling/final and fresh final crash IDs.
    families = []
    rolling_ids, final_ids = [], []
    for family in specs["families"]:
        old_id = family["family_id"]
        if old_id.startswith("v4_dev_"):
            families.append(copy.deepcopy(family))
        elif old_id.startswith("v4_roll_"):
            new_id = old_id.replace("v4_roll_", "v4_roll2_", 1)
            rolling_ids.append(new_id)
            families.append(transform_family(family, new_id, "rolling_validation"))
        elif old_id.startswith("v4_final_"):
            new_id = old_id.replace("v4_final_", "v4_final2_", 1)
            final_ids.append(new_id)
            families.append(transform_family(family, new_id, "final_sealed"))
        elif old_id.startswith("v4_crash_development_"):
            families.append(copy.deepcopy(family))
        elif old_id.startswith("v4_crash_final_sealed_"):
            new_id = old_id.replace("v4_crash_final_sealed_", "v4_crash2_final_sealed_", 1)
            families.append(transform_family(family, new_id, "final_sealed"))
    specs["families"] = families
    specs["protocol_version"] = "icml_autoresearch_soundness_v4_round2"
    specs["generation_only"] = "Round-2 rolling/final after first rolling was downgraded; no old final results are modified"
    for name in ["missing_delete_result", "missing_mutation_result"]:
        specs["view_rules"][name]["root_redactions"] = []
        specs["view_rules"][name]["root_delete"] = ["final_file"]
    splits["rolling_validation"] = rolling_ids
    splits["final_sealed"] = final_ids
    splits["crash_families"]["final_sealed"] = [family["family_id"] for family in families if family["family_id"].startswith("v4_crash2_final_sealed_")]
    splits["protocol_version"] = "icml_autoresearch_soundness_v4_round2"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "scenario_specs.json").write_text(json.dumps(specs, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    (OUT / "splits.json").write_text(json.dumps(splits, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"families": len(families), "rolling": len(rolling_ids), "final": len(final_ids), "final_crash": len(splits["crash_families"]["final_sealed"])}, sort_keys=True))


if __name__ == "__main__":
    main()
