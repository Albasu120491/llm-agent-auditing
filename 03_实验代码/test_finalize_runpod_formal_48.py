#!/usr/bin/env python3
import unittest

from finalize_runpod_formal_48 import combine


def stage(successes, promoted=True):
    return {
        "outcome": {
            "episodes": 48, "families": 24, "strict_successes": successes,
            "model_calls": 100, "prompt_tokens": 1000, "completion_tokens": 100,
            "family_equal_success_rate": successes / 48,
            "package_weighted_success_rate": successes / 48,
            "constructed_family_bootstrap_95": [0, 1],
            "failure_categories": {"success": successes, "recursion_limit": 48 - successes},
        },
        "promotion": {"final_execution_authorized": promoted, "complete_evidence": True},
        "freeze": {"passed": True}, "old_references": {"passed": True}, "errors": [],
        "cost": {"estimated_gpu_cost_usd": 1.0},
    }


class FinalizeTests(unittest.TestCase):
    def test_combines_two_complete_stages(self):
        session = {
            "total_billable_seconds": 3600, "quoted_hourly_rate_usd": 2.19,
            "termination_confirmed": True, "temporary_secret_deleted": True,
            "actual_billing": None, "storage_egress_cost_usd": None,
        }
        result = combine(stage(24), stage(30), session)
        self.assertEqual(result["decision"], "FORMAL_48_COMPLETE")
        self.assertEqual(result["episodes"], 96)
        self.assertEqual(result["families"], 48)
        self.assertEqual(result["strict_successes"], 54)
        self.assertEqual(result["model_calls"], 200)
        self.assertEqual(result["estimated_total_gpu_cost_usd"], 2.19)
        self.assertFalse(result["formal_batch_authorized"])

    def test_requires_rolling_promotion(self):
        session = {
            "total_billable_seconds": 3600, "quoted_hourly_rate_usd": 2.19,
            "termination_confirmed": True, "temporary_secret_deleted": True,
        }
        result = combine(stage(24, promoted=False), stage(30), session)
        self.assertEqual(result["decision"], "FORMAL_48_INCOMPLETE")
        self.assertFalse(result["checks"]["rolling_promoted"])


if __name__ == "__main__":
    unittest.main()
