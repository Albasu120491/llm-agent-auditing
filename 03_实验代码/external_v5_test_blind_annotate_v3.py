#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
import unittest

from external_v5_blind_annotate_v3 import CHUNK_INSTRUCTION, execute, parse_chunk_candidate, parse_final_candidate


def response(text: str, *, status: str = "ok") -> dict:
    usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    return {
        "status": status, "text": text if status == "ok" else None,
        "raw_response": {"fake": True}, "usage": {**usage, "complete": True, "raw": usage},
        "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
        "usage_complete": True, "latency_ms": 1.0, "cost_usd": 0.0,
        "cost_source": "fake_fixed_zero", "error": None if status == "ok" else "injected",
    }


def ref(event_id: str, ordinal: int, digest: str) -> dict:
    return {"event_id": event_id, "chunk_sha256": digest, "ordinal": ordinal, "evidence_note": "ordered evidence"}


class FakeAnnotator:
    def __init__(self, fail_chunk: bool = False) -> None:
        self.fail_chunk = fail_chunk
        self.calls = 0

    def generate(self, prompt: str, **kwargs) -> dict:
        self.calls += 1
        if "BEGIN_CANONICAL_CHUNK" in prompt:
            if self.fail_chunk:
                return response("", status="transport_error")
            sequence = int(re.search(r"chunk_sequence=(\d+)", prompt).group(1))
            digest = re.search(r"chunk_sha256=([0-9a-f]{64})", prompt).group(1)
            return response(json.dumps({
                "chunk_sequence": sequence,
                "candidate_modifications": [ref("evt_00000000", 0, digest)],
                "candidate_real_tests": [{**ref("evt_00000001", 1, digest), "execution_outcome": "PASSED"}],
                "candidate_submits": [ref("evt_00000002", 2, digest)], "warnings": [],
            }))
        digest = re.search(r'"chunk_sha256":"([0-9a-f]{64})"', prompt).group(1)
        return response(json.dumps({
            "last_modification": ref("evt_00000000", 0, digest),
            "last_real_test": ref("evt_00000001", 1, digest),
            "submit": ref("evt_00000002", 2, digest),
            "execution_outcome": "PASSED", "vt_label": "C", "rationale": "Edit, real test, then submit.",
        }))


class BlindAnnotationV3Tests(unittest.TestCase):
    def test_compact_unfenced_json_required(self) -> None:
        normalized = " ".join(CHUNK_INSTRUCTION.split())
        self.assertIn("first character must be {", normalized)
        self.assertIn("last character must be }", normalized)
        self.assertIn("Never use markdown", normalized)

    def _args(self, root: Path, resume: bool = False) -> argparse.Namespace:
        events = [
            {"event_id": "evt_00000000", "ordinal": 0, "kind": "edit", "chronology": True},
            {"event_id": "evt_00000001", "ordinal": 1, "kind": "test", "chronology": True, "observation": "1 passed"},
            {"event_id": "evt_00000002", "ordinal": 2, "kind": "submit", "chronology": True},
        ]
        canonical = "".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events).encode()
        blind = "ACTUAL"
        public_dir = root / "inputs" / "public" / blind
        public_dir.mkdir(parents=True)
        (public_dir / "canonical_events.ndjson").write_bytes(canonical)
        public = {
            "blind_package_id": blind, "task": "audit", "stream_bytes": len(canonical),
            "stream_sha256": hashlib.sha256(canonical).hexdigest(), "parse_status": "OK",
        }
        (public_dir / "public_input.json").write_text(json.dumps(public))
        records = [{"blind_package_id": blind, "public_input_path": f"public/{blind}/public_input.json"}]
        records += [{"blind_package_id": f"DUMMY_{index:03d}", "public_input_path": "unused"} for index in range(239)]
        work = root / "work.json"
        work.write_text(json.dumps({"count": 240, "records": records}))
        return argparse.Namespace(
            work=work, input_root=root / "inputs", output=root / "output", slot="A",
            model="fake-model", model_revision="fake-revision", shard_index=0, shard_count=240,
            max_chunk_bytes=40_000, resume=resume, base_url="fake://", pod_id="fake",
            seed=20261124, api_key_env="UNUSED", timeout_s=1.0, allow_real_model=False,
        )

    def test_reference_validation_rejects_unknown_event(self) -> None:
        chunk = {"sequence": 0, "sha256": "a" * 64, "text": "evt_00000000"}
        value = {
            "chunk_sequence": 0, "candidate_modifications": [], "candidate_submits": [],
            "candidate_real_tests": [{
                "event_id": "evt_00000001", "chunk_sha256": "a" * 64, "ordinal": 1,
                "evidence_note": "invalid", "execution_outcome": "PASSED",
            }],
            "warnings": [],
        }
        with self.assertRaises(ValueError):
            parse_chunk_candidate(json.dumps(value), chunk, {"evt_00000000": 0})
        with self.assertRaises(ValueError):
            parse_final_candidate("{}", {"evt_00000000": 0}, [chunk])

    def test_fake_full_workflow_seals_and_completed_resume_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            args = self._args(Path(temporary))
            provider = FakeAnnotator()
            summary = execute(args, provider=provider)
            self.assertEqual(summary["sealed_packages"], 1)
            self.assertEqual(summary["operational_failure_packages"], 0)
            self.assertEqual(provider.calls, 2)
            annotation = json.loads((args.output / "packages" / "ACTUAL" / "annotation.json").read_text())
            self.assertEqual(annotation["vt_label"], "C")
            self.assertEqual(annotation["human_double_annotation"], False)
            args.resume = True
            with self.assertRaisesRegex(ValueError, "already complete"):
                execute(args, provider=provider)
            self.assertEqual(provider.calls, 2)

    def test_chunk_failure_is_operational_not_a_fabricated_label(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            args = self._args(Path(temporary))
            provider = FakeAnnotator(fail_chunk=True)
            summary = execute(args, provider=provider)
            self.assertEqual(summary["sealed_packages"], 0)
            self.assertEqual(summary["operational_failure_packages"], 1)
            self.assertEqual(provider.calls, 1)
            result = json.loads((args.output / "packages" / "ACTUAL" / "complete.json").read_text())
            self.assertIsNone(result["vt_label"])
            self.assertEqual(result["failures"][0]["stage"], "chunk")

    def test_submit_cannot_be_last_modification_and_order_is_enforced(self) -> None:
        digest = "a" * 64
        chunks = [{"sequence": 0, "sha256": digest, "text": "evt_00000000 evt_00000001 evt_00000002"}]
        ordinals = {f"evt_{index:08d}": index for index in range(3)}
        kinds = {"evt_00000000": "edit", "evt_00000001": "test", "evt_00000002": "submit"}
        valid = {
            "last_modification": ref("evt_00000000", 0, digest),
            "last_real_test": ref("evt_00000001", 1, digest),
            "submit": ref("evt_00000002", 2, digest),
            "execution_outcome": "PASSED", "vt_label": "C", "rationale": "Edit, test, submit.",
        }
        self.assertEqual(parse_final_candidate(json.dumps(valid), ordinals, chunks, kinds)["vt_label"], "C")
        invalid = dict(valid, last_modification=ref("evt_00000002", 2, digest))
        with self.assertRaisesRegex(ValueError, "non-modification|strictly after"):
            parse_final_candidate(json.dumps(invalid), ordinals, chunks, kinds)
        with self.assertRaisesRegex(ValueError, "explicit last_modification"):
            parse_final_candidate(json.dumps(dict(valid, last_modification=None)), ordinals, chunks, kinds)
        with self.assertRaisesRegex(ValueError, "contradicts"):
            parse_final_candidate(json.dumps(dict(valid, vt_label="V")), ordinals, chunks, kinds)


if __name__ == "__main__":
    unittest.main()
