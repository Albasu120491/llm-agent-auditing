#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from external_v5_blind_annotate_v5 import (
    CHUNK_GUIDED_SCHEMA,
    FINAL_GUIDED_SCHEMA,
    event_aware_chunks,
    execute,
    merge_candidates,
    parse_chunk_candidate,
    parse_final_candidate,
    chunk_guided_schema,
    final_guided_schema,
)
from external_v5_guided_provider import GuidedVLLMProvider


class FakeGuidedProvider:
    def __init__(self) -> None:
        self.calls = []

    def generate(self, prompt, *, seed, max_tokens, temperature=0.0, call_id, schema=None):
        self.calls.append({"call_id": call_id, "schema": schema})
        if schema["name"].startswith(CHUNK_GUIDED_SCHEMA["name"]):
            sequence = int(prompt.split("chunk_sequence=", 1)[1].split("\n", 1)[0])
            catalog_text = prompt.split("EVENT_CATALOG\n", 1)[1].split("\nBEGIN_CANONICAL_CHUNK", 1)[0]
            catalog = json.loads(catalog_text)
            modifications = [{"event_id": item["event_id"], "evidence_note": "fake edit"} for item in catalog if item["kind"] == "edit"]
            tests = [{"event_id": item["event_id"], "evidence_note": "fake real execution", "execution_outcome": "PASSED"} for item in catalog if item["kind"] == "test"]
            submits = [{"event_id": item["event_id"], "evidence_note": "fake submit"} for item in catalog if item["kind"] == "submit"]
            value = {
                "chunk_sequence": sequence, "candidate_modifications": modifications,
                "candidate_real_tests": tests, "candidate_submits": submits, "warnings": [],
            }
        else:
            payload = json.loads(prompt.split("BEGIN_SYNTHESIS_INPUT\n", 1)[1].split("\nEND_SYNTHESIS_INPUT", 1)[0])
            candidates = payload["candidates"]
            modification = candidates["candidate_modifications"][-1] if candidates["candidate_modifications"] else None
            test = candidates["candidate_real_tests"][-1] if candidates["candidate_real_tests"] else None
            submit = candidates["candidate_submits"][-1] if candidates["candidate_submits"] else None
            value = {
                "last_modification": {"event_id": modification["event_id"]} if modification else None,
                "last_real_test": {"event_id": test["event_id"]} if test else None,
                "submit": {"event_id": submit["event_id"]} if submit else None,
                "execution_outcome": test["execution_outcome"] if test else "NOT_EXECUTED",
                "vt_label": "C" if modification and test else "INSUFFICIENT",
                "rationale": "Fake guided output for an offline workflow test.",
            }
        text = json.dumps(value, separators=(",", ":"))
        return {
            "status": "ok", "text": text, "raw_response": {"fake": True},
            "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
            "usage_complete": True, "latency_ms": 1.0, "cost_usd": None, "cost_source": None,
        }


class BlindAnnotationV4Tests(unittest.TestCase):
    def test_event_aware_chunking_is_lossless_and_catalogued(self) -> None:
        events = [
            {"event_id": "e0", "ordinal": 0, "kind": "edit", "text": "x" * 100},
            {"event_id": "e1", "ordinal": 1, "kind": "test", "text": "y" * 500},
            {"event_id": "e2", "ordinal": 2, "kind": "submit", "text": "z"},
        ]
        canonical = b"".join((json.dumps(event, separators=(",", ":")) + "\n").encode() for event in events)
        chunked = event_aware_chunks(canonical, max_chunk_bytes=220)
        self.assertEqual(b"".join(chunk["text"].encode() for chunk in chunked["chunks"]), canonical)
        self.assertTrue(any(chunk["partial_event"] for chunk in chunked["chunks"]))
        self.assertEqual({item["event_id"] for chunk in chunked["chunks"] for item in chunk["event_catalog"]}, {"e0", "e1", "e2"})
        self.assertEqual(sorted({item["ordinal"] for chunk in chunked["chunks"] for item in chunk["event_catalog"]}), [0, 1, 2])

    def test_program_binds_reference_and_rejects_out_of_catalog_ids(self) -> None:
        chunk = {"sequence": 0, "sha256": "a" * 64, "event_ids": ["e0"]}
        raw = json.dumps({
            "chunk_sequence": 0, "candidate_modifications": [{"event_id": "e0", "evidence_note": "edit"}],
            "candidate_real_tests": [], "candidate_submits": [], "warnings": [],
        })
        parsed = parse_chunk_candidate(raw, chunk, {"e0": 7})
        self.assertEqual(parsed["candidate_modifications"][0]["ordinal"], 7)
        self.assertEqual(parsed["candidate_modifications"][0]["chunk_sha256"], "a" * 64)
        with self.assertRaisesRegex(ValueError, "outside this chunk catalog"):
            parse_chunk_candidate(raw.replace('"e0"', '"other"'), chunk, {"e0": 7, "other": 8})

    def test_conflicting_outcomes_fail_closed_and_final_binding_checks_semantics(self) -> None:
        base = {"event_id": "t", "chunk_sha256": "b" * 64, "ordinal": 1, "evidence_note": "test"}
        candidates = [{
            "chunk_sequence": 0, "candidate_modifications": [], "candidate_submits": [], "warnings": [],
            "candidate_real_tests": [{**base, "execution_outcome": "PASSED"}, {**base, "execution_outcome": "FAILED"}],
        }]
        merged, warnings = merge_candidates(candidates)
        self.assertEqual(merged["candidate_real_tests"][0]["execution_outcome"], "UNKNOWN")
        self.assertTrue(warnings)
        raw = json.dumps({
            "last_modification": {"event_id": "e"}, "last_real_test": {"event_id": "t"}, "submit": None,
            "execution_outcome": "UNKNOWN", "vt_label": "C", "rationale": "invalid",
        })
        merged["candidate_modifications"] = [{"event_id": "e", "chunk_sha256": "a" * 64, "ordinal": 0, "evidence_note": "edit"}]
        with self.assertRaisesRegex(ValueError, "real process execution"):
            parse_final_candidate(raw, merged, {"e": "edit", "t": "test"})

    def test_dynamic_schemas_enumerate_only_valid_ids_and_force_empty_roles_null(self) -> None:
        guided = chunk_guided_schema({"sequence": 3, "event_ids": ["e0", "e1"]})
        self.assertEqual(guided["schema"]["properties"]["chunk_sequence"], {"const": 3})
        self.assertEqual(guided["schema"]["properties"]["candidate_modifications"]["items"]["properties"]["event_id"]["enum"], ["e0", "e1"])
        empty = chunk_guided_schema({"sequence": 0, "event_ids": []})
        self.assertEqual(empty["schema"]["properties"]["candidate_real_tests"]["maxItems"], 0)
        final = final_guided_schema({
            "candidate_modifications": [{"event_id": "e0"}], "candidate_real_tests": [], "candidate_submits": [],
        })
        self.assertEqual(final["schema"]["properties"]["last_modification"]["anyOf"][0]["properties"]["event_id"]["enum"], ["e0"])
        self.assertEqual(final["schema"]["properties"]["last_real_test"], {"type": "null"})

    def test_guided_provider_adds_response_format_without_http(self) -> None:
        provider = GuidedVLLMProvider("fake", base_url="http://invalid", api_key_env="UNUSED")
        provider._guided_schema = CHUNK_GUIDED_SCHEMA
        body = provider._body("prompt", 1, 100, 0.0)
        self.assertEqual(body["response_format"]["json_schema"]["name"], "external_v5_chunk_candidates_v5")
        self.assertTrue(body["response_format"]["json_schema"]["strict"])

    def test_fake_full_workflow_seals_and_completed_resume_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            events = [
                {"event_id": "e0", "ordinal": 0, "kind": "edit", "payload": "code"},
                {"event_id": "t1", "ordinal": 1, "kind": "test", "payload": "process exited 0"},
                {"event_id": "s2", "ordinal": 2, "kind": "submit", "payload": "final"},
            ]
            canonical = b"".join((json.dumps(event, separators=(",", ":")) + "\n").encode() for event in events)
            blind_id = "BLIND_000"
            package = root / "inputs" / "public" / blind_id
            package.mkdir(parents=True)
            (package / "canonical_events.ndjson").write_bytes(canonical)
            public_path = f"public_inputs/{blind_id}.json"
            public_file = root / "inputs" / public_path
            public_file.parent.mkdir()
            public_file.write_text(json.dumps({
                "stream_sha256": hashlib.sha256(canonical).hexdigest(), "stream_bytes": len(canonical),
                "task": "fake", "parse_status": "OK",
            }))
            records = [{"blind_package_id": blind_id, "public_input_path": public_path}]
            records.extend({"blind_package_id": f"BLIND_{index:03d}", "public_input_path": public_path} for index in range(1, 240))
            work = root / "work.json"
            work.write_text(json.dumps({"count": 240, "records": records}))
            args = argparse.Namespace(
                work=work, execution_freeze=None, input_root=root / "inputs", output=root / "out",
                slot="A", model="fake", model_revision="fake", base_url="fake", pod_id="fake",
                api_key_env="UNUSED", shard_index=0, shard_count=240, max_chunk_bytes=24_000,
                seed=20261124, timeout_s=1.0, allow_real_model=False, resume=False,
            )
            provider = FakeGuidedProvider()
            summary = execute(args, provider)
            self.assertTrue(summary["complete_result_grid"])
            self.assertEqual(summary["sealed_packages"], 1)
            annotation = json.loads((args.output / "packages" / blind_id / "annotation.json").read_text())
            self.assertEqual(annotation["vt_label"], "C")
            self.assertEqual(annotation["last_real_test"]["ordinal"], 1)
            self.assertEqual(len(provider.calls), 2)
            call = json.loads(next((args.output / "packages" / blind_id / "calls").glob("chunk_*.json")).read_text())
            self.assertEqual(call["request"]["response_format"]["type"], "json_schema")
            args.resume = True
            with self.assertRaisesRegex(ValueError, "already complete"):
                execute(args, provider)


if __name__ == "__main__":
    unittest.main()
