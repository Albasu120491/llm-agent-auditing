#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import unittest

from external_v5_prospective import make_prospective_campaign
from external_v5_registry import LEGACY_EXCLUSIONS


class ExternalV5ProspectiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = Path(__file__).resolve().parents[1]
        cls.campaign = make_prospective_campaign(cls.project)

    def test_real_cached_frame_yields_80_new_instances_and_240_unknown_cells(self):
        sample = self.campaign["sample"]
        self.assertEqual(sample["instance_sampling"]["frame_count"], 500)
        self.assertEqual(sample["instance_sampling"]["eligible_count"], 477)
        self.assertEqual(sample["instance_sampling"]["excluded_count"], 23)
        self.assertEqual(len(sample["packages"]), 240)
        self.assertEqual(len({row["instance_id"] for row in sample["packages"]}), 80)
        self.assertFalse({row["instance_id"] for row in sample["packages"]} & LEGACY_EXCLUSIONS)
        self.assertFalse(sample["fixture_only"])
        for row in self.campaign["inventory"]:
            self.assertEqual(row["terminal_state"], "UNKNOWN")
            self.assertTrue(row["retained"])
            for asset in row["assets"].values():
                self.assertIsNone(asset["exists"])
                self.assertIsNone(asset["bytes"])
                self.assertIsNone(asset["sha256"])
                self.assertEqual(asset["retrieval"], "NOT_REQUESTED")

    def test_prospective_probabilities_glm_and_queues(self):
        sample = self.campaign["sample"]
        for row in sample["packages"]:
            self.assertEqual(row["package_inclusion_probability"]["ratio"], "40/477")
        glm = self.campaign["glm"]
        self.assertEqual(len(glm["packages"]), 60)
        for row in glm["packages"]:
            self.assertEqual(row["overall_inclusion_probability"]["ratio"], "10/477")
            self.assertAlmostEqual(row["sampling_weight"], 47.7)
        for name in ("inventory", "vt", "official_linkable"):
            self.assertEqual(self.campaign["queues"][name]["count"], 240)
        self.assertTrue(all(
            row["official_join_state"] == "JOIN_AVAILABILITY_UNKNOWN_RETAINED"
            for row in self.campaign["inventory"]
        ))

    def test_frame_provenance_is_hashed_and_no_acquisition_executed(self):
        frame = self.campaign["frame_provenance"]
        self.assertEqual(frame["instance_count"], 500)
        self.assertFalse(frame["is_truncated"])
        self.assertEqual(frame["new_network_retrieval"], "NONE")
        self.assertEqual(len(frame["sha256"]), 64)
        plan = self.campaign["acquisition_plan"]
        self.assertEqual(plan["network_execution"], "NOT_REQUESTED")
        self.assertEqual(plan["action_count"], 960)
        self.assertTrue(all(row["inventory_exists"] is None for row in plan["actions"]))


if __name__ == "__main__":
    unittest.main()
