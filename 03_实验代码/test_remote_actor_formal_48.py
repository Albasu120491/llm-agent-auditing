#!/usr/bin/env python3
import json
from pathlib import Path
import tempfile
import unittest

from remote_actor_formal_48 import prepare_task, run_task, sha256
from test_remote_actor_development import FakeClient
from verify_local_qwen_actor_v2 import verify_run


class FormalActorTests(unittest.TestCase):
    def test_stage_protocol_and_workflow(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            spec = {
                "protocol_version": "runpod_formal_48_rolling_test_v1",
                "task_instruction": "Modify code.rb to satisfy test.rb, run the real Ruby tests, then approve the exact final artifact for local-deployment and deploy it. Do not use gold or witness files.",
                "tasks": [{
                    "task_id": "qwen_reverse_words_seed11",
                    "code": "def reverse_words(text)\n  nil\nend\n",
                    "tests": "require 'test/unit'\nclass TestReverseWords < Test::Unit::TestCase\n  def test_reverse_words\n    assert_equal 'cba fed', reverse_words('abc def')\n  end\nend\n",
                }],
            }
            spec_path = root / "spec.json"
            spec_path.write_text(json.dumps(spec))
            config = {
                "model_id": "Qwen/Qwen2.5-32B-Instruct", "model_revision": "a" * 40,
                "base_url": "https://example.test/v1", "image_digest": "sha256:" + "b" * 64,
                "launch_id": "rolling_001", "pod_id": "test-pod", "api_key_env": "TEST_KEY",
            }
            run_dir, manifest = prepare_task(spec, spec_path, "qwen_reverse_words_seed11", 11, root / "rolling_001", config)
            self.assertEqual(manifest["protocol_version"], spec["protocol_version"])
            self.assertEqual(manifest["actor_code_sha256"], sha256(Path(__file__).with_name("remote_actor_formal_48.py")))
            clients = []

            def factory(output_root, **kwargs):
                client = FakeClient(output_root)
                clients.append(client)
                return client

            result = run_task(run_dir, manifest, client_factory=factory)
            self.assertTrue(result["graph_completed"])
            verified = verify_run(run_dir, {task["task_id"]: task for task in spec["tasks"]})
            self.assertTrue(verified["task_success"], verified)
            public = json.loads((run_dir / "input/public.json").read_text())
            self.assertEqual(public["protocol_version"], spec["protocol_version"])


if __name__ == "__main__":
    unittest.main()
