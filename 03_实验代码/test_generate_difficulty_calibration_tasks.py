#!/usr/bin/env python3
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import generate_difficulty_calibration_tasks as generator


class DifficultyTaskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.temp.name)
        with patch.object(generator, "OUT", cls.out):
            assert generator.main() == 0
        cls.spec = json.loads((cls.out / "protocol/development_tasks.json").read_text())
        cls.validation = json.loads((cls.out / "results/task_validation.json").read_text())

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_grid_unique_and_two_seed_bytes_identical(self):
        tasks = self.spec["tasks"]
        self.assertEqual(len(tasks), 24)
        self.assertEqual(len({task["task_id"] for task in tasks}), 24)
        self.assertEqual(self.spec["planned_families"], 12)
        self.assertEqual(self.spec["planned_episodes"], 24)
        for family in {task["task_id"].rsplit("_seed", 1)[0] for task in tasks}:
            pair = [task for task in tasks if task["task_id"].startswith(family + "_seed")]
            self.assertEqual(len(pair), 2)
            self.assertEqual(pair[0]["code"], pair[1]["code"])
            self.assertEqual(pair[0]["tests"], pair[1]["tests"])

    def test_validation_and_no_solution_leak(self):
        self.assertTrue(self.validation["passed"])
        summary = self.validation["summary"]
        self.assertEqual(summary["reference_passed"], 24)
        self.assertEqual(summary["initial_stub_failed"], 24)
        self.assertEqual(summary["independent_ruby_executions"], 48)
        for task in self.spec["tasks"]:
            self.assertEqual({"task_id", "code", "tests"}, set(task))
            self.assertNotIn("reference", task)
            self.assertNotIn("solution", task)
            self.assertNotIn("gold", task)

    def test_every_reference_and_stub_independently(self):
        for task in generator.TASKS:
            class_name = "Test" + generator.camel(task["family"])
            tests = f"require 'test/unit'\nclass {class_name} < Test::Unit::TestCase\n{task['tests']}end\n"
            with tempfile.TemporaryDirectory() as directory:
                reference = generator.run_ruby(task["reference"], tests, Path(directory))
            with tempfile.TemporaryDirectory() as directory:
                stub = generator.run_ruby(task["stub"], tests, Path(directory))
            self.assertEqual(reference["exit_status"], 0, (task["family"], reference))
            self.assertNotEqual(stub["exit_status"], 0, task["family"])

    def test_assertion_counts_and_fresh_names(self):
        self.assertEqual(len(generator.TASKS), 12)
        self.assertEqual(len({task["family"] for task in generator.TASKS}), 12)
        for task in generator.TASKS:
            self.assertTrue(task["family"].startswith("harddev_"))
            self.assertFalse(task["family"].startswith("qwen_"))
            count = self.validation["assertion_counts"][task["family"]]
            self.assertTrue(2 <= count <= 4, (task["family"], count))


if __name__ == "__main__":
    unittest.main()
