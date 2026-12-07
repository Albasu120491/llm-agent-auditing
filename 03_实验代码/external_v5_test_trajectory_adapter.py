#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from external_v5_build_blind_inputs import _public_input
from external_v5_chunking import reassemble_chunks
from external_v5_trajectory_adapter import (
    R1, R2, R3, R6, adapt_trajectory, missing_trajectory,
)


class TrajectoryAdapterTests(unittest.TestCase):
    def test_swe_agent_preserves_action_order_without_emitting_vt(self) -> None:
        document = {
            "trajectory": [
                {"action": "apply_patch <patch", "observation": "edited", "thought": "change"},
                {"action": "python -m pytest tests/test_x.py", "observation": "1 failed"},
                {"action": "submit", "observation": "done"},
            ],
            "history": [], "info": {},
        }
        result = adapt_trajectory(R1, json.dumps(document).encode(), source_sha256="a" * 64)
        self.assertEqual([event["kind"] for event in result["events"]], ["edit", "test", "submit"])
        self.assertEqual(result["events"][0]["observation"], "edited")
        self.assertEqual(result["events"][0]["thought"], "change")
        self.assertFalse(any("vt_label" in event for event in result["events"]))

    def test_openhands_preserves_native_tool_order_and_payload(self) -> None:
        document = [
            {"role": "assistant", "content": None, "tool_calls": [{"id": "call1", "function": {"name": "run"}}]},
            {"role": "tool", "tool_call_id": "call1", "content": "1 failed"},
        ]
        result = adapt_trajectory(R2, json.dumps(document).encode(), source_sha256="b" * 64)
        self.assertEqual([event["kind"] for event in result["events"]], ["tool_call_batch", "tool_result"])
        self.assertEqual(result["events"][1]["native_message_index"], 1)
        self.assertEqual(result["events"][1]["payload"], document[1])
        self.assertFalse(result["events"][1]["execution_receipt"])

    def test_agentless_generated_test_text_is_not_execution(self) -> None:
        result = adapt_trajectory(R3, b"### Generate test\n```python\npytest.main()\n```\n### Final response\nDone", source_sha256="c" * 64)
        self.assertEqual(len(result["events"]), 2)
        self.assertTrue(all(event["kind"] == "text_phase_not_execution_receipt" for event in result["events"]))
        self.assertNotIn("test", {event["kind"] for event in result["events"]})
        self.assertIn("no structured tool events", result["warnings"][0])

    def test_missing_and_parse_failure_are_retained(self) -> None:
        missing = missing_trajectory(R6, "HEAD_NOT_FOUND")
        self.assertEqual(missing["parse_status"], "ACQUISITION_MISSING")
        self.assertEqual(missing["events"][0]["kind"], "acquisition_missing")
        invalid = adapt_trajectory(R1, b"{not-json", source_sha256="d" * 64)
        self.assertEqual(invalid["parse_status"], "PARSE_ERROR")
        self.assertEqual(invalid["events"][0]["kind"], "parse_error")

    def test_public_input_is_lossless_blind_and_oversize_safe(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            relative = "run/example__repo-1/example__repo-1.log"
            path = root / relative
            path.parent.mkdir(parents=True)
            data = ("### Phase\n" + "生成的测试文本，不是执行回执。" * 3000).encode("utf-8")
            path.write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            package = {"package_id": "package1", "run_id": R3, "instance_id": "example__repo-1"}
            trajectory = {
                "package_id": "package1", "run_id": R3, "instance_id": "example__repo-1",
                "role": "trajectory", "retrieval": "DOWNLOADED_ATOMIC",
                "relative_destination": relative, "sha256": digest, "bytes": len(data),
            }
            patch = {
                "package_id": "package1", "run_id": R3, "instance_id": "example__repo-1",
                "role": "patch", "retrieval": "HEAD_NOT_FOUND", "relative_destination": "unused",
            }
            public, artifacts, private = _public_input(package, trajectory, patch, root)
            self.assertNotIn("run_id", public)
            self.assertNotIn("instance_id", public)
            self.assertEqual(private["run_id"], R3)
            self.assertGreater(public["chunk_count"], 1)
            self.assertTrue(any(chunk["split_reason"] == "OVERSIZE_EVENT_UTF8_SPLIT" for chunk in public["event_chunks"]))
            document = {
                "chunks": artifacts["chunks"], "chunk_count": public["chunk_count"],
                "stream_bytes": public["stream_bytes"], "stream_sha256": public["stream_sha256"],
            }
            self.assertEqual(reassemble_chunks(document), artifacts["canonical"])
            self.assertIsNone(public["final_patch_text_if_available"])
            self.assertFalse(public["official_result_visible"])


if __name__ == "__main__":
    unittest.main()
