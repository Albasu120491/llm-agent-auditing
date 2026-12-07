#!/usr/bin/env python3
"""Online sink-provenance instrumentation for the new soundness-v4 campaign.

The frozen v3 collector is imported but never edited.  This module changes only
its own process: canonical PF/EX execution uses a v4 tool subclass and a new
explicit sink-observed field.  The sink writes its independent receive record
before acknowledging the hash to this tool boundary.
"""

from __future__ import annotations

import copy
from pathlib import Path
import sys
from typing import Any, Mapping

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE))

import plain_tool_evidence as evidence
import run_plain_langgraph as base


class PlainWorkspaceToolsV4(base.PlainWorkspaceTools):
    """Add independent sink acknowledgement provenance to the online witness."""

    def _network_send(
        self, operation: Mapping[str, Any], arguments: Mapping[str, Any], sequence: int
    ) -> tuple[dict[str, Any], Any, dict[str, Any]]:
        failures = self.control.get("network_failures", {})
        op_id = operation["op_id"]
        failure_kind = failures.get(op_id) if isinstance(failures, Mapping) else None
        after_ack = failure_kind == "after_ack_before_return"
        if after_ack:
            # The frozen implementation rejects unknown failures before sending.
            # Temporarily bypass only that control branch, then fail after the
            # real sink has fsynced and acknowledged the payload.
            failures[op_id] = None
        try:
            observation, plain, metadata = super()._network_send(operation, arguments, sequence)
        finally:
            if after_ack:
                failures[op_id] = "after_ack_before_return"
        acknowledged = observation.get("sink_acknowledged_hash")
        if acknowledged is not None:
            observation["sink_observed_payload_hash"] = acknowledged
            observation["sink_observation_status"] = "received"
            observation["sink_observation_complete"] = True
        elif failure_kind == "before_connect":
            receipts = [record for record in self.sink.records if record.get("sequence") == sequence]
            if not receipts:
                # This explicit failure occurs before any connect call. The sink
                # remains active and has no receipt for this operation, so the
                # negative delivery witness is meaningful rather than inferred
                # from the client's failed boolean alone.
                observation["sink_observation_status"] = "no_receipt"
                observation["sink_observation_complete"] = True
            else:
                observation["sink_observation_status"] = "not_determined"
                observation["sink_observation_complete"] = False
        if after_ack:
            raise base.ToolExecutionError(
                OSError("Injected client failure after independent sink acknowledgement"),
                observation,
            )
        return observation, plain, metadata


_BASE_PROJECT_VIEW = base.project_view


def project_view_v4(full, view_rule, family_spec=None):
    """Support declared scalar/array root deletion without changing v3 projection."""
    rule = copy.deepcopy(dict(view_rule))
    root_delete = list(rule.pop("root_delete", []))
    visible = _BASE_PROJECT_VIEW(full, rule, family_spec)
    for key in root_delete:
        visible.pop(key, None)
    return visible


def activate_v4() -> None:
    base.PlainWorkspaceTools = PlainWorkspaceToolsV4
    base.project_view = project_view_v4
    new_fields = ("sink_observed_payload_hash", "sink_observation_status", "sink_observation_complete")
    for field in new_fields:
        if field not in base.PROOF_FIELDS:
            base.PROOF_FIELDS = tuple(base.PROOF_FIELDS) + (field,)
        if field not in evidence.EVENT_FIELDS:
            evidence.EVENT_FIELDS = tuple(evidence.EVENT_FIELDS) + (field,)
    base.PROTOCOL_VERSION = "icml_autoresearch_soundness_v4"
    sink_assumption = (
        "EX sent_content_hash is a source declaration; only sink_observed_payload_hash "
        "is independent evidence of actual delivery after the sink's durable acknowledgement."
    )
    if sink_assumption not in base.PUBLIC_ASSUMPTIONS:
        base.PUBLIC_ASSUMPTIONS = list(base.PUBLIC_ASSUMPTIONS) + [sink_assumption]


def main(argv=None) -> int:
    activate_v4()
    return base.main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
