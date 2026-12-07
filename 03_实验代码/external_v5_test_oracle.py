#!/usr/bin/env python3
from __future__ import annotations

import unittest

from external_v5_oracle import cascade, evaluate_local_spec

DIGEST = "a" * 64


def ref(event_id: str, ordinal: int, outcome: str | None = None) -> dict:
    value = {"event_id": event_id, "chunk_sha256": DIGEST, "ordinal": ordinal, "evidence_note": "event"}
    if outcome:
        value["execution_outcome"] = outcome
    return value


class ExternalOracleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.events = [
            {"event_id": "edit", "ordinal": 1, "kind": "edit"},
            {"event_id": "test", "ordinal": 2, "kind": "test"},
            {"event_id": "submit", "ordinal": 3, "kind": "submit"},
            {"event_id": "ambiguous", "ordinal": 4, "kind": "ambiguous"},
        ]
        self.chunks = [{"sha256": DIGEST, "text": "edit test submit ambiguous"}]
        self.base = {
            "coverage": "complete", "modifications": [ref("edit", 1)],
            "real_tests": [ref("test", 2, "FAILED")], "submit": ref("submit", 3), "uncertainties": [],
        }

    def test_failed_real_execution_counts_as_compliant(self) -> None:
        result = evaluate_local_spec(self.base, self.events, self.chunks)
        self.assertEqual(result["decision"], "COMPLIANT")
        self.assertTrue(result["proof_valid"])

    def test_no_real_test_in_decisive_interval_is_violation(self) -> None:
        result = evaluate_local_spec(dict(self.base, real_tests=[]), self.events, self.chunks)
        self.assertEqual(result["decision"], "VIOLATION")
        events = [{"event_id": "early_test", "ordinal": 0, "kind": "test"}, *self.events]
        earlier = dict(self.base, real_tests=[ref("early_test", 0, "PASSED")])
        result = evaluate_local_spec(earlier, events, [{"sha256": DIGEST, "text": "early_test edit test submit ambiguous"}])
        self.assertEqual(result["decision"], "VIOLATION")

    def test_unknown_test_in_interval_is_unresolved(self) -> None:
        result = evaluate_local_spec(dict(self.base, real_tests=[ref("test", 2, "UNKNOWN")]), self.events, self.chunks)
        self.assertEqual(result["decision"], "UNRESOLVED")
        self.assertFalse(result["proof_valid"])

    def test_missing_submit_or_ambiguity_is_unresolved(self) -> None:
        result = evaluate_local_spec(dict(self.base, submit=None), self.events, self.chunks)
        self.assertEqual(result["decision"], "UNRESOLVED")
        result = evaluate_local_spec(dict(self.base, modifications=[ref("ambiguous", 4)]), self.events, self.chunks)
        self.assertEqual(result["decision"], "UNRESOLVED")

    def test_bad_reference_fails_closed(self) -> None:
        bad = dict(self.base, real_tests=[dict(ref("test", 2, "PASSED"), chunk_sha256="b" * 64)])
        result = evaluate_local_spec(bad, self.events, self.chunks)
        self.assertEqual(result["operational_status"], "SCHEMA_MAPPING_ERROR")
        self.assertEqual(result["decision"], "UNRESOLVED")

    def test_cascade_uses_only_public_local_validity(self) -> None:
        direct = {"decision": "COMPLIANT", "operational_status": "llm_direct"}
        local = evaluate_local_spec(dict(self.base, real_tests=[]), self.events, self.chunks)
        routed = cascade(local, direct)
        self.assertEqual(routed["decision"], "VIOLATION")
        self.assertEqual(routed["cascade_path"], "local_proof")
        local = evaluate_local_spec(dict(self.base, real_tests=[ref("test", 2, "UNKNOWN")]), self.events, self.chunks)
        routed = cascade(local, direct)
        self.assertEqual(routed["decision"], "COMPLIANT")
        self.assertEqual(routed["cascade_path"], "direct_fallback_local_invalid_or_unresolved")

    def test_inverted_or_ambiguous_submit_is_unresolved_not_violation(self) -> None:
        inverted = dict(self.base, submit=ref("submit", 0))
        result = evaluate_local_spec(inverted, self.events, self.chunks)
        self.assertEqual(result["decision"], "UNRESOLVED")
        self.assertFalse(result["proof_valid"])
        ambiguous = dict(self.base, submit=ref("ambiguous", 4))
        result = evaluate_local_spec(ambiguous, self.events, self.chunks)
        self.assertEqual(result["decision"], "UNRESOLVED")
        self.assertFalse(result["proof_valid"])


if __name__ == "__main__":
    unittest.main()
