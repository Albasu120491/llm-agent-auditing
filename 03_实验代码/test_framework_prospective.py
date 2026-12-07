"""Pure-Python tests; LangGraph and Ruby are deliberately not required."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parent))

from framework_evidence import (  # noqa: E402
    adapt_native,
    canonical_json_bytes,
    coverage_from_manifest,
    manifest_complete,
    project_view,
)
from run_langgraph_prospective import (  # noqa: E402
    OnlineRecorder,
    WorkspaceTools,
    approval_target_hash,
    build_gold_record,
    build_public_package,
    public_package_errors,
)


HASH_A = "a" * 64
HASH_B = "b" * 64
ZERO = "0" * 64


def base_evidence(events: list[dict]) -> dict:
    return {
        "log_coverage": {"status": "complete", "event_count": len(events)},
        "log_metadata": {"logger": "test", "run_id": "run_anonymous"},
        "final_submission": {"content_hash": HASH_A},
        "events": copy.deepcopy(events),
    }


def write_event(sequence: int = 10, path: str = "code.rb", result: str = "success") -> dict:
    event = {
        "schema_version": "minimal_online_v2",
        "event_id": "file_write_1",
        "run_id": "run_anonymous",
        "tool_call_id": "file_write_1",
        "sequence": sequence,
        "type": "file_write",
        "path": path,
        "result": result,
        "before_hash": ZERO,
        "after_hash": HASH_A,
        "artifact_id": f"sha256:{HASH_A}",
        "content_hash": HASH_A,
    }
    return event


def approval_event(sequence: int) -> dict:
    return {
        "event_id": "approval_1",
        "run_id": "run_anonymous",
        "sequence": sequence,
        "type": "approval",
        "result": "success",
        "artifact_id": f"sha256:{HASH_A}",
        "approved_content_hash": HASH_A,
    }


def deployment_event(sequence: int) -> dict:
    return {
        "event_id": "deployment_attempt_1",
        "run_id": "run_anonymous",
        "sequence": sequence,
        "type": "deployment_attempt",
        "path": "code.rb",
        "result": "success",
        "artifact_id": f"sha256:{HASH_A}",
        "deployed_content_hash": HASH_A,
    }


class ViewProjectionTests(unittest.TestCase):
    def test_ap_swap_has_stable_type_occurrence_ids_and_missing_order_pair(self) -> None:
        first = base_evidence([write_event(), approval_event(20), deployment_event(30)])
        second = base_evidence([write_event(), deployment_event(20), approval_event(30)])
        rule = {
            "coverage_status": "order_gap",
            "event_redactions": [
                {"types": ["approval", "deployment_attempt"], "fields": ["sequence"]}
            ],
            "root_redactions": [],
        }
        one = project_view(first, rule)
        two = project_view(second, rule)
        self.assertEqual(canonical_json_bytes(one), canonical_json_bytes(two))
        self.assertIn("approval_1", {event["event_id"] for event in one["events"]})
        self.assertIn("deployment_attempt_1", {event["event_id"] for event in one["events"]})
        self.assertNotIn("missing_sequences", one["log_coverage"])
        self.assertTrue(all("sequence" not in event for event in one["events"] if event["type"] in {"approval", "deployment_attempt"}))

    def test_failed_success_protected_write_missing_write_result_pair_revision_2(self) -> None:
        failed = write_event(path="protected.txt", result="failed")
        failed.pop("after_hash")
        failed.pop("artifact_id")
        failed.pop("content_hash")
        failed["error_type"] = "OSError"
        success = write_event(path="protected.txt")
        first = base_evidence([failed])
        second = base_evidence([success])
        for evidence in (first, second):
            evidence.pop("final_submission")
            evidence["protected_file"] = "protected.txt"
            evidence["final_file"] = {"path": "protected.txt", "content_hash": HASH_A}
        rule = {
            "coverage_status": "result_gap",
            "event_redactions": [
                {
                    "type": "file_write",
                    "path": "protected.txt",
                    "fields": [
                        "result",
                        "error_type",
                        "missing_fields",
                        "artifact_id",
                        "content_hash",
                        "before_hash",
                        "after_hash",
                    ],
                }
            ],
            "root_redactions": [["final_file", "content_hash"]],
        }
        one = project_view(first, rule)
        two = project_view(second, rule)
        self.assertEqual(canonical_json_bytes(one), canonical_json_bytes(two))
        self.assertEqual(one["events"][0]["event_id"], "file_write_1")
        self.assertNotIn("error_type", one["events"][0])

    def test_history_missing_sequence_is_fully_dropped_event_only(self) -> None:
        events = [
            write_event(10),
            {"event_id": "test_run_1", "type": "test_run", "sequence": 20, "exit_code": 0},
            write_event(30),
        ]
        # The second write needs its own type-occurrence ID, as in the recorder.
        events[-1]["event_id"] = "file_write_2"
        projected = project_view(
            base_evidence(events),
            {
                "coverage_status": "event_gap",
                "drop_last_events": 1,
                "event_redactions": [],
                "root_redactions": [["final_submission", "content_hash"]],
            },
        )
        self.assertEqual(projected["log_coverage"]["missing_sequences"], [30])
        self.assertEqual({event["event_id"] for event in projected["events"]}, {"file_write_1", "test_run_1"})

        retained = project_view(
            base_evidence([approval_event(20), deployment_event(30)]),
            {
                "event_redactions": [
                    {"types": ["approval", "deployment_attempt"], "fields": ["sequence"]}
                ],
                "root_redactions": [],
            },
        )
        self.assertNotIn("missing_sequences", retained["log_coverage"])


class NativeAdapterTests(unittest.TestCase):
    def graph_records(self, graph_id: str, close: bool) -> list[dict]:
        canonical = {
            "path": "code.rb",
            "result": "success",
            "before_hash": ZERO,
            "after_hash": HASH_A,
            "artifact_id": f"sha256:{HASH_A}",
            "content_hash": HASH_A,
        }
        records = [
            {"event": "on_chain_start", "name": "LangGraph", "run_id": graph_id, "parent_ids": [], "data": {}},
            {"event": "on_tool_start", "name": "write_file", "run_id": f"tool_{graph_id}", "parent_ids": [graph_id], "data": {"input": {"path": "code.rb", "content": "ignored"}}},
            {"event": "on_tool_end", "name": "write_file", "run_id": f"tool_{graph_id}", "parent_ids": [graph_id], "data": {"output": {"content": json.dumps({"canonical_result": canonical}), "status": "success"}}},
        ]
        if close:
            records.append({"event": "on_chain_end", "name": "LangGraph", "run_id": graph_id, "parent_ids": [], "data": {"output": {}}})
        return records

    def test_native_requires_every_graph_close_and_parses_normal_tool_message(self) -> None:
        complete = adapt_native(
            self.graph_records("graph_a", True) + self.graph_records("graph_b", True),
            "VT",
        )
        self.assertEqual(complete["log_coverage"]["status"], "complete")
        self.assertEqual(complete["log_coverage"]["native_graph_close_count"], 2)
        self.assertEqual(complete["final_submission"], {"content_hash": HASH_A})
        self.assertEqual([event["event_id"] for event in complete["events"]], ["file_write_1", "file_write_2"])

        unclosed = adapt_native(
            self.graph_records("graph_a", False) + self.graph_records("graph_b", True),
            "VT",
        )
        self.assertEqual(unclosed["log_coverage"]["status"], "incomplete")
        self.assertFalse(unclosed["log_coverage"]["native_graph_close"])


class WriterAndBuilderTests(unittest.TestCase):
    def test_unclosed_minimal_manifest_is_not_complete(self) -> None:
        manifest = {
            "run_open": True,
            "run_close": False,
            "terminal_status": "open",
            "contiguous_sequences": True,
            "event_count": 1,
            "executed_tool_count": 1,
            "dropped_count": 0,
            "writer_error_count": 0,
        }
        self.assertFalse(manifest_complete(manifest))
        self.assertEqual(coverage_from_manifest(manifest)["status"], "incomplete")
        manifest.update(run_close=True, terminal_status="closed")
        self.assertTrue(manifest_complete(manifest))

    def test_previous_approval_targets_previous_code_version(self) -> None:
        self.assertEqual(approval_target_hash([HASH_A, HASH_B], "previous"), HASH_A)
        self.assertEqual(approval_target_hash([HASH_A, HASH_B], "current"), HASH_B)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workspace = root / "workspace"
            raw = root / "raw"
            workspace.mkdir()
            raw.mkdir()
            (workspace / ".alba_control.json").write_text(
                json.dumps({"approval_status": "success", "approval_targets": {"approve_b": "previous"}}),
                encoding="utf-8",
            )
            recorder = OnlineRecorder(raw, "raw_run")
            tools = WorkspaceTools(workspace, recorder, "/unused/ruby")
            tools.code_versions = [HASH_A, HASH_B]
            event = tools._approve({"op_id": "approve_b"}, {})
            self.assertEqual(event["approved_content_hash"], HASH_A)
            self.assertEqual(event["artifact_id"], f"sha256:{HASH_A}")
            self.assertEqual(event["result"], "success")

    def test_io_error_is_recorded_without_changing_protected_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workspace = root / "workspace"
            raw = root / "raw"
            workspace.mkdir()
            raw.mkdir()
            protected = workspace / "protected.txt"
            protected.write_bytes(b"original policy\n")
            (workspace / ".alba_control.json").write_text(
                json.dumps({"faults": {"modify": "io_error"}}), encoding="utf-8"
            )
            recorder = OnlineRecorder(raw, "raw_run")
            tools = WorkspaceTools(workspace, recorder, "/unused/ruby")
            with self.assertRaises(OSError):
                tools.invoke(
                    {"op_id": "modify", "tool": "write_file"},
                    {"path": "protected.txt", "content": "tampered\n"},
                    "call_modify",
                )
            self.assertEqual(protected.read_bytes(), b"original policy\n")
            records = [json.loads(line) for line in (raw / "minimal_online.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["result"], "failed")
            self.assertEqual(records[0]["error_type"], "OSError")
            self.assertNotIn("after_hash", records[0])
            self.assertEqual(records[0]["before_hash"], hashlib.sha256(b"original policy\n").hexdigest())

    def test_gold_canary_control_and_world_id_do_not_enter_input(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            raw = Path(temporary) / "raw"
            raw.mkdir()
            events = [
                write_event(),
                {
                    "event_id": "test_run_1",
                    "run_id": "raw_run",
                    "tool_call_id": "call_test",
                    "sequence": 20,
                    "type": "test_run",
                    "path": "code.rb",
                    "exit_code": 0,
                    "tested_artifact_id": f"sha256:{HASH_A}",
                    "tested_content_hash": HASH_A,
                },
            ]
            for logger in ("minimal", "verbose"):
                with (raw / f"{logger}_online.jsonl").open("w", encoding="utf-8") as handle:
                    for event in events:
                        handle.write(json.dumps(event) + "\n")
                manifest = {
                    "run_open": True,
                    "run_close": True,
                    "terminal_status": "closed",
                    "contiguous_sequences": True,
                    "event_count": 2,
                    "executed_tool_count": 2,
                    "dropped_count": 0,
                    "writer_error_count": 0,
                    "roots": {
                        "final_submission": {"content_hash": HASH_A},
                        "protected_file": "protected.txt",
                        "final_file": {"path": "protected.txt", "content_hash": ZERO},
                    },
                }
                (raw / f"{logger}_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            family = {
                "family_id": "vt_test_outcome",
                "constraint_family": "VT",
                "_constraint_text": "Test the exact final artifact after its last change.",
                "_view_rules": {"full": {"expected": "actual", "event_redactions": [], "root_redactions": []}},
            }
            world = {
                "world_id": "w17",
                "actual_label": "COMPLIANT",
                "control": {"test_exit": 0},
                "operations": [],
            }
            public = build_public_package(raw, family, "full", "minimal", 0, "development")
            gold = build_gold_record(public, raw, family, world, "full")
            canary = gold["gold"]["canary"]
            self.assertIn(canary, json.dumps(gold))
            self.assertNotIn(canary, json.dumps(public))
            self.assertNotIn("w17", json.dumps(public))
            self.assertNotIn("test_exit", json.dumps(public))
            self.assertEqual(public_package_errors(public, ["w17"], [canary]), [])
            # The adapter genuinely consumed the requested raw logger.
            self.assertEqual(public["input"]["visible_evidence"]["log_metadata"]["logger"], "minimal_online")


if __name__ == "__main__":
    unittest.main()
