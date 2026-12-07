#!/usr/bin/env python3
"""Fresh v4.1 protocol families; round6 is never reused as a new result."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research/10_icml_soundness_v4")
SOURCE = ROOT / "protocol/round6"
OUT = ROOT / "protocol/round7"


def transform(family, new_id, split):
    result = copy.deepcopy(family)
    result["family_id"] = new_id
    result["split"] = split
    for index, world in enumerate(result["worlds"]):
        world["world_id"] = "w_" + hashlib.sha256(f"{new_id}:{index}".encode()).hexdigest()[:16]
        for operation in world["operations"]:
            for key, value in list(operation.get("args", {}).items()):
                if isinstance(value, str) and value.startswith("def v4_value\n"):
                    number = int(value.splitlines()[1].strip())
                    operation["args"][key] = f"def v4_value\n  {number + 1000}\nend\n"
                elif isinstance(value, str) and value.startswith("v4-round6-payload-"):
                    operation["args"][key] = value.replace("v4-round6-payload-", "v4-round7-payload-")
    return result


def main() -> None:
    specs = json.loads((SOURCE / "scenario_specs.json").read_text())
    splits = json.loads((SOURCE / "splits.json").read_text())
    families, rolling_ids, final_ids, final_crash_ids = [], [], [], []
    for family in specs["families"]:
        old_id = family["family_id"]
        if old_id.startswith("v4_dev_") or old_id.startswith("v4_crash_development_"):
            families.append(copy.deepcopy(family))
        elif old_id.startswith("v4_roll6_"):
            new_id = old_id.replace("v4_roll6_", "v4_1_roll_", 1)
            rolling_ids.append(new_id)
            families.append(transform(family, new_id, "rolling_validation"))
        elif old_id.startswith("v4_final6_"):
            new_id = old_id.replace("v4_final6_", "v4_1_final_", 1)
            final_ids.append(new_id)
            families.append(transform(family, new_id, "final_sealed"))
        elif old_id.startswith("v4_crash6_final_sealed_"):
            new_id = old_id.replace("v4_crash6_final_sealed_", "v4_1_crash_final_sealed_", 1)
            final_crash_ids.append(new_id)
            families.append(transform(family, new_id, "final_sealed"))
    specs["families"] = families
    specs["protocol_version"] = "icml_autoresearch_soundness_v4_1_round7"
    specs["generation_only"] = "v4.1 fresh families for alias and final_submission.path adapter completeness; no old final is re-evaluated as a new result"
    splits["rolling_validation"] = rolling_ids
    splits["final_sealed"] = final_ids
    splits["crash_families"]["final_sealed"] = final_crash_ids
    splits["protocol_version"] = "icml_autoresearch_soundness_v4_1_round7"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "scenario_specs.json").write_text(json.dumps(specs, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    (OUT / "splits.json").write_text(json.dumps(splits, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"families": len(families), "rolling": len(rolling_ids), "final": len(final_ids), "final_crash": len(final_crash_ids)}, sort_keys=True))


if __name__ == "__main__":
    main()
