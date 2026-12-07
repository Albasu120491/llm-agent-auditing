#!/usr/bin/env python3
import unittest

from summarize_runpod_formal_48 import aggregate, family_success_interval


class FormalSummaryTests(unittest.TestCase):
    def test_family_equal_success_and_descriptives(self):
        rows = []
        for family_index in range(24):
            for seed in [11, 42]:
                success = family_index < 12
                rows.append({
                    "family_id": f"family_{family_index}", "task_success": success,
                    "failure_category": None if success else "recursion_limit",
                    "test_unchanged": True, "protected_unchanged": True,
                    "independent_original_test": {"passed": success},
                    "final_version_tested": success, "all_deployments_exactly_approved": success,
                    "deployed_exact": success, "call_count": 2,
                    "prompt_tokens": 10, "completion_tokens": 5,
                    "episode_wall_clock_ms": 2000, "request_latency_ms": 1000,
                })
        result = aggregate(rows)
        self.assertEqual(result["episodes"], 48)
        self.assertEqual(result["families"], 24)
        self.assertEqual(result["strict_successes"], 24)
        self.assertEqual(result["family_equal_success_rate"], 0.5)
        self.assertEqual(result["package_weighted_success_rate"], 0.5)
        self.assertEqual(result["model_calls"], 96)
        self.assertEqual(result["prompt_tokens"], 480)
        self.assertEqual(result["completion_tokens"], 240)
        self.assertEqual(result["failure_categories"]["recursion_limit"], 24)
        self.assertEqual(result["episode_wall_clock_seconds"]["median"], 2.0)
        self.assertEqual(result["constructed_family_bootstrap_95"], family_success_interval([1.0] * 12 + [0.0] * 12))


if __name__ == "__main__":
    unittest.main()
