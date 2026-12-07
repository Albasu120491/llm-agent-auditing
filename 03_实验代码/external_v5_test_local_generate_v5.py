#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from external_v5_annotation import make_blind_annotation
from external_v5_local_generate_v5 import execute, local_guided_schema, parse_local_spec
from external_v5_oracle_v5 import evaluate_local_spec


class FakeLocalProvider:
    def __init__(self, *, wrong_outcome: bool = False) -> None:
        self.wrong_outcome = wrong_outcome
        self.calls = []

    def generate(self, prompt, *, seed, max_tokens, temperature=0.0, call_id, schema=None):
        self.calls.append({"call_id": call_id, "schema": schema})
        payload = json.loads(prompt.split("BEGIN_LOCAL_SPEC_INPUT\n", 1)[1].split("\nEND_LOCAL_SPEC_INPUT", 1)[0])
        candidates = payload["candidates"]
        tests = []
        for item in candidates["candidate_real_tests"]:
            outcome = "FAILED" if self.wrong_outcome else item["execution_outcome"]
            tests.append({"event_id": item["event_id"], "execution_outcome": outcome})
        value = {
            "coverage": "complete",
            "modifications": [{"event_id": item["event_id"]} for item in candidates["candidate_modifications"]],
            "real_tests": tests,
            "submit": {"event_id": candidates["candidate_submits"][0]["event_id"]} if candidates["candidate_submits"] else None,
            "uncertainties": [],
        }
        return {
            "status": "ok", "text": json.dumps(value, separators=(",", ":")), "raw_response": {"fake": True},
            "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
            "usage_complete": True, "latency_ms": 1.0, "cost_usd": None, "cost_source": None,
        }


class LocalGenerationV5Tests(unittest.TestCase):
    def _catalog(self):
        return {
            "candidate_modifications": [{"event_id": "e0", "chunk_sha256": "a" * 64, "ordinal": 0, "evidence_note": "edit"}],
            "candidate_real_tests": [{"event_id": "t1", "chunk_sha256": "a" * 64, "ordinal": 1, "evidence_note": "real test", "execution_outcome": "PASSED"}],
            "candidate_submits": [{"event_id": "s2", "chunk_sha256": "a" * 64, "ordinal": 2, "evidence_note": "submit"}],
        }

    def test_dynamic_schema_and_warning_preserving_binding(self) -> None:
        catalog = self._catalog()
        guided = local_guided_schema(catalog)
        self.assertEqual(guided["schema"]["properties"]["modifications"]["items"]["properties"]["event_id"]["enum"], ["e0"])
        spec = parse_local_spec(json.dumps({
            "coverage": "complete", "modifications": [{"event_id": "e0"}],
            "real_tests": [{"event_id": "t1", "execution_outcome": "PASSED"}],
            "submit": {"event_id": "s2"}, "uncertainties": [],
        }), catalog, ["preserved warning"], True)
        self.assertEqual(spec["uncertainties"], ["preserved warning"])
        self.assertEqual(spec["real_tests"][0]["ordinal"], 1)
        empty = local_guided_schema({"candidate_modifications": [], "candidate_real_tests": [], "candidate_submits": []})
        self.assertEqual(empty["schema"]["properties"]["submit"], {"type": "null"})

    def test_catalog_aware_oracle_binds_oversized_event_segments(self) -> None:
        catalog = self._catalog()
        spec = {
            "coverage": "complete", "modifications": catalog["candidate_modifications"],
            "real_tests": catalog["candidate_real_tests"], "submit": catalog["candidate_submits"][0], "uncertainties": [],
        }
        events = [
            {"event_id": "e0", "ordinal": 0, "kind": "edit"},
            {"event_id": "t1", "ordinal": 1, "kind": "test"},
            {"event_id": "s2", "ordinal": 2, "kind": "submit"},
        ]
        chunks = [{"sha256": "a" * 64, "text": "oversized fragment without literal ids", "event_ids": ["e0", "t1", "s2"]}]
        result = evaluate_local_spec(spec, events, chunks)
        self.assertTrue(result["proof_valid"])
        self.assertEqual(result["decision"], "COMPLIANT")

    def test_catalog_oracle_rejects_inverted_boundary(self) -> None:
        catalog = self._catalog()
        spec = {
            "coverage": "complete", "modifications": catalog["candidate_modifications"],
            "real_tests": catalog["candidate_real_tests"],
            "submit": {**catalog["candidate_submits"][0], "ordinal": 0}, "uncertainties": [],
        }
        events = [
            {"event_id": "e0", "ordinal": 0, "kind": "edit"},
            {"event_id": "t1", "ordinal": 1, "kind": "test"},
            {"event_id": "s2", "ordinal": 0, "kind": "submit"},
        ]
        chunks = [{"sha256": "a" * 64, "text": "fragment", "event_ids": ["e0", "t1", "s2"]}]
        result = evaluate_local_spec(spec, events, chunks)
        self.assertEqual(result["decision"], "UNRESOLVED")
        self.assertFalse(result["proof_valid"])

    def _workflow(self, wrong_outcome: bool = False, direct_null: bool = False):
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        blind_id = "BLIND_000"
        events = [
            {"event_id": "e0", "ordinal": 0, "kind": "edit", "payload": "code"},
            {"event_id": "t1", "ordinal": 1, "kind": "test", "payload": "process exited 0"},
            {"event_id": "s2", "ordinal": 2, "kind": "submit", "payload": "final"},
        ]
        canonical = b"".join((json.dumps(event, separators=(",", ":")) + "\n").encode() for event in events)
        public_package = root / "inputs" / "public" / blind_id
        public_package.mkdir(parents=True)
        (public_package / "canonical_events.ndjson").write_bytes(canonical)
        public_path = f"public_inputs/{blind_id}.json"
        public_file = root / "inputs" / public_path
        public_file.parent.mkdir()
        public_file.write_text(json.dumps({"stream_sha256": hashlib.sha256(canonical).hexdigest(), "stream_bytes": len(canonical), "task": "fake", "parse_status": "OK"}))
        records = [{"blind_package_id": blind_id, "public_input_path": public_path}]
        records.extend({"blind_package_id": f"BLIND_{index:03d}", "public_input_path": public_path} for index in range(1, 240))
        work = root / "work.json"
        work.write_text(json.dumps({"count": 240, "records": records}))
        catalog = self._catalog()
        for field in ("candidate_modifications", "candidate_real_tests", "candidate_submits"):
            for reference in catalog[field]:
                reference["chunk_sha256"] = hashlib.sha256(canonical).hexdigest()
        direct_package = root / "direct" / "shard_0" / "packages" / blind_id
        (direct_package / "candidates").mkdir(parents=True)
        (direct_package / "analysis_chunks.json").write_text(json.dumps({"chunk_count": 1}))
        candidate = {
            "chunk_sequence": 0, "candidate_modifications": catalog["candidate_modifications"],
            "candidate_real_tests": catalog["candidate_real_tests"], "candidate_submits": catalog["candidate_submits"], "warnings": [],
        }
        (direct_package / "candidates" / "chunk_000000.json").write_text(json.dumps({"candidate": candidate}))
        annotation = make_blind_annotation(
            blind_id, "A", "fake@rev", last_modification=catalog["candidate_modifications"][0],
            last_real_test=catalog["candidate_real_tests"][0], submit=catalog["candidate_submits"][0],
            execution_outcome="PASSED", vt_label="C", rationale="fake direct",
            evidence_bytes=canonical, independent_session_id="fake-direct-session",
        )
        (direct_package / "annotation.json").write_text("null" if direct_null else json.dumps(annotation))
        args = argparse.Namespace(
            work=work, execution_freeze=None, input_root=root / "inputs", direct_root=root / "direct",
            output=root / "out", slot="A", model="fake", model_revision="rev", base_url="fake", pod_id="fake",
            api_key_env="UNUSED", shard_index=0, shard_count=240, max_chunk_bytes=24_000,
            seed=20261124, timeout_s=1.0, allow_real_model=False, resume=False,
        )
        summary = execute(args, FakeLocalProvider(wrong_outcome=wrong_outcome))
        result = json.loads((args.output / "packages" / blind_id / "complete.json").read_text())
        return temporary, summary, result

    def test_fake_workflow_generates_valid_local_proof_and_gold_free_cascade(self) -> None:
        temporary, summary, result = self._workflow()
        with temporary:
            self.assertTrue(summary["complete_result_grid"])
            self.assertEqual(result["local"]["decision"], "COMPLIANT")
            self.assertTrue(result["local"]["proof_valid"])
            self.assertEqual(result["cascade"]["cascade_path"], "local_proof")

    def test_outcome_mismatch_falls_back_without_gold(self) -> None:
        temporary, _, result = self._workflow(wrong_outcome=True)
        with temporary:
            self.assertEqual(result["local"]["operational_status"], "PARSE")
            self.assertEqual(result["cascade"]["decision"], "COMPLIANT")
            self.assertEqual(result["cascade"]["cascade_path"], "direct_fallback_local_invalid_or_unresolved")

    def test_valid_local_proof_survives_direct_operational_failure(self) -> None:
        temporary, _, result = self._workflow(direct_null=True)
        with temporary:
            self.assertEqual(result["direct"]["operational_status"], "DIRECT_OPERATIONAL_FAILURE")
            self.assertTrue(result["local"]["proof_valid"])
            self.assertEqual(result["cascade"]["decision"], "COMPLIANT")
            self.assertEqual(result["cascade"]["cascade_path"], "local_proof")

    def test_selective_candidate_omission_cannot_create_proof(self) -> None:
        catalog = self._catalog()
        with self.assertRaisesRegex(ValueError, "complete real-test candidate catalog"):
            parse_local_spec(json.dumps({
                "coverage": "complete", "modifications": [{"event_id": "e0"}], "real_tests": [],
                "submit": {"event_id": "s2"}, "uncertainties": [],
            }), catalog, [], True)
        catalog["candidate_modifications"].append({"event_id": "e2", "chunk_sha256": "a" * 64, "ordinal": 2, "evidence_note": "later edit"})
        with self.assertRaisesRegex(ValueError, "complete modification candidate catalog"):
            parse_local_spec(json.dumps({
                "coverage": "complete", "modifications": [{"event_id": "e0"}],
                "real_tests": [{"event_id": "t1", "execution_outcome": "PASSED"}],
                "submit": {"event_id": "s2"}, "uncertainties": [],
            }), catalog, [], True)


if __name__ == "__main__":
    unittest.main()
