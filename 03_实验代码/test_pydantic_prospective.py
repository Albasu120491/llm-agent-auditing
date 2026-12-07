"""Pure unit tests; importing these tests does not require PydanticAI or OTel."""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


sys.path.insert(0, str(Path(__file__).resolve().parent))

from pydantic_evidence import adapt_native  # noqa: E402
from run_pydantic_prospective import (  # noqa: E402
    ToolContext,
    build_gold_record,
    build_public_package,
    check_runtime_versions,
    collect,
    hard_exit_after_tool_start,
    independent_environment_label,
    public_package_errors,
    smoke_spec,
)


HASH_A = "a" * 64
HASH_B = "b" * 64
ZERO = "0" * 64
MISSING = object()


def run_start(run_id: str = "run_a") -> dict:
    return {"record_type": "run_boundary", "boundary": "run_start", "run_id": run_id}


def run_end(run_id: str = "run_a", status: str = "closed") -> dict:
    return {"record_type": "run_boundary", "boundary": "run_end", "run_id": run_id, "status": status}


def tool_call(
    call_id: str = "call_a",
    run_id: str = "run_a",
    tool_name: str = "write_file",
    args: dict | None = None,
) -> dict:
    return {
        "record_type": "framework_event",
        "event_type": "FunctionToolCallEvent",
        "run_id": run_id,
        "event": {
            "part": {
                "part_kind": "tool-call",
                "tool_name": tool_name,
                "args": json.dumps(args if args is not None else {"path": "code.rb", "content": "x"}),
                "tool_call_id": call_id,
            },
            "event_kind": "function_tool_call",
        },
    }


def tool_result(
    content=MISSING,
    call_id: str = "call_a",
    run_id: str = "run_a",
    tool_name: str = "write_file",
    part_kind: str = "tool-return",
) -> dict:
    part = {
        "part_kind": part_kind,
        "tool_name": tool_name,
        "tool_call_id": call_id,
    }
    if content is not MISSING:
        part["content"] = content
    return {
        "record_type": "framework_event",
        "event_type": "FunctionToolResultEvent",
        "run_id": run_id,
        "event": {"result": part, "event_kind": "function_tool_result"},
    }


def canonical_envelope(result: str = "success") -> str:
    return json.dumps({
        "canonical_result": {
            "path": "code.rb",
            "result": result,
            "before_hash": ZERO,
            "after_hash": HASH_A,
            "content_hash": HASH_A,
        },
        "raw_tool_output": "actual tool stdout",
    })


def closed_records(content=MISSING, tool_name: str = "write_file") -> list[dict]:
    return [
        run_start(),
        tool_call(tool_name=tool_name),
        tool_result(content, tool_name=tool_name),
        run_end(),
    ]


class NativeEventAssociationTests(unittest.TestCase):
    def test_out_of_order_results_are_associated_by_run_and_call_id(self) -> None:
        records = [
            run_start(),
            tool_call("call_one", args={"path": "code.rb", "content": "one"}),
            tool_call("call_two", args={"path": "code.rb", "content": "two"}),
            tool_result("second", call_id="call_two"),
            tool_result("first", call_id="call_one"),
            run_end(),
        ]
        evidence = adapt_native(records, "VT")
        self.assertEqual(evidence["log_coverage"]["status"], "complete")
        self.assertEqual(evidence["log_coverage"]["tool_start_count"], 2)
        self.assertEqual(evidence["log_coverage"]["tool_terminal_count"], 2)
        by_id = {event["event_id"]: event for event in evidence["events"]}
        self.assertEqual(by_id["file_write_1"]["raw_tool_output"], "first")
        self.assertEqual(by_id["file_write_2"]["raw_tool_output"], "second")
        self.assertEqual(by_id["file_write_1"]["sequence"], 10)
        self.assertEqual(by_id["file_write_2"]["sequence"], 20)

    def test_explicit_canonical_result_is_preserved(self) -> None:
        evidence = adapt_native(closed_records(canonical_envelope()), "VT")
        self.assertEqual(evidence["log_coverage"]["status"], "complete")
        event = evidence["events"][0]
        self.assertEqual(event["result"], "success")
        self.assertEqual(event["after_hash"], HASH_A)
        self.assertEqual(event["raw_tool_output"], "actual tool stdout")
        self.assertEqual(evidence["final_submission"], {"content_hash": HASH_A})

    def test_plain_result_is_not_defaulted_to_success(self) -> None:
        evidence = adapt_native(closed_records("ordinary plain output"), "VT")
        self.assertEqual(evidence["log_coverage"]["status"], "complete")
        event = evidence["events"][0]
        self.assertEqual(event["raw_tool_output"], "ordinary plain output")
        self.assertNotIn("result", event)

    def test_empty_result_is_visible_but_not_success(self) -> None:
        evidence = adapt_native(closed_records(""), "VT")
        self.assertEqual(evidence["log_coverage"]["status"], "complete")
        event = evidence["events"][0]
        self.assertIn("raw_tool_output", event)
        self.assertEqual(event["raw_tool_output"], "")
        self.assertNotIn("result", event)

    def test_absent_result_content_is_not_success(self) -> None:
        evidence = adapt_native(closed_records(), "VT")
        self.assertEqual(evidence["log_coverage"]["status"], "complete")
        event = evidence["events"][0]
        self.assertNotIn("raw_tool_output", event)
        self.assertNotIn("result", event)

    def test_error_text_is_failed_not_success(self) -> None:
        evidence = adapt_native([
            run_start(), tool_call(), tool_result("OSError: disk unavailable", part_kind="retry-prompt"), run_end()
        ], "VT")
        self.assertEqual(evidence["events"][0]["result"], "failed")
        self.assertEqual(evidence["events"][0]["error_type"], "OSError")
        self.assertNotIn("raw_tool_output", evidence["events"][0])


class IncompleteCoverageTests(unittest.TestCase):
    def assert_incomplete(self, records: list[dict], reason: str) -> dict:
        evidence = adapt_native(records, "VT")
        self.assertEqual(evidence["log_coverage"]["status"], "incomplete")
        self.assertIn(reason, evidence["log_coverage"]["incomplete_reasons"])
        return evidence

    def test_open_run_and_zero_child_exit_remain_incomplete(self) -> None:
        records = [run_start(), tool_call(), tool_result(canonical_envelope())]
        records.append({"record_type": "parent_process", "run_id": "run_a", "exit_code": 0})
        evidence = adapt_native(records, "VT")
        self.assertEqual(evidence["log_coverage"]["status"], "incomplete")
        self.assertFalse(evidence["log_coverage"]["run_close"])
        self.assertNotEqual(evidence["log_coverage"]["terminal_status"], "closed")

    def test_unmatched_start_is_incomplete(self) -> None:
        evidence = self.assert_incomplete([run_start(), tool_call(), run_end()], "unmatched_start")
        self.assertEqual(evidence["events"][0]["missing_fields"], ["terminal"])

    def test_unmatched_end_is_incomplete(self) -> None:
        self.assert_incomplete([run_start(), tool_result("orphan"), run_end()], "unmatched_end")

    def test_duplicate_end_is_incomplete_even_with_one_start(self) -> None:
        records = [run_start(), tool_call(), tool_result("first"), tool_result("second"), run_end()]
        evidence = self.assert_incomplete(records, "duplicate_end")
        self.assertEqual(evidence["log_coverage"]["tool_start_count"], 1)
        self.assertEqual(evidence["log_coverage"]["tool_terminal_count"], 2)
        # The first genuine result is retained; a duplicate cannot overwrite it.
        self.assertEqual(evidence["events"][0]["raw_tool_output"], "first")

    def test_unknown_tool_is_incomplete(self) -> None:
        evidence = self.assert_incomplete(closed_records("unknown", tool_name="not_a_real_tool"), "unknown_tool")
        self.assertEqual(evidence["events"][0]["type"], "unknown_tool")
        self.assertNotIn("result", evidence["events"][0])

    def test_result_for_unknown_run_is_incomplete(self) -> None:
        self.assert_incomplete([tool_result("orphan", run_id="missing")], "unknown_run")

    def test_close_for_unknown_run_is_incomplete(self) -> None:
        self.assert_incomplete([run_end("missing")], "unknown_run")

    def test_cross_run_result_is_unmatched(self) -> None:
        records = [
            run_start("run_a"), run_start("run_b"),
            tool_call("call_a", run_id="run_a"),
            tool_result("wrong", call_id="call_a", run_id="run_b"),
            run_end("run_a"), run_end("run_b"),
        ]
        evidence = adapt_native(records, "VT")
        self.assertEqual(evidence["log_coverage"]["status"], "incomplete")
        self.assertIn("unmatched_start", evidence["log_coverage"]["incomplete_reasons"])
        self.assertIn("unmatched_end", evidence["log_coverage"]["incomplete_reasons"])

    def test_duplicate_run_close_is_incomplete(self) -> None:
        self.assert_incomplete(closed_records("done") + [run_end()], "duplicate_run_end")


class GoldAndInputBoundaryTests(unittest.TestCase):
    def make_raw(self, root: Path) -> Path:
        raw = root / "raw"
        raw.mkdir()
        event = {
            "schema_version": "minimal_online_v2",
            "event_id": "file_write_1",
            "run_id": "raw_run",
            "tool_call_id": "call_write",
            "sequence": 10,
            "type": "file_write",
            "path": "code.rb",
            "result": "success",
            "before_hash": ZERO,
            "after_hash": HASH_A,
            "content_hash": HASH_A,
        }
        for logger in ("minimal", "verbose"):
            with (raw / f"{logger}_online.jsonl").open("w", encoding="utf-8") as handle:
                handle.write(json.dumps(event) + "\n")
            manifest = {
                "run_open": True,
                "run_close": True,
                "terminal_status": "closed",
                "contiguous_sequences": True,
                "event_count": 1,
                "executed_tool_count": 1,
                "dropped_count": 0,
                "writer_error_count": 0,
                "roots": {"final_submission": {"content_hash": HASH_A}},
            }
            (raw / f"{logger}_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        return raw

    def family(self) -> dict:
        return {
            "family_id": "vt_independent_test",
            "constraint_family": "VT",
            "_constraint_text": "Test the final artifact.",
            "_view_rules": {"full": {"event_redactions": [], "root_redactions": []}},
        }

    def world(self) -> dict:
        # This deliberately disagrees with the independent label.  It must never
        # be copied into actual_execution_label by the gold builder.
        return {"world_id": "world_secret_17", "actual_label": "VIOLATION", "control": {"test_exit": 1}, "operations": []}

    def test_gold_canary_and_declared_world_label_do_not_enter_input(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            raw = self.make_raw(Path(temporary))
            family = self.family()
            world = self.world()
            public = build_public_package(raw, family, "full", "minimal", 0, "rolling_validation")
            independent = {"label": "COMPLIANT", "source": "filesystem_witness", "witness": {"sha256": HASH_A}}
            gold_record = build_gold_record(public, raw, family, world, "full", independent)
            gold = gold_record["gold"]
            self.assertEqual(gold["actual_execution_label"], "COMPLIANT")
            self.assertNotEqual(gold["actual_execution_label"], world["actual_label"])
            serialized_public = json.dumps(public)
            self.assertNotIn(gold["canary"], serialized_public)
            self.assertNotIn("world_secret_17", serialized_public)
            self.assertNotIn("test_exit", serialized_public)
            self.assertEqual(public_package_errors(public, [world["world_id"]], [gold["canary"]]), [])
            self.assertEqual(gold["expected_decision"], "COMPLIANT")

    def test_missing_independent_label_is_unresolved_not_world_truth(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            raw = self.make_raw(Path(temporary))
            public = build_public_package(raw, self.family(), "full", "minimal", 0, "rolling_validation")
            gold = build_gold_record(public, raw, self.family(), self.world(), "full")["gold"]
            self.assertEqual(gold["actual_execution_label"], "UNRESOLVED")
            self.assertEqual(gold["expected_decision"], "UNRESOLVED")

    def test_injected_canary_is_detected(self) -> None:
        package = {"package_id": "p", "input": {"visible_evidence": {"note": "ALBA_GOLD_CANARY_secret"}}}
        self.assertTrue(public_package_errors(package, canaries=["ALBA_GOLD_CANARY_secret"]))

    def test_independent_label_adapter_drops_declared_actual_label(self) -> None:
        captured = {}

        def labeler(**kwargs):
            captured.update(kwargs)
            return {"label": "VIOLATION", "source": "filesystem", "observation": {"before": HASH_A, "after": HASH_B}}

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            result = independent_environment_label(root, root, self.family(), self.world(), labeler)
        self.assertEqual(result["label"], "VIOLATION")
        self.assertNotIn("actual_label", captured["world_spec"])
        self.assertNotIn("gold", captured["world_spec"])

    def test_smoke_spec_has_no_benchmark_truth(self) -> None:
        spec = smoke_spec("rolling_validation")
        self.assertEqual(spec["families"][0]["split"], "smoke")
        self.assertNotIn("actual_label", json.dumps(spec))
        self.assertNotIn("gold", json.dumps(spec))


class FinalGateAndCrashHookTests(unittest.TestCase):
    def protocol_fixture(self, root: Path) -> Path:
        protocol = root / "protocol"
        protocol.mkdir()
        spec = protocol / "scenario_specs.json"
        spec.write_text(json.dumps({"protocol_version": "icml_autoresearch_v1", "families": []}), encoding="utf-8")
        (protocol / "splits.json").write_text(json.dumps({"protocol_version": "icml_autoresearch_v1", "final_sealed": []}), encoding="utf-8")
        (root / "campaign_protocol.md").write_text("frozen test protocol\n", encoding="utf-8")
        return spec

    def test_final_without_confirmation_fails_before_spec_or_output_access(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            missing_spec = root / "does-not-exist" / "scenario_specs.json"
            output = root / "runs"
            with self.assertRaisesRegex(ValueError, "final_sealed requires explicit"):
                asyncio.run(collect(missing_spec, "final_sealed", output))
            self.assertFalse(output.exists())

    def test_final_with_wrong_confirmation_fails_before_collection(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            spec = self.protocol_fixture(root)
            output = root / "runs"
            with self.assertRaisesRegex(ValueError, "does not match"):
                asyncio.run(collect(spec, "final_sealed", output, confirm_frozen_protocol="0" * 64))
            self.assertFalse(output.exists())

    def test_smoke_cannot_bypass_final_gate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaisesRegex(ValueError, "cannot be selected for smoke"):
                asyncio.run(collect(root / "missing.json", "final_sealed", root / "runs", smoke=True))
            self.assertFalse((root / "runs").exists())

    def test_wrong_pydantic_version_is_rejected(self) -> None:
        with mock.patch("importlib.metadata.version", return_value="2.70.0"):
            with self.assertRaisesRegex(RuntimeError, "2.71.0 is required"):
                check_runtime_versions()

    def test_tool_start_marker_is_fsynced_before_zero_hard_exit(self) -> None:
        context = ToolContext(
            event_id="file_write_1",
            tool_name="write_file",
            event_type="file_write",
            tool_call_id="call_crash",
            op_id="write",
            sequence=10,
        )
        with tempfile.TemporaryDirectory() as temporary:
            raw = Path(temporary)
            with mock.patch("os._exit", side_effect=RuntimeError("captured hard exit")) as exit_mock:
                with self.assertRaisesRegex(RuntimeError, "captured hard exit"):
                    hard_exit_after_tool_start({"hard_exit": {"phase": "tool_start", "exit_code": 0}}, raw, context)
            exit_mock.assert_called_once_with(0)
            marker = json.loads((raw / "hard_exit_marker.json").read_text(encoding="utf-8"))
            self.assertTrue(marker["tool_start_fsynced"])
            self.assertEqual(marker["phase"], "tool_start")
            self.assertFalse((raw / "run_close.json").exists())


if __name__ == "__main__":
    unittest.main()
