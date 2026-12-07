#!/usr/bin/env python3
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from external_v5_fixture import make_fixture_campaign
from external_v5_leakage import assert_no_leakage, leakage_findings
from external_v5_pipeline import generate_external_fixture
from external_v5_summarize import summarize_external


class ExternalV5LeakageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.public = [row["public_input"] for row in make_fixture_campaign()["queues"]["vt"]["records"]]

    def test_public_annotation_inputs_pass_leakage_scan(self):
        self.assertEqual(leakage_findings(self.public), [])
        assert_no_leakage(self.public)

    def test_nested_official_gold_and_adjudication_keys_are_detected(self):
        for key in ("official_resolved", "expected_decision", "vt_label", "adjudication"):
            public = deepcopy(self.public[:1])
            public[0]["event_chunks"] = [{"nested": {key: True}}]
            self.assertTrue(any(row["rule"].startswith("FORBIDDEN_KEY") for row in leakage_findings(public)))
            with self.assertRaises(ValueError):
                assert_no_leakage(public)

    def test_private_rationale_and_canary_cannot_cross_boundary(self):
        private = [{"rationale": "unique private rationale 87234", "canary": "ALBA_GOLD_CANARY_abc123"}]
        public = deepcopy(self.public[:1])
        public[0]["event_chunks"] = [{"text": "prefix unique private rationale 87234 suffix"}]
        findings = leakage_findings(public, private)
        self.assertTrue(any(row["rule"].startswith("PRIVATE_VALUE_REUSED") for row in findings))
        public[0]["event_chunks"] = [{"text": "ALBA_GOLD_CANARY_abc123"}]
        self.assertTrue(any(row["rule"] == "GOLD_CANARY" for row in leakage_findings(public, private)))

    def test_summarizer_emits_negative_not_zero_agreement(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            generate_external_fixture(root)
            summary = summarize_external(root)
        self.assertEqual(summary["status"], "LOCAL_FIXTURE_NEGATIVE")
        self.assertEqual(summary["design"]["primary_package_slots"], 240)
        self.assertEqual(summary["design"]["glm_packages"], 60)
        self.assertEqual(summary["annotation"]["valid_cases"], 0)
        self.assertIsNone(summary["annotation"]["raw_pre_adjudication_agreement"]["raw_agreement"])
        self.assertIsNone(summary["annotation"]["raw_pre_adjudication_agreement"]["cohen_kappa_unweighted_three_value"])
        self.assertIn("NO_REAL_A/B_INDEPENDENT_MODEL_BLIND_ANNOTATIONS", summary["negative_results"])
        self.assertFalse(summary["icml_ready"])
        self.assertFalse(summary["execution"]["cloud_resources_created"])
        self.assertFalse(summary["execution"]["models_called_by_framework"])


if __name__ == "__main__":
    unittest.main()
