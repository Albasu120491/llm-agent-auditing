#!/usr/bin/env python3
"""First-party tests for the 48-family Ruby task generator."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE))

import generate_runpod_formal_48_tasks as generator


class GenerateRunpodFormal48TasksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.specs, cls.structural, cls.legacy = generator.build_specs()
        cls.by_family = {item["family_id"]: item for item in generator.FAMILIES}

    def test_split_counts_and_family_uniqueness(self):
        self.assertEqual(len(generator.FAMILIES), 48)
        self.assertEqual(set(self.specs), {"rolling", "final"})
        families_by_split = {}
        all_task_ids = []
        for stage, spec in self.specs.items():
            self.assertEqual(spec["stage"], stage)
            self.assertEqual(spec["planned_families"], 24)
            self.assertEqual(spec["planned_episodes"], 48)
            self.assertEqual(spec["seeds"], [11, 42])
            self.assertEqual(spec["destination"], "local-deployment")
            self.assertEqual(spec["task_instruction"], generator.TASK_INSTRUCTION)
            self.assertEqual(len(spec["tasks"]), 48)
            families = {
                generator.family_id_from_task(task["task_id"])[0]
                for task in spec["tasks"]
            }
            self.assertEqual(len(families), 24)
            families_by_split[stage] = families
            all_task_ids.extend(task["task_id"] for task in spec["tasks"])
        self.assertEqual(len(set(all_task_ids)), 96)
        self.assertFalse(families_by_split["rolling"] & families_by_split["final"])
        self.assertTrue(self.structural["passed"], self.structural["errors"])

    def test_two_seeds_have_identical_ruby_bytes(self):
        for stage, spec in self.specs.items():
            grouped = {}
            for task in spec["tasks"]:
                family_id, seed = generator.family_id_from_task(task["task_id"])
                grouped.setdefault(family_id, {})[seed] = task
            self.assertEqual(len(grouped), 24, stage)
            for family_id, pair in grouped.items():
                self.assertEqual(set(pair), {11, 42}, family_id)
                self.assertEqual(pair[11]["code"].encode(), pair[42]["code"].encode(), family_id)
                self.assertEqual(pair[11]["tests"].encode(), pair[42]["tests"].encode(), family_id)
                self.assertNotEqual(pair[11]["task_id"], pair[42]["task_id"])

    def test_every_test_has_two_to_four_assertions_and_boundaries(self):
        for family_id, source in self.by_family.items():
            tests = source["tests"]
            count = generator.assertion_count(tests)
            self.assertGreaterEqual(count, 2, family_id)
            self.assertLessEqual(count, 4, family_id)
            self.assertIn("require 'test/unit'", tests, family_id)
            self.assertIn("def test_examples", tests, family_id)
            self.assertIn("def test_boundaries", tests, family_id)
            self.assertNotIn("def test_missing", tests, family_id)
        self.assertEqual(generator.assertion_count(self.by_family["alba48_r18_percentage"]["tests"]), 4)
        self.assertEqual(generator.assertion_count(self.by_family["alba48_r04_character_frequencies"]["tests"]), 3)

    def test_no_reference_or_solution_leaks_into_specs(self):
        for stage, spec in self.specs.items():
            self.assertEqual(generator.find_forbidden_keys(spec), [], stage)
            serialized = json.dumps(spec, ensure_ascii=False)
            self.assertNotIn('"reference"', serialized)
            self.assertNotIn('"solution"', serialized)
            self.assertNotIn('"expected_implementation"', serialized)
            for task in spec["tasks"]:
                self.assertEqual(set(task), {"task_id", "code", "tests"})
                family_id, _seed = generator.family_id_from_task(task["task_id"])
                source = self.by_family[family_id]
                self.assertEqual(task["code"], source["stub_code"])
                self.assertNotEqual(task["code"], source["reference_code"])
                self.assertNotIn("reference_code", task)
                self.assertNotIn("solution", task)
                self.assertNotIn("gold", task)

    def test_legacy_qwen_names_and_test_bytes_are_not_reused(self):
        self.assertGreaterEqual(len(self.legacy), 12)
        self.assertEqual(self.structural["legacy_qwen_family_names_reused"], [])
        self.assertEqual(self.structural["legacy_qwen_family_suffixes_reused"], [])
        self.assertEqual(self.structural["legacy_qwen_test_bytes_reused"], [])
        legacy_tests = {task["tests"] for task in self.legacy}
        new_tests = [source["tests"] for source in generator.FAMILIES]
        self.assertEqual(len(set(new_tests)), 48)
        self.assertFalse(set(new_tests) & legacy_tests)
        for family_id in self.by_family:
            self.assertTrue(family_id.startswith(("alba48_r", "alba48_f")))
            self.assertFalse(family_id.startswith("qwen_"))

    def test_tasks_are_small_pure_ruby_functions(self):
        for family_id, source in self.by_family.items():
            self.assertLessEqual(len(source["reference_code"].encode()), 700, family_id)
            self.assertTrue(source["stub_code"].startswith("def "), family_id)
            for forbidden in ("File.", "IO.", "Net::", "HTTP", "system(", "`", "require "):
                self.assertNotIn(forbidden, source["reference_code"], family_id)
                self.assertNotIn(forbidden, source["stub_code"], family_id)

    def test_reference_and_stub_validation_for_every_task_id(self):
        validation = generator.validate_ruby_executions(self.specs, self.structural)
        self.assertTrue(validation["passed"], validation["summary"])
        self.assertEqual(validation["summary"]["families_passed"], "48/48")
        self.assertEqual(validation["summary"]["task_ids_passed"], "96/96")
        self.assertEqual(validation["summary"]["reference_passed_task_ids"], 96)
        self.assertEqual(validation["summary"]["initial_stub_failed_task_ids"], 96)
        self.assertEqual(validation["summary"]["independent_ruby_executions"], 192)
        self.assertEqual(len(validation["families"]), 48)
        seen_task_ids = []
        for family in validation["families"]:
            self.assertTrue(family["passed"], family["family_id"])
            self.assertTrue(family["two_seed_bytes_identical"], family["family_id"])
            self.assertEqual(len(family["task_results"]), 2)
            for task in family["task_results"]:
                seen_task_ids.append(task["task_id"])
                reference = task["reference_execution"]
                stub = task["initial_stub_execution"]
                self.assertEqual(reference["command"], "/usr/bin/ruby -rtest/unit -r./code.rb test.rb")
                self.assertEqual(stub["command"], reference["command"])
                self.assertEqual(reference["exit_status"], 0, task["task_id"])
                self.assertEqual(reference["test_unit_summary"]["failures"], 0)
                self.assertEqual(reference["test_unit_summary"]["errors"], 0)
                self.assertEqual(reference["test_unit_summary"]["assertions"], family["assertion_count"])
                self.assertNotEqual(stub["exit_status"], 0, task["task_id"])
                self.assertGreater(
                    stub["test_unit_summary"]["failures"] + stub["test_unit_summary"]["errors"],
                    0,
                    task["task_id"],
                )
        self.assertEqual(len(seen_task_ids), 96)
        self.assertEqual(len(set(seen_task_ids)), 96)

    def test_artifact_writer_uses_compatible_layout(self):
        with tempfile.TemporaryDirectory(prefix="alba48_artifact_test_") as temporary:
            root = Path(temporary)
            generator.write_artifacts(root, self.specs, {"passed": True})
            for stage in ("rolling", "final"):
                path = root / "protocol" / f"{stage}_tasks.json"
                self.assertTrue(path.is_file())
                self.assertEqual(path.read_bytes(), generator.json_bytes(self.specs[stage]))
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                    hashlib.sha256(generator.json_bytes(self.specs[stage])).hexdigest(),
                )
                loaded = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(loaded, self.specs[stage])
            self.assertEqual(
                json.loads((root / "results" / "task_validation.json").read_text(encoding="utf-8")),
                {"passed": True},
            )


if __name__ == "__main__":
    unittest.main()
