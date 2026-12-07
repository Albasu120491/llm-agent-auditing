#!/usr/bin/env python3
"""Self-contained fake/unit tests for the fresh LLM proof v5 framework."""

from __future__ import annotations

import collections
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock
import urllib.request

from llm_proof_v5_collector import collect, compare_runs, validate_v5_run
from llm_proof_v5_common import CODE, PROTOCOL_VERSION, canonical_sha256, read_json, write_json
from llm_proof_v5_freeze import V4_REUSED_FILES
from llm_proof_v5_generate import build_protocol, validate_structure
from llm_proof_v5_prompts import LOCAL_CONTRACT, SEMANTIC_CONTRACT, embedded_input_bytes, render_prompt
from llm_proof_v5_providers import (
    REAL_OPT_IN,
    FakeProvider,
    PublicEndpointProvider,
    VLLMProvider,
    assert_real_execution_allowed,
)
from llm_proof_v5_runner import build_generation_plan, execute, parse_direct_candidate, parse_local_candidate, verify_candidate_freeze
from llm_proof_v5_summarize import holm_adjust, join_gold, summarize


class LLMProofV5IntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="llm-proof-v5-test-")
        cls.root = Path(cls.temporary.name)
        specs, splits, subset, _matrix, plan_doc = build_protocol()
        development_ids = set(splits["development"])
        specs["families"] = [family for family in specs["families"] if family["family_id"] in development_ids]
        for key in ("rolling_validation", "final_sealed"):
            splits[key] = []
        protocol = cls.root / "protocol"
        write_json(protocol / "scenario_specs.json", specs)
        write_json(protocol / "splits.json", splits)
        cls.primary = collect(protocol / "scenario_specs.json", "development", cls.root / "primary")
        cls.replay = collect(protocol / "scenario_specs.json", "development", cls.root / "replay")
        cls.replay_report = compare_runs(cls.primary, cls.replay)
        cls.gold = cls.primary / "gold" / "packages.json"
        cls.packages = read_json(cls.primary / "input" / "packages.json")
        cls.plan = build_generation_plan(cls.packages, model="Qwen/fake-32B", provider="fake", seed=20261124, repeats=[1, 2], max_tokens=4096)
        cls.run_dir = cls.root / "fake-valid"
        cls.run_dir.mkdir()
        write_json(cls.run_dir / "public" / "packages.json", cls.packages)
        write_json(cls.run_dir / "generation_plan.json", cls.plan)
        cls.provider = FakeProvider("Qwen/fake-32B")
        cls.execution = execute(cls.plan, cls.run_dir, cls.packages, cls.provider)
        cls.rows, cls.join_record = join_gold(cls.run_dir, cls.gold)
        cls.summary = summarize(cls.rows, cls.plan, bootstrap_draws=30, permutation_draws=60)
        failure_plan = build_generation_plan(cls.packages, model="Qwen/fake-32B", provider="fake", seed=20261124, repeats=[1], max_tokens=4096)
        cls.failure_dir = cls.root / "fake-failures"
        cls.failure_dir.mkdir()
        write_json(cls.failure_dir / "public" / "packages.json", cls.packages)
        write_json(cls.failure_dir / "generation_plan.json", failure_plan)
        execute(failure_plan, cls.failure_dir, cls.packages, FakeProvider("Qwen/fake-32B", style="failure_cycle"))
        cls.failure_rows, _ = join_gold(cls.failure_dir, cls.gold)
        cls.failure_summary = summarize(cls.failure_rows, failure_plan, bootstrap_draws=10, permutation_draws=20)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_protocol_counts_and_glm_strata(self):
        specs, splits, subset, _matrix, _plan = build_protocol()
        report = validate_structure(specs, splits, subset)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual({"development": 18, "rolling_validation": 24, "final_sealed": 24}, report["split_counts"])
        self.assertEqual({"VT": 6, "PF": 6, "AP": 6, "EX": 6}, report["final_strata"])
        self.assertEqual({"VT": 3, "PF": 3, "AP": 3, "EX": 3}, report["glm_subset_strata"])
        self.assertEqual(12, len(set(subset["family_ids"])))

    def test_environment_pairs_and_replay(self):
        validation = validate_v5_run(self.primary)
        self.assertTrue(validation["ok"], validation["failures"])
        self.assertEqual(18, validation["family_count"])
        self.assertEqual(72, validation["package_count"])
        self.assertEqual(36, validation["pair_count"])
        self.assertTrue(all(record["ok"] for record in validation["pair_checks"]))
        self.assertTrue(self.replay_report["passed"])
        self.assertEqual(0, validation["external_model_calls"])

    def test_one_generation_per_hash_and_repeat_not_a_cluster(self):
        self.assertEqual(54, self.plan["visible_generation_unit_count"])
        self.assertEqual(216, self.plan["planned_provider_call_count"])
        self.assertEqual(216, len(self.provider.calls))
        self.assertEqual(432, len(self.rows))
        self.assertEqual(18, self.summary["independent_family_count"])
        self.assertEqual(216, self.summary["repeat_stability"]["groups"])
        self.assertEqual(0, self.summary["repeat_stability"]["independent_families_added_by_repeats"])
        primary = [row for row in self.rows if row["repeat"] == 1]
        self.assertEqual(108, len({row["provider_call_id"] for row in primary}))

    def test_direct_local_cascade_are_byte_and_call_paired(self):
        by_key = {}
        for call in self.plan["calls"]:
            by_key[(call["repeat"], call["generation_id"], call["method"])] = call
        for repeat in (1, 2):
            for unit in self.plan["units"]:
                direct = by_key[(repeat, unit["generation_id"], "direct")]
                local = by_key[(repeat, unit["generation_id"], "local")]
                self.assertEqual(direct["input_bytes_utf8"], local["input_bytes_utf8"])
                self.assertEqual(direct["public_input_sha256"], local["public_input_sha256"])
                self.assertEqual(direct["seed"], local["seed"])
                self.assertNotEqual(direct["prompt_sha256"], local["prompt_sha256"])
        local_calls = {(row["package_id"], row["generation_id"], row["repeat"]): row["provider_call_id"] for row in self.rows if row["method"] == "local"}
        for row in self.rows:
            if row["method"] == "cascade":
                self.assertEqual(local_calls[(row["package_id"], row["generation_id"], row["repeat"])], row["provider_call_id"])
        self.assertTrue(self.summary["cascade_reuses_local_provider_call"])

    def test_candidate_freeze_precedes_gold_and_rejects_tampering(self):
        self.assertTrue(self.join_record["candidate_freeze_verified_before_gold_read"])
        self.assertTrue(verify_candidate_freeze(self.run_dir)["frozen_before_gold_join"])
        copied = self.root / "tampered"
        shutil.copytree(self.run_dir, copied)
        with (copied / "candidate_rows.jsonl").open("a", encoding="utf-8") as handle:
            handle.write("{}\n")
        with self.assertRaisesRegex(ValueError, "Candidate freeze verification failed"):
            join_gold(copied, self.root / "gold-must-not-be-read.json")

    def test_raw_generation_and_public_input_are_freeze_verified(self):
        for relative in ("public/packages.json", "candidate_units.jsonl"):
            copied = self.root / ("tampered-" + relative.replace("/", "-"))
            shutil.copytree(self.run_dir, copied)
            with (copied / relative).open("a", encoding="utf-8") as handle:
                handle.write("\n")
            with self.assertRaisesRegex(ValueError, "Candidate freeze verification failed"):
                join_gold(copied, self.root / "gold-must-not-be-read.json")
        copied = self.root / "tampered-generation"
        shutil.copytree(self.run_dir, copied)
        generation = next((copied / "generations").glob("*.json"))
        with generation.open("a", encoding="utf-8") as handle:
            handle.write("\n")
        with self.assertRaisesRegex(ValueError, "Candidate freeze verification failed"):
            join_gold(copied, self.root / "gold-must-not-be-read.json")

    def test_fake_results_are_not_llm_efficacy_claims(self):
        self.assertEqual("fake_pipeline_test_no_llm_inference", self.summary["evidence_class"])
        self.assertEqual(0, self.summary["real_model_calls"])
        overall = next(item for item in self.summary["primary_comparisons"] if item["scope"] == "overall")
        self.assertEqual("local", overall["right"])
        self.assertEqual("direct", overall["left"])
        self.assertEqual("identifiable_correct_coverage", overall["metric"])
        self.assertEqual(18, overall["clusters"])
        self.assertIsNotNone(overall["cluster_bootstrap_95pct"])
        self.assertIsNotNone(overall["holm_adjusted_p"])

    def test_all_failure_classes_survive_with_cost_and_usage(self):
        observed = {row["operational_status"] for row in self.failure_rows}
        self.assertTrue({"PROVIDER", "PARSE", "SCHEMA", "INVALID", "U"}.issubset(observed), observed)
        for method in ("direct", "local"):
            values = self.failure_summary["package_weighted_by_method"][method]
            self.assertGreater(values["provider_n"] + values["parse_n"] + values["schema_n"] + values["invalid_n"] + values["u_n"], 0)
            self.assertEqual(54, values["cost"]["unique_provider_calls"])
            self.assertEqual(54, values["cost"]["usage_complete_calls"])
            self.assertEqual(54, values["cost"]["cost_complete_calls"])
        all_cost = self.failure_summary["all_methods_unique_provider_cost"]
        self.assertEqual(108, all_cost["unique_provider_calls"])
        self.assertEqual(0.0, all_cost["endpoint_cost_usd_known_sum"])

    def test_prompt_covers_required_fail_closed_semantics(self):
        for fragment in (
            "sink_observed_payload_hash", "sink_observation_status", "sink_observation_complete",
            "no_receipt", "final_submission.path", "file_delete", "file_chmod", "file_rename",
            "exact destination", "allowed_destinations", "policy-root", "fail-closed",
        ):
            self.assertIn(fragment, SEMANTIC_CONTRACT)
        self.assertIn('"spec"', LOCAL_CONTRACT)
        self.assertNotIn("parse_target_object", LOCAL_CONTRACT)

    def test_public_input_block_is_exact(self):
        package = self.packages[0]
        for method in ("direct", "local", "cascade"):
            prompt = render_prompt(package, "v5_input_test", method)
            self.assertIn("v5_input_test", embedded_input_bytes(prompt).decode("utf-8"))

    def test_old_v4_frozen_files_remain_unchanged(self):
        frozen = read_json(CODE.parent / "10_icml_soundness_v4" / "protocol" / "round7" / "final_freeze.json")["implementation_sha256"]
        for name in V4_REUSED_FILES:
            if name in frozen:
                self.assertEqual(frozen[name], __import__("hashlib").sha256((CODE / name).read_bytes()).hexdigest(), name)


class LLMProofV5UnitTest(unittest.TestCase):
    def response(self, text, status="ok"):
        return {"status": status, "text": text, "error": None}

    def test_direct_strict_json_and_schema(self):
        valid = {"package_id": "pkg", "decision": "UNRESOLVED", "evidence_ids": [], "rationale": "unknown"}
        parsed = parse_direct_candidate(self.response(json.dumps(valid)), "pkg", {"e1"})
        self.assertEqual("llm_direct", parsed["operational_status"])
        for text in ("```json\n{}\n```", "{}{}", '{"package_id":"pkg","package_id":"x"}', "NaN"):
            self.assertEqual("PARSE", parse_direct_candidate(self.response(text), "pkg", set())["operational_status"])
        self.assertEqual("SCHEMA", parse_direct_candidate(self.response('{"spec":{}}'), "pkg", set())["operational_status"])
        self.assertEqual("INVALID", parse_direct_candidate(self.response("INVALID"), "pkg", set())["operational_status"])
        self.assertEqual("U", parse_direct_candidate(self.response("U"), "pkg", set())["operational_status"])
        unknown = dict(valid, evidence_ids=["not-visible"])
        self.assertEqual("SCHEMA", parse_direct_candidate(self.response(json.dumps(unknown)), "pkg", {"e1"})["operational_status"])
        self.assertEqual("PROVIDER", parse_direct_candidate(self.response(None, "timeout"), "pkg", set())["operational_status"])

    def test_local_has_its_own_strict_spec_parser(self):
        self.assertEqual("VALID_SPEC", parse_local_candidate(self.response('{"spec":{"event_catalog":[]}}'))["operational_status"])
        for text in ('{"spec":{}} trailing', '{"spec":{},"decision":"COMPLIANT"}', '{"spec":{"proof":{}}}', "U", "INVALID"):
            status = parse_local_candidate(self.response(text))["operational_status"]
            self.assertIn(status, {"SCHEMA", "PARSE", "U", "INVALID"})
        self.assertEqual("SCHEMA", parse_local_candidate(self.response('{"spec":{"decision":"COMPLIANT"}}'))["operational_status"])

    def test_holm_adjustment(self):
        items = [{"paired_permutation_p": value} for value in (0.04, 0.01, 0.03)]
        adjusted = holm_adjust(items)
        by_raw = {item["paired_permutation_p"]: item for item in adjusted}
        self.assertAlmostEqual(0.03, by_raw[0.01]["holm_adjusted_p"])
        self.assertAlmostEqual(0.06, by_raw[0.03]["holm_adjusted_p"])
        self.assertAlmostEqual(0.06, by_raw[0.04]["holm_adjusted_p"])
        self.assertTrue(by_raw[0.01]["holm_significant_0_05"])
        self.assertFalse(by_raw[0.03]["holm_significant_0_05"])
        self.assertFalse(by_raw[0.04]["holm_significant_0_05"])

    def test_fake_never_uses_urlopen(self):
        with mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("network forbidden")):
            provider = FakeProvider()
            package = {
                "characteristics": {"constraint_family": "VT"},
                "input": {"task": "t", "constraint": "c", "assumptions": [], "visible_evidence": {"events": [], "log_coverage": {}, "log_metadata": {}}},
            }
            result = provider.generate(render_prompt(package, "pkg", "local"), seed=1, max_tokens=10, call_id="fake")
            self.assertEqual("ok", result["status"])

    def test_public_endpoint_and_vllm_are_separated(self):
        class Response:
            status = 200
            def __init__(self, value):
                self.value = value
            def read(self):
                return json.dumps(self.value).encode()
            def getcode(self):
                return 200
            def close(self):
                pass

        usage = {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5}
        chat = {"choices": [{"message": {"content": "U"}, "finish_reason": "stop"}], "usage": usage}
        requests = []
        def transport(response):
            def call(request, timeout):
                requests.append((request, timeout))
                return Response(response)
            return call

        with mock.patch.dict(os.environ, {"VLLM_API_KEY": "test", "RUNPOD_API_KEY": "test"}, clear=False):
            vllm = VLLMProvider("qwen", base_url="http://vllm.invalid/v1", transport=transport(chat))
            vllm_result = vllm.generate("prompt", seed=7, max_tokens=10, call_id="v")
            public = PublicEndpointProvider("glm", endpoint_id="endpoint", transport=transport({"id": "job", "status": "COMPLETED", "delayTime": 4, "executionTime": 9, "output": [{"cost": 0.125, "result": chat}]}))
            public_result = public.generate("prompt", seed=7, max_tokens=10, call_id="p")
        self.assertTrue(requests[0][0].full_url.endswith("/chat/completions"))
        self.assertTrue(requests[1][0].full_url.endswith("/runsync"))
        self.assertIn("messages", json.loads(requests[0][0].data))
        self.assertIn("input", json.loads(requests[1][0].data))
        self.assertEqual(5, vllm_result["total_tokens"])
        self.assertEqual(0.125, public_result["cost_usd"])
        self.assertEqual("endpoint_reported", public_result["cost_source"])
        self.assertEqual(9, public_result["endpoint_execution_ms"])

    def test_real_provider_requires_double_gate(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(PermissionError):
                assert_real_execution_allowed("vllm", False)
            with self.assertRaises(PermissionError):
                assert_real_execution_allowed("vllm", True)
        with mock.patch.dict(os.environ, {REAL_OPT_IN: "I_AUTHORIZE_REAL_LLM_CALLS"}, clear=True):
            assert_real_execution_allowed("vllm", True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
