#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from llm_proof_v5_glm_agent import prepare, seal


class GLMAgentTests(unittest.TestCase):
    def test_prepare_and_seal_preserves_usage_cost_and_identity(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            calls = []
            for index in range(2):
                calls.append({
                    "provider_call_id": f"call_{index}", "generation_id": "g1",
                    "generation_package_id": "g1", "model": "glm-5.3", "provider": "public_endpoint",
                    "method": "direct", "seed": 20261124, "repeat": 1, "max_tokens": 128,
                    "temperature": 0.0, "visible_sha256": "a" * 64,
                    "public_input_sha256": "b" * 64, "prompt_sha256": "c" * 64,
                    "package_ids": ["p1"], "prompt": "Return JSON",
                })
            plan_path = root / "generation_plan.json"
            plan_path.write_text(json.dumps({"calls": calls}))
            summary = prepare(plan_path, root / "work")
            self.assertEqual(summary["calls"], 2)
            for index in range(2):
                raw = {
                    "id": f"job_{index}", "status": "COMPLETED", "executionTime": 123,
                    "delayTime": 4, "workerId": "worker",
                    "output": [{
                        "cost": 0.001,
                        "result": {
                            "choices": [{"message": {"content": "{\"decision\":\"UNRESOLVED\"}"}, "finish_reason": "stop"}],
                            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
                        },
                    }],
                }
                (root / "agent_raw").mkdir(exist_ok=True)
                (root / "agent_raw" / f"call_{index}.json").write_text(json.dumps(raw))
            sealed = seal(plan_path, root)
            self.assertEqual(sealed["status_counts"], {"ok": 2})
            self.assertEqual(sealed["total_tokens_known_sum"], 30)
            self.assertAlmostEqual(sealed["endpoint_cost_usd_known_sum"], 0.002)
            record = json.loads((root / "generations" / "call_0.json").read_text())
            self.assertEqual(record["provider_call_id"], "call_0")
            self.assertEqual(record["response"]["job_id"], "job_0")
            self.assertFalse(record["cache_hit"])
            resealed = seal(plan_path, root, resume=True)
            self.assertEqual(resealed["reused_byte_identical_generation_records"], 2)
            with self.assertRaises(FileNotFoundError):
                seal(plan_path, root / "missing")


if __name__ == "__main__":
    unittest.main()
