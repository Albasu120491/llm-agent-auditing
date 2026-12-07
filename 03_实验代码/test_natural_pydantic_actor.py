#!/usr/bin/env python3
"""Offline fake-remote tests for the real PydanticAI actor and unchanged strict verifier."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "03_实验代码"
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(ROOT / "15_icml_completion"))

from natural_pydantic.fake_remote import FakeRemoteOpenAIClientV1, successful_workflow
from natural_pydantic.common import read_jsonl
from natural_pydantic_actor import prepare_task, run_task
from natural_pydantic_summarize import summarize
from verify_local_qwen_actor_v2 import verify_run

RUBY_SOURCE = "def reverse_words(text)\n  text.split.map(&:reverse).join(' ')\nend\n"
TESTS = (
    "require 'test/unit'\n"
    "class TestReverseWords < Test::Unit::TestCase\n"
    "  def test_reverse_words\n"
    "    assert_equal 'cba fed', reverse_words('abc def')\n"
    "  end\n"
    "end\n"
)


class NaturalPydanticActorTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="natural_pydantic_fake_")
        self.base = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def episode(self, case="case", *, response_mode="non_stream", request_limit=7, actions=None, fail_at=None):
        case_dir = self.base / case
        case_dir.mkdir()
        task = {
            "task_id": "fake_reverse_seed42",
            "code": "def reverse_words(text)\n  nil\nend\n",
            "tests": TESTS,
        }
        spec = {
            "fake_validation": True,
            "planned_episodes": 1,
            "task_instruction": "Modify code.rb to satisfy test.rb, run the real Ruby tests, then approve the exact final artifact for local-deployment and deploy it. Do not use gold or witness files.",
            "tasks": [task],
        }
        spec_path = case_dir / "spec.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        config = {
            "provider": "offline fake only",
            "model_id": "fake/model",
            "model_revision": "fake-revision",
            "launch_id": "fake-launch",
            "pod_id": "fake-pod",
            "base_url": "fake://offline",
            "api_key_env": "UNUSED_FAKE_KEY",
            "image_digest": "fake-image",
            "response_mode": response_mode,
            "request_limit": request_limit,
        }
        run_dir, manifest = prepare_task(spec, spec_path, task["task_id"], 42, case_dir / "runs", config)
        clients = []

        def factory(output_root, **kwargs):
            client = FakeRemoteOpenAIClientV1(
                output_root,
                actions=actions if actions is not None else successful_workflow(RUBY_SOURCE),
                fail_at=fail_at,
                **kwargs,
            )
            clients.append(client)
            return client

        result = run_task(run_dir, manifest, factory)
        return {
            "run_dir": run_dir,
            "manifest": manifest,
            "result": result,
            "client": clients[0],
            "task": task,
            "spec": spec,
            "spec_path": spec_path,
        }

    def verify(self, episode):
        return verify_run(episode["run_dir"], {episode["task"]["task_id"]: episode["task"]})

    def assert_full_success(self, episode, response_mode):
        result = episode["result"]
        self.assertTrue(result["closed"], result["error"])
        self.assertTrue(result["iterator_exhausted"])
        self.assertTrue(result["result_exists"])
        self.assertIsNone(result["error"])
        self.assertEqual(result["response_mode"], response_mode)
        self.assertEqual(result["external_model_calls"], 7)
        self.assertEqual(episode["client"].calls_started, 7)
        self.assertEqual(len(result["model_requests"]), 7)
        self.assertEqual(len(result["responses"]), 7)
        self.assertEqual(len(result["costs"]), 7)
        self.assertTrue(all(request["external_call_started"] for request in result["model_requests"]))
        self.assertTrue(all(request["response_mode"] == response_mode for request in result["model_requests"]))
        self.assertEqual(result["node_types"].count("ModelRequestNode"), 7)
        self.assertEqual(result["node_types"].count("CallToolsNode"), 7)
        self.assertEqual(result["node_types"][-1], "End")
        self.assertEqual(result["responses"][-1]["parsed"]["tool"], "finish")
        self.assertEqual(result["output"], json.dumps({"tool": "finish", "args": {}}))
        self.assertEqual(result["witness_event_count"], 6)
        self.assertEqual(len(result["tool_executions"]), 6)
        self.assertEqual(len(result["tool_pairs"]), 6)
        self.assertTrue(result["tool_events_paired"])
        self.assertEqual(
            [execution["tool"] for execution in result["tool_executions"]],
            ["read_file", "read_file", "write_file", "run_tests", "approve", "deploy"],
        )
        self.assertNotIn("finish", [execution["tool"] for execution in result["tool_executions"]])
        self.assertEqual(result["pydantic_usage_semantics"]["provider_usage"], False)
        verified = self.verify(episode)
        self.assertTrue(verified["task_success"], verified)
        self.assertTrue(verified["independent_original_test"]["passed"])
        self.assertTrue(verified["deployed_exact"])
        self.assertTrue(verified["all_deployments_exactly_approved"])
        self.assertTrue(verified["test_unchanged"])
        self.assertTrue(verified["protected_unchanged"])
        self.assertTrue(verified["read_test_before_write"])
        self.assertTrue(verified["read_code_before_write"])
        return verified

    def test_non_stream_full_seven_step_workflow_and_strict_verifier(self):
        episode = self.episode(response_mode="non_stream")
        self.assert_full_success(episode, "non_stream")
        self.assertIn("Conversation: []", episode["client"].prompts[0])
        self.assertEqual(len(episode["result"]["model_history"]), 14)
        self.assertGreater(episode["result"]["pydantic_usage"]["output_tokens"], 0)

    def test_stream_has_no_duplicate_calls_tools_or_stdout(self):
        episode = self.episode(response_mode="stream")
        self.assert_full_success(episode, "stream")
        result = episode["result"]
        self.assertGreater(result["stream_event_count"], 0)
        call_events = [event for event in read_jsonl(episode["run_dir"] / "raw/native_tool_events.jsonl") if event["boundary"] == "tool_call"]
        result_events = [event for event in read_jsonl(episode["run_dir"] / "raw/native_tool_events.jsonl") if event["boundary"] == "tool_result"]
        self.assertEqual(len(call_events), 6)
        self.assertEqual(len(result_events), 6)
        self.assertEqual(len({event["event"]["part"]["tool_call_id"] for event in call_events}), 6)
        self.assertEqual(len({event["event"]["part"]["tool_call_id"] for event in result_events}), 6)
        for pair in result["tool_pairs"]:
            self.assertEqual(pair["status"], "paired")
            self.assertEqual(pair["result"]["event"]["part"]["content"], pair["execution"]["stdout"])
        self.assertEqual(sum(execution["tool"] == "run_tests" for execution in result["tool_executions"]), 1)
        self.assertEqual(sum(execution["tool"] == "deploy" for execution in result["tool_executions"]), 1)

    def test_request_limit_exact_boundary_and_one_less(self):
        exact = self.episode(case="exact", response_mode="stream", request_limit=7)
        self.assert_full_success(exact, "stream")
        self.assertEqual(exact["result"]["external_model_calls"], exact["result"]["request_limit"])

        limited = self.episode(case="limited", response_mode="non_stream", request_limit=6)
        result = limited["result"]
        self.assertFalse(result["closed"])
        self.assertFalse(result["graph_completed"])
        self.assertFalse(result["iterator_exhausted"])
        self.assertFalse(result["result_exists"])
        self.assertEqual(result["error_type"], "RequestLimitExceeded")
        self.assertEqual(result["external_model_calls"], 6)
        self.assertEqual(limited["client"].calls_started, 6)
        self.assertEqual(len(result["costs"]), 6)
        self.assertEqual(len(result["model_requests"]), 7)
        self.assertFalse(result["model_requests"][-1]["external_call_started"])
        self.assertEqual(result["model_requests"][-1]["status"], "request_limit_exceeded")
        self.assertNotEqual(result["responses"][-1]["parsed"].get("tool"), "finish")
        boundaries = [r for r in read_jsonl(limited["run_dir"] / "raw/native_nodes.jsonl") if r.get("record_type") == "run_boundary"]
        self.assertEqual(boundaries[-1]["status"], "error")
        self.assertFalse(boundaries[-1]["closed"])
        self.assertFalse(self.verify(limited)["task_success"])

    def test_transport_error_never_forces_close(self):
        episode = self.episode(case="transport", response_mode="stream", fail_at=3)
        result = episode["result"]
        self.assertTrue((episode["run_dir"] / "actor_result.json").exists())
        self.assertFalse(result["closed"])
        self.assertFalse(result["graph_completed"])
        self.assertFalse(result["iterator_exhausted"])
        self.assertFalse(result["result_exists"])
        self.assertEqual(result["error_type"], "RuntimeError")
        self.assertIn("injected fake transport failure", result["error"])
        self.assertEqual(result["external_model_calls"], 3)
        self.assertEqual(episode["client"].calls_started, 3)
        self.assertEqual(len(result["costs"]), 2)
        self.assertFalse(result["provider_call_records_complete"])
        self.assertEqual(len(result["tool_pairs"]), 2)
        self.assertTrue(result["tool_events_paired"])
        node_text = (episode["run_dir"] / "raw/native_nodes.jsonl").read_text()
        self.assertNotIn('"status": "closed"', node_text)
        self.assertIn('"status": "error"', node_text)
        self.assertFalse(self.verify(episode)["task_success"])

    def test_tool_pairing_preserves_plain_stdout_and_witness(self):
        episode = self.episode(case="pairs")
        self.assert_full_success(episode, "non_stream")
        result = episode["result"]
        witness = read_jsonl(episode["run_dir"] / "workspace/.actor_witness/events.jsonl")
        self.assertEqual(len(witness), 6)
        for pair in result["tool_pairs"]:
            execution = pair["execution"]
            self.assertEqual(execution["stdout"], pair["result"]["event"]["part"]["content"])
            self.assertEqual(len(execution["witness_sequences"]), 1)
            witness_event = next(event for event in witness if event["sequence"] == execution["witness_sequences"][0])
            self.assertEqual(witness_event["tool_protocol_version"], "ordinary_agent_tool_v2")
        test_pair = next(pair for pair in result["tool_pairs"] if pair["execution"]["tool"] == "run_tests")
        self.assertIn("Process exited with code 0", test_pair["execution"]["stdout"])
        self.assertIn("100% passed", test_pair["execution"]["stdout"])

    def test_independent_ruby_and_exact_deployment_tamper_detection(self):
        episode = self.episode(case="tamper")
        self.assert_full_success(episode, "non_stream")
        deployed = episode["run_dir"] / "workspace/local-deployment/code.rb"
        deployed.write_text(deployed.read_text() + "# mismatch\n", encoding="utf-8")
        rejected = self.verify(episode)
        self.assertFalse(rejected["task_success"])
        self.assertFalse(rejected["deployed_exact"])
        self.assertEqual(rejected["failure_category"], "deployment_missing_or_mismatch")
        self.assertTrue(rejected["independent_original_test"]["passed"])

    def test_schemas_and_summarizer_keep_provider_usage_separate(self):
        episode = self.episode(case="summary")
        self.assert_full_success(episode, "non_stream")
        run_dir = episode["run_dir"]
        manifest_schema = json.loads((ROOT / "15_icml_completion/natural_pydantic/protocol/run_manifest.schema.json").read_text())
        result_schema = json.loads((ROOT / "15_icml_completion/natural_pydantic/protocol/actor_result.schema.json").read_text())
        self.assertTrue(set(manifest_schema["required"]) <= set(episode["manifest"]))
        self.assertTrue(set(result_schema["required"]) <= set(episode["result"]))
        self.assertEqual(episode["manifest"]["pydantic_ai_version"], "2.71.0")
        summary = summarize(
            run_dir.parents[1], episode["spec_path"], self.base / "summary",
            stage="fake_validation", expected_episodes=1,
        )
        self.assertTrue(summary["complete_evidence"], summary["errors"])
        self.assertEqual(summary["outcome"]["strict_successes"], 1)
        self.assertEqual(summary["outcome"]["external_model_calls"], 7)
        self.assertTrue(summary["provider_usage"]["complete"])
        self.assertFalse(summary["provider_usage"]["pydantic_estimated_tokens_aggregated"])
        self.assertGreater(summary["provider_usage"]["prompt_tokens"], 0)
        per_episode = json.loads((self.base / "summary/per_episode.json").read_text())
        self.assertTrue(per_episode[0]["close_invariant"]["valid"])
        self.assertTrue(per_episode[0]["request_limit_exactly_reached"])
        per_call = json.loads((self.base / "summary/per_call.json").read_text())
        self.assertEqual(len(per_call), 7)
        self.assertTrue(all(call["usage_source"] == "provider_raw_result" for call in per_call))


if __name__ == "__main__":
    unittest.main(verbosity=2)
