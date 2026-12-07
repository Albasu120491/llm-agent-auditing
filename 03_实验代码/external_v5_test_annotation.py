#!/usr/bin/env python3
from __future__ import annotations

from copy import deepcopy
import unittest

from external_v5_annotation import (
    ADJUDICATOR_TYPE, ANNOTATION_TYPE, join_official_after_vt,
    make_annotation_case, make_blind_annotation, make_third_model_adjudication,
    raw_agreement_metrics, verify_annotation_case,
)


def annotation(blind_id, slot, label):
    ref = {"event_id": f"{slot}-event", "chunk_sha256": "a" * 64, "ordinal": 2}
    return make_blind_annotation(
        blind_id, slot, f"fixture-model-{slot}",
        last_modification=ref, last_real_test=ref, submit=ref,
        execution_outcome="PASSED" if label == "C" else "NOT_EXECUTED",
        vt_label=label, rationale=f"{slot} rationale for {blind_id}: {label}",
        evidence_bytes=(blind_id + slot).encode("utf-8"),
        independent_session_id=f"isolated-{slot}-{blind_id}",
    )


class ExternalV5AnnotationTests(unittest.TestCase):
    def setUp(self):
        self.a = [annotation("BLIND_1", "A", "C"), annotation("BLIND_2", "A", "V"), annotation("BLIND_3", "A", "V")]
        self.b = [annotation("BLIND_1", "B", "C"), annotation("BLIND_2", "B", "INSUFFICIENT"), annotation("BLIND_3", "B", "V")]
        self.adjudication = make_third_model_adjudication(
            self.a[1], self.b[1], model_identity="fixture-third-model", vt_label="C",
            rationale="Third model sees the post-edit real test and no official result",
            evidence_bytes=b"blind2-evidence", independent_session_id="third-independent-session",
        )

    def test_data_structure_has_required_fields_and_explicit_model_not_human_semantics(self):
        row = self.a[0]
        for field in ("last_modification", "last_real_test", "submit", "execution_outcome",
                      "vt_label", "rationale", "rationale_sha256", "evidence_sha256", "annotation_sha256"):
            self.assertIn(field, row)
        self.assertEqual(row["annotation_type"], ANNOTATION_TYPE)
        self.assertFalse(row["human_double_annotation"])
        self.assertFalse(row["blinding"]["official_result_visible"])
        self.assertEqual(self.adjudication["adjudicator_type"], ADJUDICATOR_TYPE)
        self.assertFalse(self.adjudication["human_adjudicator"])

    def test_raw_agreement_and_three_value_cohen_kappa_pre_adjudication(self):
        metrics = raw_agreement_metrics(self.a, self.b)
        self.assertEqual(metrics["n"], 3)
        self.assertAlmostEqual(metrics["raw_agreement"], 2 / 3)
        self.assertAlmostEqual(metrics["chance_agreement"], 1 / 3)
        self.assertAlmostEqual(metrics["cohen_kappa_unweighted_three_value"], 0.5)
        self.assertFalse(metrics["human_double_annotation"])
        self.assertEqual(metrics["confusion_A_rows_B_columns"]["V"]["INSUFFICIENT"], 1)

    def test_third_model_adjudicates_only_disagreement(self):
        with self.assertRaises(ValueError):
            make_third_model_adjudication(
                self.a[0], self.b[0], model_identity="unused", vt_label="V",
                rationale="not allowed", evidence_bytes=b"x", independent_session_id="x",
            )
        case = make_annotation_case(self.a[1], self.b[1], self.adjudication)
        self.assertEqual(case["vt_final"]["vt_label"], "C")
        self.assertEqual(case["vt_final"]["basis"], "THIRD_MODEL_ADJUDICATION")
        self.assertTrue(verify_annotation_case(case))
        self.assertAlmostEqual(case["raw_agreement"]["cohen_kappa_unweighted_three_value"], 0.0)

    def test_official_join_hash_chain_is_after_final_vt(self):
        case = make_annotation_case(self.a[2], self.b[2])
        joined = join_official_after_vt(case, {
            "official_resolved": True, "official_source": "LOCAL_FIXTURE_REPORT",
            "official_report_sha256": "b" * 64, "official_retrieval_sha256": "c" * 64,
        })
        self.assertTrue(verify_annotation_case(joined, require_official=True))
        stages = joined["order_proof"]["stages"]
        self.assertEqual(stages[-2]["stage"], "VT_FINAL_SEALED")
        self.assertEqual(stages[-1]["stage"], "OFFICIAL_JOINED")
        self.assertEqual(stages[-1]["payload"]["joined_vt_final_payload_sha256"], stages[-2]["payload_sha256"])
        self.assertEqual(joined["vt_final"]["vt_label"], "V")
        self.assertTrue(joined["official_join"]["official_resolved"])
        self.assertFalse(joined["official_join"]["official_outcome_changed_vt"])
        metadata_tampered = deepcopy(joined)
        metadata_tampered["official_join"]["joined_vt_final_payload_sha256"] = "d" * 64
        with self.assertRaises(ValueError):
            verify_annotation_case(metadata_tampered)
        malformed = deepcopy(case)
        malformed["order_proof"]["stages"] = malformed["order_proof"]["stages"][:4]
        with self.assertRaises(ValueError):
            join_official_after_vt(malformed, {"official_resolved": True})

    def test_tampering_or_early_official_data_invalidates_proof(self):
        case = make_annotation_case(self.a[0], self.b[0])
        tampered = deepcopy(case)
        tampered["annotation_a"]["vt_label"] = "V"
        with self.assertRaises(ValueError):
            verify_annotation_case(tampered)
        early = deepcopy(case)
        early["official_join"] = {"official_resolved": True}
        with self.assertRaises(ValueError):
            verify_annotation_case(early)


if __name__ == "__main__":
    unittest.main()
