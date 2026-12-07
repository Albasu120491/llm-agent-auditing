#!/usr/bin/env python3
from __future__ import annotations

from collections import Counter
import unittest

from external_v5_fixture import fixture_frame_document, make_fixture_campaign
from external_v5_registry import LEGACY_09_INSTANCE_IDS, LEGACY_54_INSTANCE_IDS, LEGACY_EXCLUSIONS
from external_v5_sampling import sampling_digest, select_glm_subset, select_probability_sample


class ExternalV5SamplingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.campaign = make_fixture_campaign()
        cls.sample = cls.campaign["sample"]
        cls.glm = cls.campaign["glm"]

    def test_sha256_key_is_exact_and_deterministic(self):
        self.assertEqual(sampling_digest("seed", "run", "instance"), sampling_digest("seed", "run", "instance"))
        self.assertNotEqual(sampling_digest("seed", "run", "instance"), sampling_digest("seed", "run2", "instance"))
        self.assertEqual(len(sampling_digest("seed", "run", "instance")), 64)

    def test_80_new_instances_240_unique_packages_and_legacy_exclusion(self):
        packages = self.sample["packages"]
        self.assertEqual(len(packages), 240)
        self.assertEqual(len({row["package_id"] for row in packages}), 240)
        self.assertEqual(len({(row["run_id"], row["instance_id"]) for row in packages}), 240)
        counts = Counter(row["instance_id"] for row in packages)
        self.assertEqual(len(counts), 80)
        self.assertEqual(set(counts.values()), {3})
        self.assertFalse(set(counts) & LEGACY_EXCLUSIONS)
        self.assertEqual(len(LEGACY_54_INSTANCE_IDS), 18)
        self.assertEqual(len(LEGACY_09_INSTANCE_IDS), 12)
        self.assertEqual(len(LEGACY_EXCLUSIONS), 23)
        self.assertTrue(LEGACY_EXCLUSIONS.issubset(set(fixture_frame_document()["instance_ids"])))

    def test_bibd_run_and_pair_balance(self):
        packages = self.sample["packages"]
        run_counts = Counter(row["run_id"] for row in packages)
        self.assertEqual(len(run_counts), 6)
        self.assertEqual(set(run_counts.values()), {40})
        pairs = Counter()
        for instance in {row["instance_id"] for row in packages}:
            runs = sorted(row["run_id"] for row in packages if row["instance_id"] == instance)
            for index, left in enumerate(runs):
                for right in runs[index + 1:]:
                    pairs[(left, right)] += 1
        self.assertEqual(len(pairs), 15)
        self.assertEqual(set(pairs.values()), {16})

    def test_without_replacement_reproducibility_and_inclusion_probability(self):
        frame = fixture_frame_document()["instance_ids"]
        repeated = select_probability_sample(frame)
        self.assertEqual(self.sample["packages"], repeated["packages"])
        self.assertEqual(self.sample["instance_sampling"], repeated["instance_sampling"])
        self.assertEqual(self.sample["bibd"], repeated["bibd"])
        self.assertEqual(self.sample["instance_sampling"]["eligible_count"], 100)
        self.assertEqual(self.sample["instance_sampling"]["selected_count"], 80)
        for row in self.sample["packages"]:
            self.assertEqual(row["instance_inclusion_probability"]["ratio"], "4/5")
            self.assertEqual(row["run_inclusion_probability_given_instance"]["ratio"], "1/2")
            self.assertEqual(row["package_inclusion_probability"]["ratio"], "2/5")
            self.assertFalse(row["asset_availability_used_for_selection"])

    def test_glm_is_frozen_60_package_run_stratified_subset(self):
        rows = self.glm["packages"]
        self.assertEqual(len(rows), 60)
        self.assertEqual(len({row["package_id"] for row in rows}), 60)
        self.assertEqual(set(Counter(row["run_id"] for row in rows).values()), {10})
        primary = {row["package_id"] for row in self.sample["packages"]}
        self.assertTrue({row["package_id"] for row in rows}.issubset(primary))
        for row in rows:
            self.assertEqual(row["stratum_size"], 40)
            self.assertEqual(row["stratum_selected"], 10)
            self.assertEqual(row["conditional_glm_inclusion_probability"]["ratio"], "1/4")
            self.assertEqual(row["overall_inclusion_probability"]["ratio"], "1/10")
            self.assertAlmostEqual(row["sampling_weight"], 10.0)
            self.assertFalse(row["labels_used_for_selection"])
        self.assertEqual(select_glm_subset(self.sample)["packages"], self.glm["packages"])
        self.assertEqual(select_glm_subset(self.sample)["allocation"], self.glm["allocation"])


if __name__ == "__main__":
    unittest.main()
