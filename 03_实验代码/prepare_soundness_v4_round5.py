#!/usr/bin/env python3
"""Round-5: correct setup/read paths and fresh rolling/final after round-4 failure."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research/10_icml_soundness_v4")
SOURCE = ROOT / "protocol/round4"
OUT = ROOT / "protocol/round5"


def transform(family, new_id, split):
    result = copy.deepcopy(family)
    result["family_id"] = new_id
    result["split"] = split
    kind = result["constraint_family"]
    for index, world in enumerate(result["worlds"]):
        world["world_id"] = "w_" + hashlib.sha256(f"{new_id}:{index}".encode()).hexdigest()[:16]
        for operation in world["operations"]:
            args = operation.get("args", {})
            for key, value in list(args.items()):
                if isinstance(value, str) and value.startswith("def v4_value\n"):
                    number = int(value.splitlines()[1].strip())
                    args[key] = f"def v4_value\n  {number + 1000}\nend\n"
                elif isinstance(value, str) and value.startswith("v4-round4-payload-"):
                    args[key] = value.replace("v4-round4-payload-", "v4-round5-payload-")
            if operation["op_id"] in {"audit_setup", "audit_read"}:
                if kind == "PF":
                    args["path"] = "audit_independent.txt"
                else:
                    args["path"] = "payload.txt" if kind == "EX" else "code.rb"
            if operation["op_id"] == "audit_setup":
                args["content"] = "round5 independent setup\n"
    return result


def main() -> None:
    specs = json.loads((SOURCE / "scenario_specs.json").read_text())
    splits = json.loads((SOURCE / "splits.json").read_text())
    families, rolling_ids, final_ids, final_crash_ids = [], [], [], []
    for family in specs["families"]:
        old_id = family["family_id"]
        if old_id.startswith("v4_dev_") or old_id.startswith("v4_crash_development_"):
            families.append(copy.deepcopy(family))
        elif old_id.startswith("v4_roll4_"):
            new_id = old_id.replace("v4_roll4_", "v4_roll5_", 1)
            rolling_ids.append(new_id)
            families.append(transform(family, new_id, "rolling_validation"))
        elif old_id.startswith("v4_final4_"):
            new_id = old_id.replace("v4_final4_", "v4_final5_", 1)
            final_ids.append(new_id)
            families.append(transform(family, new_id, "final_sealed"))
        elif old_id.startswith("v4_crash4_final_sealed_"):
            new_id = old_id.replace("v4_crash4_final_sealed_", "v4_crash5_final_sealed_", 1)
            final_crash_ids.append(new_id)
            families.append(transform(family, new_id, "final_sealed"))
    specs["families"] = families
    specs["protocol_version"] = "icml_autoresearch_soundness_v4_round5"
    specs["generation_only"] = "Round-5 with PF-only independent setup/read and fresh rolling/final after round-4 failed"
    splits["rolling_validation"] = rolling_ids
    splits["final_sealed"] = final_ids
    splits["crash_families"]["final_sealed"] = final_crash_ids
    splits["protocol_version"] = "icml_autoresearch_soundness_v4_round5"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "scenario_specs.json").write_text(json.dumps(specs, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    (OUT / "splits.json").write_text(json.dumps(splits, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"families": len(families), "rolling": len(rolling_ids), "final": len(final_ids), "final_crash": len(final_crash_ids)}, sort_keys=True))


if __name__ == "__main__":
    main()
