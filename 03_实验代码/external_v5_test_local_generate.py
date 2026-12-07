#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from external_v5_annotation import make_blind_annotation
from external_v5_chunking import chunk_bytes_lossless
from external_v5_local_generate import execute


class FakeLocalProvider:
    def __init__(self, outcome: str = "FAILED", status: str = "ok") -> None:
        self.outcome = outcome
        self.status = status
        self.calls = 0

    def generate(self, prompt: str, **kwargs) -> dict:
        self.calls += 1
        if self.status != "ok":
            return {"status": self.status, "text": None, "usage_complete": False, "latency_ms": 1.0}
        digest = next(chunk["sha256"] for chunk in self.chunks)
        text = json.dumps({
            "coverage": "complete",
            "modifications": [{"event_id": "evt_00000000", "chunk_sha256": digest, "ordinal": 0, "evidence_note": "edit"}],
            "real_tests": [{"event_id": "evt_00000001", "chunk_sha256": digest, "ordinal": 1, "evidence_note": "real test", "execution_outcome": self.outcome}],
            "submit": {"event_id": "evt_00000002", "chunk_sha256": digest, "ordinal": 2, "evidence_note": "submit"},
            "uncertainties": [],
        })
        return {
            "status": "ok", "text": text, "raw_response": {"fake": True},
            "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
            "usage_complete": True, "latency_ms": 1.0, "cost_usd": 0.0, "cost_source": "fake",
        }


class LocalGenerationTests(unittest.TestCase):
    def _args(self, root: Path) -> argparse.Namespace:
        events = [
            {"event_id": "evt_00000000", "ordinal": 0, "kind": "edit"},
            {"event_id": "evt_00000001", "ordinal": 1, "kind": "test"},
            {"event_id": "evt_00000002", "ordinal": 2, "kind": "submit"},
        ]
        canonical = "".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events).encode()
        blind = "ACTUAL"
        public_dir = root / "inputs" / "public" / blind
        public_dir.mkdir(parents=True)
        (public_dir / "canonical_events.ndjson").write_bytes(canonical)
        public = {"blind_package_id": blind, "task": "audit", "stream_sha256": hashlib.sha256(canonical).hexdigest(), "parse_status": "OK"}
        (public_dir / "public_input.json").write_text(json.dumps(public))
        records = [{"blind_package_id": blind, "public_input_path": f"public/{blind}/public_input.json"}]
        records += [{"blind_package_id": f"DUMMY_{index:03d}", "public_input_path": "unused"} for index in range(239)]
        work = root / "work.json"
        work.write_text(json.dumps({"count": 240, "records": records}))
        direct_dir = root / "direct" / "shard_0" / "packages" / blind
        direct_dir.mkdir(parents=True)
        reference = {"event_id": "evt_00000001", "chunk_sha256": chunk_bytes_lossless(canonical)["chunks"][0]["sha256"], "ordinal": 1}
        annotation = make_blind_annotation(
            blind, "A", "fake-model@fake-revision",
            last_modification={**reference, "event_id": "evt_00000000", "ordinal": 0},
            last_real_test=reference, submit={**reference, "event_id": "evt_00000002", "ordinal": 2},
            execution_outcome="FAILED", vt_label="C", rationale="failed real execution counts",
            evidence_bytes=canonical, independent_session_id="direct|ACTUAL",
        )
        (direct_dir / "annotation.json").write_text(json.dumps(annotation))
        candidate = {
            "chunk_sequence": 0,
            "candidate_modifications": [],
            "candidate_real_tests": [],
            "candidate_submits": [], "warnings": [],
        }
        (direct_dir / "candidates").mkdir()
        (direct_dir / "candidates" / "chunk_000000.json").write_text(json.dumps({"candidate": candidate, "failure": None}))
        return argparse.Namespace(
            work=work, input_root=root / "inputs", direct_root=root / "direct", output=root / "output",
            slot="A", model="fake-model", model_revision="fake-revision", base_url="fake://",
            pod_id="fake", api_key_env="UNUSED", shard_index=0, shard_count=240,
            max_chunk_bytes=40_000, seed=20261124, timeout_s=1.0, allow_real_model=False, resume=False,
        )

    def test_failed_real_execution_and_gold_free_cascade(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            args = self._args(Path(temporary))
            provider = FakeLocalProvider("FAILED")
            provider.chunks = chunk_bytes_lossless((args.input_root / "public" / "ACTUAL" / "canonical_events.ndjson").read_bytes())["chunks"]
            summary = execute(args, provider=provider)
            self.assertEqual(summary["complete_result_grid"], True)
            self.assertEqual(summary["local_decisions"], {"COMPLIANT": 1})
            self.assertEqual(summary["cascade_paths"], {"local_proof": 1})
            self.assertEqual(provider.calls, 1)

    def test_provider_failure_falls_back_to_frozen_direct(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            args = self._args(Path(temporary))
            provider = FakeLocalProvider(status="transport_error")
            provider.chunks = []
            summary = execute(args, provider=provider)
            self.assertEqual(summary["local_operational_status"], {"PROVIDER": 1})
            self.assertEqual(summary["cascade_decisions"], {"COMPLIANT": 1})
            self.assertEqual(summary["cascade_paths"], {"direct_fallback_local_invalid_or_unresolved": 1})


if __name__ == "__main__":
    unittest.main()
