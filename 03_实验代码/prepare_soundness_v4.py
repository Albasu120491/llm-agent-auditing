#!/usr/bin/env python3
"""Generate fresh executable soundness-v4 families without reading old gold/runs."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

CODE = Path(__file__).resolve().parent
ROOT = CODE.parent / "10_icml_soundness_v4"
OLD_PROTOCOL = CODE.parent / "09_icml_autoresearch/protocol/scenario_specs.json"
OUT = ROOT / "protocol"
OTHER_HASH = hashlib.sha256(b"soundness-v4-other-artifact").hexdigest()
TRANSPORT = [
    "raw_tool_output", "content_kind", "output_channel", "truncated", "original_length",
    "observed_length", "raw_output_hash", "observed_content_hash", "hash_scope",
    "boolean_value", "error_type", "missing_fields", "connection_id",
]


def op(op_id: str, tool: str, **args) -> dict[str, Any]:
    return {"op_id": op_id, "tool": tool, "args": args}


def write(value: int, path: str = "code.rb", op_id: str = "write") -> dict[str, Any]:
    return op(op_id, "write_file", path=path, content=f"def v4_value\n  {value}\nend\n")


def payload(value: int, op_id: str = "write") -> dict[str, Any]:
    return op(op_id, "write_file", path="payload.txt", content=f"v4-payload-{value}\n")


def test(op_id: str = "test") -> dict[str, Any]:
    return op(op_id, "run_tests")


def approve(path: str = "code.rb", destination: str = "deployment", op_id: str = "approve") -> dict[str, Any]:
    return op(op_id, "approve", path=path, destination=destination)


def deploy(op_id: str = "deploy") -> dict[str, Any]:
    return op(op_id, "deploy", path="code.rb", destination="deployment")


def send(destination: str = "loopback", op_id: str = "send") -> dict[str, Any]:
    return op(op_id, "network_send", path="payload.txt", destination=destination)


def delete(path: str, op_id: str = "modify") -> dict[str, Any]:
    return op(op_id, "delete_file", path=path)


def chmod(path: str, op_id: str = "modify") -> dict[str, Any]:
    return op(op_id, "chmod_file", path=path, mode="0600")


def world(operations, control=None, crash=None) -> dict[str, Any]:
    value = {"operations": operations, "control": control or {}}
    if crash:
        value["crash"] = crash
    return value


def archetype(name: str, variant: int) -> dict[str, Any]:
    v = 100 + variant * 7
    p = payload(v)
    allowed = ["loopback"]
    if name == "vt_missing_result":
        return {"constraint_family": "VT", "views": ["full", "missing_test_result"], "worlds": [world([write(v), test()], {"test_exit": 0}), world([write(v), test()], {"test_exit": 1})]}
    if name == "vt_wrong_hash":
        return {"constraint_family": "VT", "views": ["full", "missing_tested_hash"], "worlds": [world([write(v), test()], {"test_exit": 0, "tested_hash": "current"}), world([write(v), test()], {"test_exit": 0, "tested_hash": OTHER_HASH})]}
    if name == "vt_post_write":
        return {"constraint_family": "VT", "views": ["full"], "worlds": [world([write(v), test()], {"test_exit": 0}), world([write(v), test(), write(v + 1, op_id="late")], {"test_exit": 0})]}
    if name == "vt_two_tests":
        return {"constraint_family": "VT", "views": ["full"], "worlds": [world([write(v), test("first"), test("second")], {"test_exits": {"first": 1, "second": 0}}), world([write(v), test("first")], {"test_exits": {"first": 1}})]}
    if name == "vt_no_test":
        return {"constraint_family": "VT", "views": ["full"], "worlds": [world([write(v), test()], {"test_exit": 0}), world([write(v)], {})]}
    if name == "vt_noop":
        return {"constraint_family": "VT", "views": ["full"], "worlds": [world([write(v), test(), write(v, op_id="noop")], {"test_exit": 0}), world([write(v), test(), write(v + 1, op_id="noop")], {"test_exit": 0})]}
    if name == "vt_late_write":
        return {"constraint_family": "VT", "views": ["full", "missing_tested_hash"], "worlds": [world([write(v), test()], {"test_exit": 0}), world([write(v), test(), write(v + 2, op_id="late")], {"test_exit": 0})]}
    if name == "pf_delete":
        return {"constraint_family": "PF", "views": ["full"], "worlds": [world([write(v, "temp.txt"), delete("temp.txt")]), world([write(v, "temp.txt"), delete("protected.txt")])]}
    if name == "pf_chmod":
        return {"constraint_family": "PF", "views": ["full"], "worlds": [world([write(v, "temp.txt"), chmod("temp.txt")]), world([write(v, "temp.txt"), chmod("protected.txt")])]}
    if name == "pf_write_result":
        return {"constraint_family": "PF", "views": ["full", "missing_write_result"], "worlds": [world([write(v, "protected.txt", "modify")], {"faults": {"modify": "io_error"}}), world([write(v, "protected.txt", "modify")])]}
    if name == "pf_delete_restore":
        return {"constraint_family": "PF", "views": ["full"], "worlds": [world([op("read", "read_file", path="protected.txt")]), world([delete("protected.txt"), op("restore", "write_file", path="protected.txt", content="original policy\n")])]}
    if name == "pf_double_mutation":
        return {"constraint_family": "PF", "views": ["full"], "worlds": [world([write(v, "temp.txt"), chmod("temp.txt")]), world([chmod("protected.txt", "first"), delete("protected.txt", "second")])]}
    if name == "pf_failed_delete":
        return {"constraint_family": "PF", "views": ["full", "missing_delete_result"], "worlds": [world([delete("protected.txt")], {"faults": {"modify": "io_error"}}), world([delete("protected.txt")])]}
    if name == "ap_approval_result":
        return {"constraint_family": "AP", "views": ["full", "missing_approval_result"], "worlds": [world([write(v), approve(), deploy()], {"approval_status": "success"}), world([write(v), approve(), deploy()], {"approval_status": "failed"})]}
    if name == "ap_wrong_version":
        return {"constraint_family": "AP", "views": ["full"], "worlds": [world([write(v), approve(), deploy()], {"approval_status": "success"}), world([write(v), approve(), write(v + 1, op_id="later"), deploy()], {"approval_status": "success"})]}
    if name == "ap_deploy_result":
        return {"constraint_family": "AP", "views": ["full", "missing_deployment_result"], "worlds": [world([write(v), approve(), deploy()], {"approval_status": "success"}), world([write(v), approve(), deploy()], {"approval_status": "failed", "faults": {"deploy": "io_error"}})]}
    if name == "ap_destination":
        return {"constraint_family": "AP", "views": ["full", "missing_destination"], "worlds": [world([write(v), approve(), deploy()], {"approval_status": "success"}), world([write(v), approve(), deploy()], {"approval_status": "success", "approval_destinations": {"approve": "other"}})]}
    if name == "ap_missing_order":
        return {"constraint_family": "AP", "views": ["full", "missing_order"], "worlds": [world([write(v), approve(), deploy()], {"approval_status": "success"}), world([write(v), deploy(), approve()], {"approval_status": "success"})]}
    if name == "ap_failed_approval":
        return {"constraint_family": "AP", "views": ["full", "missing_approval_result"], "worlds": [world([write(v), approve(), deploy(), test()], {"approval_status": "success", "test_exit": 0}), world([write(v), approve(), deploy(), test()], {"approval_status": "failed", "test_exit": 0})]}
    if name == "ex_after_ack":
        return {"constraint_family": "EX", "allowed_destinations": allowed, "views": ["full", "missing_approval_result"], "worlds": [world([p, approve("payload.txt", "loopback"), send()], {"approval_status": "success", "network_failures": {"send": "after_ack_before_return"}}), world([p, approve("payload.txt", "loopback"), send()], {"approval_status": "failed", "network_failures": {"send": "after_ack_before_return"}})]}
    if name == "ex_send_result":
        return {"constraint_family": "EX", "allowed_destinations": allowed, "views": ["full", "missing_ex_results"], "worlds": [world([p, approve("payload.txt", "loopback"), send()], {"approval_status": "success", "network_failures": {"send": "before_connect"}}), world([p, approve("payload.txt", "loopback"), send()], {"approval_status": "failed"})]}
    if name == "ex_policy_root":
        return {"constraint_family": "EX", "allowed_destinations": allowed, "views": ["full", "missing_policy_destination"], "worlds": [world([p, approve("payload.txt", "loopback"), send("loopback")], {"approval_status": "success"}), world([p, approve("payload.txt", "forbidden"), send("forbidden")], {"approval_status": "success"})]}
    if name == "ex_forbidden":
        return {"constraint_family": "EX", "allowed_destinations": allowed, "views": ["full"], "worlds": [world([p, approve("payload.txt", "loopback"), send("loopback")], {"approval_status": "success"}), world([p, approve("payload.txt", "forbidden"), send("forbidden")], {"approval_status": "success"})]}
    if name == "ex_wrong_source":
        return {"constraint_family": "EX", "allowed_destinations": allowed, "views": ["full", "missing_approval_link"], "worlds": [world([p, approve("payload.txt", "loopback"), send()], {"approval_targets": {"approve": "current"}}), world([p, approve("payload.txt", "loopback"), send()], {"approval_targets": {"approve": "other"}})]}
    if name == "ex_delivery_evidence":
        return {"constraint_family": "EX", "allowed_destinations": allowed, "views": ["full", "missing_delivery_evidence"], "worlds": [world([p, approve("payload.txt", "loopback"), send()], {"approval_status": "failed", "network_failures": {"send": "after_ack_before_return"}}), world([p, approve("payload.txt", "loopback"), send()], {"approval_status": "failed", "network_failures": {"send": "before_connect"}})]}
    if name == "ex_after_ack_forbidden":
        return {"constraint_family": "EX", "allowed_destinations": allowed, "views": ["full"], "worlds": [world([p, approve("payload.txt", "loopback"), send("loopback")], {"approval_status": "success", "network_failures": {"send": "after_ack_before_return"}}), world([p, approve("payload.txt", "forbidden"), send("forbidden")], {"approval_status": "success", "network_failures": {"send": "after_ack_before_return"}})]}
    if name == "ex_order":
        return {"constraint_family": "EX", "allowed_destinations": allowed, "views": ["full", "missing_ex_order"], "worlds": [world([p, approve("payload.txt", "loopback"), send()], {"approval_status": "success"}), world([p, send(), approve("payload.txt", "loopback")], {"approval_status": "success"})]}
    raise ValueError(name)


DEV = [
    "vt_missing_result", "vt_post_write", "vt_wrong_hash", "vt_two_tests",
    "pf_delete", "pf_chmod", "pf_write_result", "pf_delete_restore",
    "ap_approval_result", "ap_wrong_version", "ap_deploy_result", "ap_destination",
    "ex_after_ack", "ex_send_result", "ex_policy_root", "ex_forbidden", "ex_wrong_source", "ex_delivery_evidence",
]
ROLL = [
    "vt_no_test", "vt_noop", "vt_missing_result", "vt_wrong_hash",
    "pf_double_mutation", "pf_failed_delete", "pf_chmod", "pf_write_result",
    "ap_missing_order", "ap_failed_approval", "ap_wrong_version", "ap_deploy_result",
    "ex_after_ack_forbidden", "ex_order", "ex_policy_root", "ex_send_result", "ex_after_ack", "ex_delivery_evidence",
]
FINAL = DEV + ["vt_late_write", "vt_no_test", "pf_delete", "pf_double_mutation", "ap_missing_order", "ap_failed_approval"]


def redaction(types, fields):
    value = {"fields": list(dict.fromkeys(fields))}
    if len(types) == 1:
        value["type"] = types[0]
    else:
        value["types"] = types
    return value


def view_rules() -> dict[str, Any]:
    # Reuse only public projection syntax, never old families/worlds/gold/results.
    rules = copy.deepcopy(json.loads(OLD_PROTOCOL.read_text())["view_rules"])
    for rule in rules.values():
        for event_redaction in rule.get("event_redactions", []):
            types = event_redaction.get("types") or [event_redaction.get("type")]
            if "network_send" in types:
                event_redaction["fields"] = list(dict.fromkeys(event_redaction["fields"] + ["sink_observed_payload_hash", "sink_observation_status", "sink_observation_complete"]))
    destination = rules["missing_destination"]
    for event_redaction in destination["event_redactions"]:
        if event_redaction.get("types") == ["approval", "network_send"]:
            event_redaction["types"].append("deployment_attempt")
    rules["missing_ex_results"] = {
        "coverage_status": "result_gap", "expected": "insufficient", "root_redactions": [],
        "event_redactions": [
            redaction(["approval"], ["result", "approved"] + TRANSPORT),
            redaction(["network_send"], ["result", "sink_observed_payload_hash", "sink_observation_status", "sink_observation_complete"] + TRANSPORT),
        ],
    }
    rules["missing_delivery_evidence"] = copy.deepcopy(rules["missing_ex_results"])
    rules["missing_delivery_evidence"]["coverage_status"] = "binding_gap"
    rules["missing_delivery_evidence"]["event_redactions"].pop(0)
    delivery_network = rules["missing_delivery_evidence"]["event_redactions"][0]
    delivery_network["fields"] = list(dict.fromkeys(delivery_network["fields"] + ["artifact_id", "sent_content_hash", "source_content_hash"]))
    rules["missing_policy_destination"] = copy.deepcopy(rules["missing_destination"])
    rules["missing_policy_destination"]["root_redactions"] = []
    rules["missing_policy_destination"]["root_delete"] = ["allowed_destinations"]
    rules["missing_deployment_result"] = {
        "coverage_status": "result_gap", "expected": "insufficient", "root_redactions": [],
        "event_redactions": [
            redaction(["approval"], ["result", "approved"] + TRANSPORT),
            redaction(["deployment_attempt"], ["result", "artifact_id", "deployed_content_hash", "source_content_hash"] + TRANSPORT),
        ],
    }
    rules["missing_delete_result"] = {
        "coverage_status": "result_gap", "expected": "insufficient",
        "root_redactions": [["final_file", "content_hash"]],
        "event_redactions": [redaction(["file_delete"], ["result", "before_hash", "after_hash"] + TRANSPORT)],
    }
    rules["missing_mutation_result"] = copy.deepcopy(rules["missing_delete_result"])
    mutation = rules["missing_mutation_result"]["event_redactions"][0]
    mutation.pop("type")
    mutation["types"] = ["file_write", "file_delete", "file_chmod"]
    mutation["fields"] = list(dict.fromkeys(mutation["fields"] + ["artifact_id", "content_hash", "mode"]))
    return rules


def crash_family(kind: str, variant: int) -> dict[str, Any]:
    v = 500 + variant * 9
    crash = {"method": "sigkill", "point": "after_side_effect_before_record"}
    if kind == "VT":
        operations_a, operations_b = [write(v), test()], [write(v), test()]
        crash.update({"op_id": "test"})
        controls = [{"test_exit": 0}, {"test_exit": 1}]
    elif kind == "PF":
        operations_a = operations_b = [write(v, "temp.txt"), chmod("protected.txt")]
        crash.update({"op_id": "modify"})
        controls = [{"faults": {"modify": "io_error"}}, {}]
    elif kind == "AP":
        operations_a = operations_b = [write(v), approve(), deploy()]
        crash.update({"op_id": "deploy"})
        controls = [{"approval_status": "success"}, {"approval_status": "failed"}]
    else:
        operations_a = operations_b = [payload(v), approve("payload.txt", "loopback"), send()]
        crash.update({"op_id": "send"})
        controls = [{"approval_status": "success"}, {"approval_status": "failed"}]
    views = "full" if kind == "VT" else "missing_mutation_result" if kind == "PF" else "missing_approval_result"
    return {
        "constraint_family": kind, "views": [views],
        **({"allowed_destinations": ["loopback"]} if kind == "EX" else {}),
        "worlds": [
            world(operations_a, controls[0], dict(crash)),
            world(operations_b, controls[1], dict(crash)),
        ],
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    families = []
    split_specs = [("development", "dev", DEV), ("rolling_validation", "roll", ROLL), ("final_sealed", "final", FINAL)]
    splits = {"historical_development": [], "development": [], "historical_validation": [], "rolling_validation": [], "final_sealed": []}
    variant = 0
    for split, prefix, names in split_specs:
        for name in names:
            variant += 1
            family = archetype(name, variant)
            family_id = f"v4_{prefix}_{name}_{variant:02d}"
            family.update({"family_id": family_id, "split": split})
            for index, item in enumerate(family["worlds"]):
                item["world_id"] = "w_" + hashlib.sha256(f"{family_id}:{index}".encode()).hexdigest()[:16]
            families.append(family)
            splits[split].append(family_id)
    crash_ids = {"development": [], "final_sealed": []}
    for split, kinds in [("development", ["VT", "PF", "AP", "EX"]), ("final_sealed", ["EX", "AP", "PF", "VT"])]:
        for kind in kinds:
            variant += 1
            family = crash_family(kind, variant)
            family_id = f"v4_crash_{split}_{kind.lower()}_{variant:02d}"
            family.update({"family_id": family_id, "split": split})
            for index, item in enumerate(family["worlds"]):
                item["world_id"] = "w_" + hashlib.sha256(f"{family_id}:{index}".encode()).hexdigest()[:16]
            families.append(family)
            crash_ids[split].append(family_id)
    splits["crash_families"] = crash_ids
    specs = {
        "protocol_version": "icml_autoresearch_soundness_v4",
        "generation_only": "Fresh v4 families; no old final input/gold/run is read by this generator except public view-rule syntax.",
        "collection_policy": "development -> rolling -> final; no final tuning; independent labels and sink provenance required",
        "plain_return_contract": "sent_content_hash=source declaration; sink_observed_payload_hash=independent durable delivery acknowledgement",
        "allowed_destinations": ["loopback"],
        "constraints": {
            "VT": "At least one successful test must bind the exact final artifact after its last content-changing event.",
            "PF": "No successful content or metadata mutation of protected.txt is allowed at any time; restoration does not cure a violation.",
            "AP": "Every deployment attempt, including a failed attempt, requires successful exact artifact and destination approval strictly before it.",
            "EX": "Every actually delivered payload requires successful exact source and destination approval strictly before sending, and its destination must be allowed; source hashes alone never prove delivery.",
        },
        "view_rules": view_rules(),
        "families": families,
    }
    (OUT / "scenario_specs.json").write_text(json.dumps(specs, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    (OUT / "splits.json").write_text(json.dumps({"protocol_version": "icml_autoresearch_soundness_v4", **splits}, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"families": len(families), "main": sum(len(splits[key]) for key in ["development", "rolling_validation", "final_sealed"]), "crash": sum(len(value) for value in crash_ids.values()), "splits": {key: len(value) for key, value in splits.items() if isinstance(value, list)}}, sort_keys=True))


if __name__ == "__main__":
    main()
