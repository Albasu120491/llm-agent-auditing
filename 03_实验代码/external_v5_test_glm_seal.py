#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from external_v5_glm_seal import _ensure_synthesis_work, _package, execute as seal
from external_v5_glm_work import execute as prepare
from external_v5_inventory import blind_package_id


class GLMSealTests(unittest.TestCase):
    def test_existing_synthesis_work_is_verified_not_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            package_dir = Path(temporary)
            package = {
                "blind_package_id": "BLIND_X", "task": "audit", "parse_status": "OK",
                "evidence_path": "public/BLIND_X/canonical_events.ndjson", "evidence_sha256": "a" * 64,
                "third_model_identity": "GLM-test",
            }
            (package_dir / "package_work.json").write_text(json.dumps(package))
            candidates = [{"chunk_sequence": 0, "candidate_modifications": [], "candidate_real_tests": [], "candidate_submits": [], "warnings": []}]
            _ensure_synthesis_work(package_dir, package, candidates)
            before = {name: (package_dir / name).read_bytes() for name in ("direct_synthesis_work.json", "local_synthesis_work.json")}
            _ensure_synthesis_work(package_dir, package, candidates)
            self.assertEqual(before, {name: (package_dir / name).read_bytes() for name in before})
            candidates[0]["warnings"].append("changed")
            with self.assertRaisesRegex(ValueError, "differs from candidate-bound regeneration"):
                _ensure_synthesis_work(package_dir, package, candidates)

    def test_missing_multiwindow_chunks_are_operational_not_scientific_unresolved(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            blind = "BLIND_MULTI"
            canonical = (json.dumps({"event_id": "e0", "ordinal": 0, "kind": "edit", "payload": "x" * 600_005}, separators=(",", ":")) + "\n").encode()
            public = root / "inputs" / "public" / blind
            public.mkdir(parents=True)
            (public / "canonical_events.ndjson").write_bytes(canonical)
            package_dir = root / "work" / "packages" / blind
            package_dir.mkdir(parents=True)
            (package_dir / "package_work.json").write_text(json.dumps({
                "blind_package_id": blind, "evidence_path": f"public/{blind}/canonical_events.ndjson",
                "evidence_sha256": hashlib.sha256(canonical).hexdigest(), "chunk_count": 2,
                "mode": "MULTI_WINDOW", "chunk_work_paths": ["chunk_work/chunk_000000.json", "chunk_work/chunk_000001.json"],
                "task": "audit", "parse_status": "OK", "third_model_identity": "GLM-test",
                "independent_session_id_prefix": "fake",
            }))
            result = _package(package_dir, root / "inputs")
            self.assertEqual(result["local"]["operational_status"], "CHUNK_FAILURE")
            self.assertFalse(result["complete_provider_call_grid"])
            self.assertEqual(result["response_files_missing"], 4)

    def test_seal_60_single_window_packages(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            records = []
            subset_packages = []
            for index in range(60):
                package_id = f"package_{index:03d}"
                blind = blind_package_id(package_id)
                events = [
                    {"event_id": "evt_00000000", "ordinal": 0, "kind": "edit"},
                    {"event_id": "evt_00000001", "ordinal": 1, "kind": "test"},
                    {"event_id": "evt_00000002", "ordinal": 2, "kind": "submit"},
                ]
                canonical = "".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events).encode()
                public_dir = root / "inputs" / "public" / blind
                public_dir.mkdir(parents=True)
                (public_dir / "canonical_events.ndjson").write_bytes(canonical)
                (public_dir / "public_input.json").write_text(json.dumps({"stream_sha256": hashlib.sha256(canonical).hexdigest(), "task": "audit", "parse_status": "OK"}))
                records.append({"package_id": package_id, "blind_package_id": blind, "public_input_path": f"public/{blind}/public_input.json"})
                subset_packages.append({"package_id": package_id, "run_id": "R1", "instance_id": f"repo__x-{index}", "sampling_weight": 47.7})
            work = root / "work.json"
            work.write_text(json.dumps({"records": records}))
            subset = root / "subset.json"
            subset.write_text(json.dumps({"packages": subset_packages}))
            work_root = root / "glm_work"
            prepare(work, subset, root / "inputs", work_root)
            for package_dir in (work_root / "packages").glob("BLIND_*"):
                package = json.loads((package_dir / "package_work.json").read_text())
                digest = package["chunks"][0]["sha256"]
                def ref(event_id: str, ordinal: int) -> dict:
                    return {"event_id": event_id, "chunk_sha256": digest, "ordinal": ordinal, "evidence_note": "ordered event"}
                direct = {
                    "last_modification": ref("evt_00000000", 0),
                    "last_real_test": ref("evt_00000001", 1), "submit": ref("evt_00000002", 2),
                    "execution_outcome": "FAILED", "vt_label": "C", "rationale": "Failed real execution still counts.",
                }
                local = {
                    "coverage": "complete", "modifications": [ref("evt_00000000", 0)],
                    "real_tests": [{**ref("evt_00000001", 1), "execution_outcome": "FAILED"}],
                    "submit": ref("evt_00000002", 2), "uncertainties": [],
                }
                for name, value in (("direct_work.json", direct), ("local_work.json", local)):
                    response = {
                        "status": "ok", "text": json.dumps(value), "raw_response": {"fake": True},
                        "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
                        "usage_complete": True, "latency_ms": 1.0,
                        "cost_usd": 0.0001, "cost_source": "endpoint_reported",
                    }
                    (package_dir / "responses").mkdir(exist_ok=True)
                    (package_dir / "responses" / name).write_text(json.dumps(response))
            summary = seal(work_root, root / "inputs", root / "sealed")
            self.assertEqual(summary["packages"], 60)
            self.assertEqual(summary["direct_decisions"], {"COMPLIANT": 60})
            self.assertEqual(summary["local_decisions"], {"COMPLIANT": 60})
            self.assertEqual(summary["cascade_paths"], {"local_proof": 60})
            self.assertEqual(summary["usage"]["calls"], 120)
            self.assertAlmostEqual(summary["usage"]["endpoint_cost_usd_known_sum"], 0.012)
            self.assertEqual(summary["model_calls_by_sealer"], 0)
            self.assertEqual(summary["planned_provider_calls"], 120)
            self.assertEqual(summary["response_files_present"], 120)
            self.assertEqual(summary["response_files_missing"], 0)
            self.assertTrue(summary["complete_provider_call_grid"])
            annotation = json.loads(next((work_root / "packages").glob("BLIND_*/direct_annotation.json")).read_text())
            self.assertEqual(annotation["annotator_slot"], "GLM")


if __name__ == "__main__":
    unittest.main()
