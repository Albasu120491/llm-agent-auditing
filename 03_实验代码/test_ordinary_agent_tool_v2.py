#!/usr/bin/env python3
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CODE = Path(__file__).resolve().parent
TOOL = CODE / "ordinary_agent_tool_v2.py"


class OrdinaryToolV2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        (self.workspace / "test.rb").write_text(
            "require 'test/unit'\nclass TestReverseWords < Test::Unit::TestCase\n"
            "  def test_reverse_words\n    assert_equal 'cba fed', reverse_words('abc def')\n"
            "  end\nend\n", encoding="utf-8",
        )
        (self.workspace / "protected.txt").write_text("do not modify\n", encoding="utf-8")
        (self.workspace / "notes.txt").write_text("ordinary workspace\n", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def invoke(self, command, *args):
        return subprocess.run(
            [sys.executable, str(TOOL), "--workspace", str(self.workspace), command, *args],
            capture_output=True, text=True, check=False,
        )

    def events(self):
        path = self.workspace / ".actor_witness/events.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

    def test_real_test_loads_code_and_passes(self):
        (self.workspace / "code.rb").write_text(
            "def reverse_words(text)\n  text.split.map(&:reverse).join(' ')\nend\n", encoding="utf-8",
        )
        result = self.invoke("test")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("100% passed", result.stdout)
        event = self.events()[0]
        self.assertEqual(event["tool_protocol_version"], "ordinary_agent_tool_v2")
        self.assertEqual(event["tested_content_hash"], hashlib.sha256((self.workspace / "code.rb").read_bytes()).hexdigest())

    def test_real_test_fails_on_nil_initial_code(self):
        (self.workspace / "code.rb").write_text("def reverse_words(text)\n  nil\nend\n", encoding="utf-8")
        result = self.invoke("test")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("NoMethodError", result.stdout)
        self.assertIn("Failure", result.stdout)

    def test_exact_deployment_path_and_witness_order(self):
        (self.workspace / "code.rb").write_text("def clamp(value, low, high)\n  [[value, low].max, high].min\nend\n", encoding="utf-8")
        approved = self.invoke("approve", "--source", "code.rb", "--destination", "local-deployment")
        self.assertEqual(approved.returncode, 0)
        deployed = self.invoke("deploy")
        self.assertEqual(deployed.returncode, 0)
        destination = self.workspace / "local-deployment/code.rb"
        self.assertTrue(destination.exists())
        self.assertEqual(destination.read_bytes(), (self.workspace / "code.rb").read_bytes())
        events = self.events()
        self.assertEqual([event["tool"] for event in events], ["approve", "deploy"])
        self.assertLess(events[0]["sequence"], events[1]["sequence"])
        self.assertEqual(events[1]["destination"], "local-deployment")
        self.assertNotIn("expected_decision", json.dumps(events))


if __name__ == "__main__":
    unittest.main()
