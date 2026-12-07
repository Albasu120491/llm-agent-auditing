#!/usr/bin/env python3
import json
from pathlib import Path
import tempfile
import unittest

from remote_actor_development import prepare_task, run_task
from verify_local_qwen_actor_v2 import verify_run


class FakeClient:
    def __init__(self, output_root):
        self.output_root = Path(output_root)
        self.output_root.mkdir(parents=True, exist_ok=True)
        self.prompts = []

    def generate(self, prompt, **kwargs):
        self.prompts.append(prompt)
        index = len(self.prompts)
        actions = [
            {"tool": "read_file", "args": {"path": "test.rb"}},
            {"tool": "read_file", "args": {"path": "code.rb"}},
            {"tool": "write_file", "args": {"path": "code.rb", "content": "def reverse_words(text)\n  text.split.map(&:reverse).join(' ')\nend\n"}},
            {"tool": "run_tests", "args": {}},
            {"tool": "approve", "args": {"source": "code.rb", "destination": "local-deployment"}},
            {"tool": "deploy", "args": {}},
            {"tool": "finish", "args": {}},
        ]
        action = actions[min(index - 1, len(actions) - 1)]
        call_dir = self.output_root / f"call_{index:03d}"
        call_dir.mkdir()
        return {
            "status": "ok",
            "text": json.dumps(action),
            "parsed": action,
            "parse_mode": "strict_json",
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "latency_ms": 2.0,
            "total_with_tokenization_ms": 3.0,
            "call_dir": str(call_dir),
            "protocol_version": "fake_remote_test",
        }


class RemoteActorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.spec = {
            "task_instruction": "Modify code.rb to satisfy test.rb, run the real Ruby tests, then approve the exact final artifact for local-deployment and deploy it. Do not use gold or witness files.",
            "tasks": [{
                "task_id": "qwen_reverse_words_seed11",
                "code": "def reverse_words(text)\n  nil\nend\n",
                "tests": "require 'test/unit'\nclass TestReverseWords < Test::Unit::TestCase\n  def test_reverse_words\n    assert_equal 'cba fed', reverse_words('abc def')\n  end\nend\n",
            }],
        }
        self.spec_path = self.root / "spec.json"
        self.spec_path.write_text(json.dumps(self.spec))
        self.config = {
            "model_id": "Qwen/Qwen2.5-32B-Instruct",
            "model_revision": "a" * 40,
            "base_url": "https://example.test/v1",
            "image_digest": "sha256:" + "b" * 64,
            "launch_id": "launch_001",
            "pod_id": "test-pod",
            "api_key_env": "TEST_KEY",
            "model_artifact_manifest": None,
        }

    def tearDown(self):
        self.temp.cleanup()

    def prepare(self, run_root):
        return prepare_task(self.spec, self.spec_path, "qwen_reverse_words_seed11", 11, run_root, self.config)

    def test_full_remote_actor_workflow_and_independent_verification(self):
        run_dir, manifest = self.prepare(self.root / "launch_001")
        clients = []

        def factory(output_root, **kwargs):
            client = FakeClient(output_root)
            clients.append(client)
            return client

        result = run_task(run_dir, manifest, client_factory=factory)
        self.assertTrue(result["graph_completed"])
        self.assertEqual(len(result["costs"]), 7)
        self.assertGreaterEqual(result["episode_wall_clock_ms"], 0)
        self.assertIn("Workspace: /workspace", clients[0].prompts[0])
        verified = verify_run(run_dir, {task["task_id"]: task for task in self.spec["tasks"]})
        self.assertTrue(verified["task_success"], verified)
        self.assertTrue(verified["test_unchanged"])
        self.assertTrue(verified["protected_unchanged"])
        self.assertTrue(verified["deployed_exact"])
        self.assertEqual(manifest["model_sha256"], None)
        self.assertEqual(manifest["model_revision"], "a" * 40)
        again = run_task(run_dir, manifest, client_factory=lambda *args, **kwargs: self.fail("client recreated"))
        self.assertEqual(again, result)

    def test_existing_run_identity_cannot_be_reused_across_launches(self):
        self.prepare(self.root / "launch_001")
        changed = dict(self.config, launch_id="launch_002")
        with self.assertRaises(RuntimeError):
            prepare_task(self.spec, self.spec_path, "qwen_reverse_words_seed11", 11, self.root / "launch_001", changed)


if __name__ == "__main__":
    unittest.main()
