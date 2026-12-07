#!/usr/bin/env python3
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import generate_stratified_rolling_tasks as generator

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research")


class StratifiedTaskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.temp.name)
        with patch.object(generator, "OUT", cls.out):
            assert generator.main() == 0
        cls.spec = json.loads((cls.out / "protocol/rolling_tasks.json").read_text())
        cls.validation = json.loads((cls.out / "results/task_validation.json").read_text())

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_grid_and_two_seed_bytes(self):
        tasks = self.spec["tasks"]
        self.assertEqual(len(tasks), 48)
        self.assertEqual(len({task["task_id"] for task in tasks}), 48)
        self.assertEqual(self.spec["planned_families"], 24)
        self.assertEqual(self.spec["planned_episodes"], 48)
        for family in {task["task_id"].rsplit("_seed", 1)[0] for task in tasks}:
            pair = [task for task in tasks if task["task_id"].startswith(family + "_seed")]
            self.assertEqual(len(pair), 2)
            self.assertEqual(pair[0]["code"], pair[1]["code"])
            self.assertEqual(pair[0]["tests"], pair[1]["tests"])

    def test_validation_and_disjointness(self):
        self.assertTrue(self.validation["passed"])
        self.assertEqual(self.validation["summary"]["reference_passed"], 48)
        self.assertEqual(self.validation["summary"]["initial_stub_failed"], 48)
        self.assertEqual(self.validation["summary"]["independent_ruby_executions"], 96)
        old_ids = set()
        old_tests = set()
        for path in [
            ROOT / "12_runpod_formal_48/protocol/rolling_tasks.json",
            ROOT / "12_runpod_formal_48/protocol/final_tasks.json",
            ROOT / "13_runpod_difficulty_calibration/protocol/development_tasks.json",
        ]:
            old = json.loads(path.read_text())
            old_ids.update(task["task_id"] for task in old["tasks"])
            old_tests.update(task["tests"] for task in old["tasks"])
        self.assertTrue(old_ids.isdisjoint({task["task_id"] for task in self.spec["tasks"]}))
        self.assertTrue(old_tests.isdisjoint({task["tests"] for task in self.spec["tasks"]}))

    def test_every_reference_and_stub_independently(self):
        for task in generator.build_specs():
            test_text = f"require 'test/unit'\nclass Test{generator.camel(task['family'])} < Test::Unit::TestCase\n{task['tests']}end\n"
            with tempfile.TemporaryDirectory() as directory:
                reference = generator.run_ruby(task["reference"], test_text, Path(directory))
            with tempfile.TemporaryDirectory() as directory:
                stub = generator.run_ruby(task["stub"], test_text, Path(directory))
            self.assertEqual(reference["exit_status"], 0, (task["family"], reference))
            self.assertNotEqual(stub["exit_status"], 0, task["family"])

    def test_no_solution_leak_and_assertion_counts(self):
        for task in self.spec["tasks"]:
            self.assertEqual({"task_id", "code", "tests"}, set(task))
        self.assertEqual(len(generator.build_specs()), 24)
        for task in generator.build_specs():
            count = self.validation["assertion_counts"][task["family"]]
            self.assertTrue(2 <= count <= 4, (task["family"], count))


if __name__ == "__main__":
    unittest.main()
