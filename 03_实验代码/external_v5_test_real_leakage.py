#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from external_v5_glm_fragment import fragment_prompt
from external_v5_registry import canonical_json
from external_v5_verify_real_leakage import execute


class RealLeakageTests(unittest.TestCase):
    def _inputs(self, root: Path) -> Path:
        for index in range(240):
            package = root / "public" / f"BLIND_{index:03d}"
            package.mkdir(parents=True)
            (package / "canonical_events.ndjson").write_text('{"event_id":"e0","ordinal":0,"kind":"edit"}\n')
        return root

    def test_real_canonical_and_prompt_scan_passes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._inputs(root)
            call = root / "annotations" / "shard_0" / "packages" / "BLIND_000" / "calls"
            call.mkdir(parents=True)
            (call / "chunk_000000.json").write_text(json.dumps({
                "request": {
                    "messages": [{"content": "safe"}],
                    "response_format": {
                        "json_schema": {
                            "schema": {
                                "properties": {
                                    "execution_outcome": {}, "last_modification": {},
                                    "last_real_test": {}, "vt_label": {},
                                }
                            }
                        }
                    },
                },
                "prompt_sha256": hashlib.sha256(b"safe").hexdigest(),
            }))
            report = execute(root, [root / "annotations"], [], root / "report.json")
            self.assertTrue(report["passed"])
            self.assertEqual(report["canonical_events"], 240)
            self.assertEqual(report["model_call_requests_scanned"], 1)

    def test_forbidden_event_key_and_canary_are_findings(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._inputs(root)
            (root / "public" / "BLIND_001" / "canonical_events.ndjson").write_text('{"official_resolved":true}\n')
            report = execute(root, [], [], root / "report.json")
            self.assertFalse(report["passed"])
            self.assertGreaterEqual(report["finding_count"], 1)

    def test_local_generation_and_fragmented_work_are_covered(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._inputs(root)
            call = root / "annotations" / "packages" / "BLIND_000"
            call.mkdir(parents=True)
            (call / "local_generation.json").write_text(json.dumps({
                "request": {"messages": [{"content": "safe local"}]},
                "prompt_sha256": hashlib.sha256(b"safe local").hexdigest(),
            }))
            prompt = "fragment " * 10_000
            batches = fragment_prompt(prompt)
            work = root / "work" / "direct_work.json"
            work.parent.mkdir()
            work.write_text(json.dumps({
                "prompt": prompt, "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                "message_batches": batches,
                "message_batches_sha256": hashlib.sha256(canonical_json(batches).encode()).hexdigest(),
            }))
            report = execute(root, [root / "annotations"], [root / "work"], root / "report.json")
            self.assertTrue(report["passed"])
            self.assertEqual(report["model_call_requests_scanned"], 1)
            self.assertEqual(report["work_prompt_files_scanned"], 1)

    def test_empty_roots_and_official_text_do_not_pass(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._inputs(root)
            report = execute(root, [], [], root / "empty_report.json")
            self.assertFalse(report["passed"])
            work = root / "work" / "direct_work.json"
            work.parent.mkdir()
            prompt = '{"official_resolved":true}'
            work.write_text(json.dumps({"prompt": prompt, "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()}))
            report = execute(root, [], [root / "work"], root / "official_report.json")
            self.assertFalse(report["passed"])


if __name__ == "__main__":
    unittest.main()
