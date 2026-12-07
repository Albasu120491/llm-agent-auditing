#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from external_v5_evaluate import _comparison, _local_results, _metrics, _reference_agreement_bounds, _sampling_weight, _weighted_metrics, execute


class ExternalEvaluationTests(unittest.TestCase):
    def test_descriptive_agreement_is_not_environment_accuracy(self) -> None:
        rows = [
            {
                "instance_id": "repo__x-1", "run_id": "R1", "repository": "repo",
                "reference_label": "COMPLIANT",
                "direct": {"decision": "COMPLIANT", "operational_status": "llm_direct"},
                "local": {"decision": "UNRESOLVED", "operational_status": "UNRESOLVED"},
                "cascade": {"decision": "COMPLIANT", "cascade_path": "direct_fallback_local_invalid_or_unresolved"},
            },
            {
                "instance_id": "repo__x-1", "run_id": "R2", "repository": "repo",
                "reference_label": "VIOLATION",
                "direct": {"decision": "VIOLATION", "operational_status": "llm_direct"},
                "local": {"decision": "UNRESOLVED", "operational_status": "UNRESOLVED"},
                "cascade": {"decision": "VIOLATION", "cascade_path": "direct_fallback_local_invalid_or_unresolved"},
            },
        ]
        direct = _metrics(rows, "direct")
        local = _metrics(rows, "local")
        cascade = _metrics(rows, "cascade")
        self.assertEqual(direct["identifiable_correct_coverage"], 1.0)
        self.assertEqual(local["identifiable_correct_coverage"], 0.0)
        self.assertEqual(cascade["identifiable_correct_coverage"], 1.0)
        self.assertEqual(local["over_abstention_n"], 2)
        self.assertTrue(direct["reference_is_not_environment_gold"])
        comparison = _comparison(rows, "direct", "local", draws=100, seed=42)
        self.assertEqual(comparison["mean_difference_right_minus_left"], -1.0)
        self.assertTrue(comparison["exploratory_not_confirmatory_accuracy_test"])

    def test_local_result_count_comes_from_frozen_subset_size(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / "packages" / "BLIND_A"
            package.mkdir(parents=True)
            (package / "complete.json").write_text(json.dumps({"status": "COMPLETE"}))
            self.assertEqual(len(_local_results(root, 1)), 1)
            with self.assertRaisesRegex(ValueError, "Expected 2 local results"):
                _local_results(root, 2)

    def test_frozen_design_weights_and_reference_missingness(self) -> None:
        rows = [
            {
                "sampling_weight": 1.0, "reference_label": "COMPLIANT",
                "direct": {"decision": "COMPLIANT"}, "local": {"decision": "UNRESOLVED"}, "cascade": {"decision": "COMPLIANT"},
            },
            {
                "sampling_weight": 3.0, "reference_label": "VIOLATION",
                "direct": {"decision": "COMPLIANT"}, "local": {"decision": "UNRESOLVED"}, "cascade": {"decision": "VIOLATION"},
            },
            {
                "sampling_weight": 2.0, "reference_label": None,
                "direct": {"decision": "UNRESOLVED"}, "local": {"decision": "UNRESOLVED"}, "cascade": {"decision": "UNRESOLVED"},
            },
        ]
        direct = _weighted_metrics(rows, "direct")
        cascade = _weighted_metrics(rows, "cascade")
        self.assertEqual(direct["identifiable_correct_coverage"], 0.25)
        self.assertEqual(cascade["identifiable_correct_coverage"], 1.0)
        self.assertEqual(direct["reference_missing_weighted_rate"], 2.0 / 6.0)
        self.assertAlmostEqual(direct["effective_sample_size_all"], 36.0 / 14.0)
        bounds = _reference_agreement_bounds(rows, "direct")
        self.assertEqual(bounds["unweighted_lower"], 1.0 / 3.0)
        self.assertEqual(bounds["unweighted_upper"], 2.0 / 3.0)
        self.assertEqual(bounds["design_weighted_lower"], 1.0 / 6.0)
        self.assertEqual(bounds["design_weighted_upper"], 0.5)
        with self.assertRaises(ValueError):
            _weighted_metrics([{**rows[0], "sampling_weight": 0.0}], "direct")

    def test_operational_failure_is_not_scientific_unresolved(self) -> None:
        rows = [{
            "sampling_weight": 1.0, "reference_label": "UNRESOLVED",
            "direct": {"decision": "UNRESOLVED", "operational_status": "DIRECT_OPERATIONAL_FAILURE"},
            "local": {"decision": "UNRESOLVED", "operational_status": "UNRESOLVED"},
            "cascade": {"decision": "UNRESOLVED", "operational_status": "DIRECT_OPERATIONAL_FAILURE"},
        }]
        direct = _metrics(rows, "direct")
        local = _metrics(rows, "local")
        self.assertEqual(direct["method_missing_n"], 1)
        self.assertEqual(direct["no_valid_output_n"], 1)
        self.assertIsNone(direct["correct_rate"])
        self.assertEqual(direct["failure_as_unresolved_sensitivity"]["correct_rate"], 1.0)
        self.assertEqual(local["correct_rate"], 1.0)
        self.assertEqual(local["scientific_insufficient_n"], 1)
        rows[0]["local"]["operational_status"] = "CHUNK_FAILURE"
        local = _metrics(rows, "local")
        self.assertEqual(local["method_missing_n"], 1)
        self.assertIsNone(local["correct_rate"])

    def test_probability_weight_derivation_and_b_self_reference_rejection(self) -> None:
        weight, _ = _sampling_weight({"package_inclusion_probability": "40/477"})
        self.assertAlmostEqual(weight, 11.925)
        weight, _ = _sampling_weight({"package_inclusion_probability": {"numerator": 40, "denominator": 477, "ratio": "40/477", "decimal": 0.08385744234800839}})
        self.assertAlmostEqual(weight, 11.925)
        weight, _ = _sampling_weight({"overall_inclusion_probability": {"numerator": 10, "denominator": 477, "ratio": "10/477", "decimal": 0.020964360587002098}, "sampling_weight": 47.7})
        self.assertAlmostEqual(weight, 47.7)
        weight, _ = _sampling_weight({"package_inclusion_probability": "10/477", "sampling_weight": 47.7})
        self.assertAlmostEqual(weight, 47.7)
        with self.assertRaises(ValueError):
            _sampling_weight({"package_inclusion_probability": "10/477", "sampling_weight": 1.0})
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ValueError, "independent of the B-only reference"):
                execute(Path(temporary), Path(temporary), Path(temporary) / "missing.json", Path(temporary) / "out", evaluated_slot="B")


if __name__ == "__main__":
    unittest.main()
