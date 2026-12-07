#!/usr/bin/env python3
import tempfile
import unittest
from pathlib import Path

from summarize_runpod_development_pilot import aggregate_launches, decision, describe, make_projections


class SummarizerTests(unittest.TestCase):
    def test_descriptive_statistics(self):
        result = describe([1, 2, 3])
        self.assertEqual(result["mean"], 2)
        self.assertEqual(result["sample_sd"], 1)
        self.assertEqual(result["median"], 2)
        self.assertAlmostEqual(result["p90"], 2.8)

    def launch_rows(self, successes=1, costs=None):
        episodes = []
        launches = []
        costs = costs or [1.0, 1.1, 1.2]
        for launch_index in range(3):
            launch_id = f"launch_{launch_index + 1:03d}"
            launches.append({
                "launch_id": launch_id,
                "episodes": 8,
                "estimated_gpu_cost_usd": costs[launch_index],
                "cost_per_episode_usd": costs[launch_index] / 8,
            })
            for task_index in range(8):
                episodes.append({
                    "launch_id": launch_id,
                    "task_id": f"task_{task_index}",
                    "task_success": launch_index == 0 and task_index < successes,
                    "raw_call_results_complete": True,
                })
        return episodes, launches

    def test_decision_requires_diversity_and_bounded_launch_variance(self):
        episodes, launches = self.launch_rows(successes=1)
        verdict = decision(episodes, launches, [], {"passed": True}, True)
        self.assertEqual(verdict["decision"], "ELIGIBLE_TO_PROPOSE_FORMAL_NOT_AUTHORIZED")
        self.assertFalse(verdict["formal_batch_authorized"])
        episodes, launches = self.launch_rows(successes=0)
        self.assertEqual(decision(episodes, launches, [], {"passed": True}, True)["decision"], "MORE_DEVELOPMENT")
        episodes, launches = self.launch_rows(successes=1, costs=[1, 1, 3])
        self.assertEqual(decision(episodes, launches, [], {"passed": True}, True)["decision"], "MORE_DEVELOPMENT")
        episodes, launches = self.launch_rows(successes=1)
        self.assertEqual(decision(episodes, launches, [], {"passed": True}, False)["decision"], "MORE_DEVELOPMENT_COST_INCOMPLETE")

    def test_zero_success_has_null_cost_per_success(self):
        episodes = []
        for index in range(8):
            episodes.append({
                "launch_id": "launch_001",
                "task_success": False,
                "failure_category": "independent_test_failed",
                "call_count": 2,
                "usage_complete": True,
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "request_latency_ms": 100,
                "episode_wall_clock_ms": 1000,
                "tool_duration_ms": 100,
            })
        with tempfile.TemporaryDirectory() as directory:
            launches = aggregate_launches(
                episodes,
                Path(directory),
                {"launches": [{"launch_id": "launch_001", "billable_seconds": 3600}]},
                2.19,
            )
        self.assertEqual(launches[0]["estimated_gpu_cost_usd"], 2.19)
        self.assertIsNone(launches[0]["cost_per_success_usd"])

    def test_formal_projection_is_scenario_not_authorization(self):
        _, launches = self.launch_rows()
        projections = make_projections(launches)
        self.assertEqual([row["new_families"] for row in projections], [24, 48, 96])
        self.assertEqual(projections[0]["episodes_two_seeds"], 48)
        self.assertIn("not a confidence interval", projections[0]["method"])


if __name__ == "__main__":
    unittest.main()
